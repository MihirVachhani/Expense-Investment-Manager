FROM node:24-bookworm-slim AS ui
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/index.html frontend/tsconfig.json frontend/vite.config.ts ./
COPY frontend/src/ src/
RUN npm run build

FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TRACKER_HOST=0.0.0.0 \
    TRACKER_BIND_MODE=upstream \
    TRACKER_PORT=8000 \
    TRACKER_DATABASE=/data/tracker.sqlite3

WORKDIR /app
COPY requirements.txt .
RUN python -m pip install --no-cache-dir --disable-pip-version-check --require-hashes -r requirements.txt
RUN groupadd --gid 10001 tracker \
    && useradd --uid 10001 --gid tracker --no-create-home --shell /usr/sbin/nologin tracker \
    && install -d -m 0700 -o tracker -g tracker /data

COPY backend/*.py backend/
COPY database/migrations/*.sql database/migrations/
COPY --from=ui /build/dist/ frontend/dist/

USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=5s \
    CMD ["python", "-c", "import os; from urllib.request import urlopen; urlopen('http://127.0.0.1:' + os.environ['TRACKER_PORT'] + '/api/health', timeout=3).close()"]
ENTRYPOINT ["python", "-m", "backend"]
CMD ["serve"]
