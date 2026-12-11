"""Same-origin ASGI service and production React entry points."""

import logging
import secrets
import sqlite3
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException

from .config import DIST, Settings
from .database import Migration, inspect_database
from .fd_routes import fd_routes
from .investment_routes import investment_routes
from .ipo_routes import ipo_routes
from .journal import FinanceError
from .owner import OwnerError, OwnerStore
from .personal_routes import personal_routes
from .report_routes import report_routes
from .routes import COOKIE, owner_routes
from .storage import StorageError

POLICY = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; "
    "base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
)
PAGES = {"overview", "personal", "accounts", "investments", "ipo", "deposits", "reports", "settings"}


def problem(request: Request, status: int, code: str, message: str, **extra) -> JSONResponse:
    return JSONResponse(
        {"code": code, "message": message, "request_id": request.state.request_id, **extra}, status
    )


def create_app(settings: Settings, migrations: tuple[Migration, ...]) -> FastAPI:
    app = FastAPI(title="Tracker", version="0.1.0", openapi_url=None, docs_url=None, redoc_url=None)
    store = OwnerStore(settings.database, migrations)
    site = urlsplit(settings.origin)
    default_port = 443 if site.scheme == "https" else 80
    allowed_hosts = {site.netloc.lower()}
    if site.port in (None, default_port):
        # Only the configured authority has an equivalent explicit/implicit default port.
        host = site.netloc.lower().removesuffix(f":{default_port}")
        allowed_hosts.update((host, f"{host}:{default_port}"))
    app.include_router(owner_routes(store, secure=site.scheme == "https"))
    app.include_router(personal_routes(store))
    app.include_router(investment_routes(store))
    app.include_router(fd_routes(store))
    app.include_router(ipo_routes(store))
    app.include_router(report_routes(store))

    @app.middleware("http")
    async def boundary(request: Request, call_next):
        request.state.request_id = secrets.token_hex(8)
        if request.url.path != "/api/health" and request.headers.get("host", "").lower() not in allowed_hosts:
            response = problem(request, 400, "wrong_host", "Use the configured application address.")
        elif (
            request.url.path.startswith("/api/v1/")
            and request.method not in {"GET", "HEAD", "OPTIONS"}
            and request.headers.get("origin") != settings.origin
        ):
            response = problem(request, 403, "wrong_origin", "Use the configured application origin.")
        else:
            try:
                response = await call_next(request)
            except Exception as exc:  # noqa: BLE001 - sanitize unexpected errors at the HTTP boundary.
                logging.getLogger(__name__).error(
                    "Unexpected request failure (%s): %s", request.state.request_id, type(exc).__name__
                )
                response = problem(
                    request, 500, "internal_error", "The server could not complete the request."
                )
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": POLICY,
                "Referrer-Policy": "no-referrer",
                "X-Request-ID": request.state.request_id,
            }
        )
        return response

    @app.exception_handler(OwnerError)
    async def owner_error(request, exc):
        return problem(request, exc.status, exc.code, str(exc))

    @app.exception_handler(FinanceError)
    async def finance_error(request, exc):
        return problem(
            request, exc.status, exc.code, str(exc), field_errors={exc.field: str(exc)} if exc.field else {}
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, exc):
        fields = {
            str(e["loc"][-1]): "Invalid value."
            for e in exc.errors()
            if e["loc"]
            and e["loc"][-1]
            in {
                "username",
                "password",
                "setup_token",
                "currency",
                "theme",
                "timezone",
                "date_format",
                "date",
                "amount",
                "fee",
                "source_id",
                "destination_id",
                "category_id",
                "subcategory_id",
                "description",
                "mode",
                "reference",
                "opening_date",
                "opening_balance",
                "wallet_opening",
                "name",
                "bank_name",
                "nickname",
                "broker_id",
                "broker_name",
                "bank_id",
                "bank_reference",
                "instrument_id",
                "symbol",
                "exchange",
                "quantity",
                "price",
                "quantity_scale",
                "price_scale",
                "carrying_cost",
                "brokerage",
                "stt",
                "gst",
                "stamp",
                "other",
                "timing",
                "sources",
                "sale_id",
                "items",
                "linked_id",
            }
        }
        return problem(
            request, 422, "invalid_input", "Check the form values and try again.", field_errors=fields
        )

    @app.exception_handler(StorageError)
    @app.exception_handler(sqlite3.Error)
    async def storage_error(request, exc):
        logging.getLogger(__name__).warning(
            "Storage unavailable (%s): %s", request.state.request_id, type(exc).__name__
        )
        return problem(
            request, 503, "storage_unavailable", "The book is unavailable. Run the local database check."
        )

    @app.exception_handler(HTTPException)
    async def http_error(request, exc):
        response = problem(
            request,
            exc.status_code,
            "http_error",
            "Not found." if exc.status_code == 404 else "Request not supported.",
        )
        response.headers.update(exc.headers or {})
        if exc.status_code == 405 and request.url.path == "/api/health":
            response.headers["Allow"] = "GET, HEAD"
        return response

    @app.get("/api/health")
    @app.head("/api/health", include_in_schema=False)
    def health():
        try:
            state = inspect_database(settings.database, migrations)
            return {"status": "ready", "schema_version": state.schema_version}
        except (sqlite3.Error, StorageError, OSError):
            return JSONResponse({"status": "unavailable"}, 503)

    @app.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
    @app.api_route("/status", methods=["GET", "HEAD"], include_in_schema=False)
    def entry():
        return FileResponse(DIST / "index.html")

    def signed_in(request: Request) -> bool:
        try:
            store.session(request.cookies.get(COOKIE))
        except OwnerError as exc:
            if exc.status != 401:
                raise
            return False
        return True

    @app.api_route("/app", methods=["GET", "HEAD"], include_in_schema=False)
    @app.api_route("/app/", methods=["GET", "HEAD"], include_in_schema=False)
    def workspace_root(request: Request):
        return RedirectResponse("/app/overview" if signed_in(request) else "/?next=overview", 303)

    @app.api_route("/app/{page}", methods=["GET", "HEAD"], include_in_schema=False)
    def workspace(page: str, request: Request):
        if page not in PAGES:
            raise HTTPException(404)
        return entry() if signed_in(request) else RedirectResponse(f"/?next={page}", 303)

    app.mount("/assets", StaticFiles(directory=DIST / "assets", check_dir=False), name="assets")
    return app
