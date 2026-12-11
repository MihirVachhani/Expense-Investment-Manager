"""Filesystem layout and process-level configuration."""

import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
MIGRATIONS = ROOT / "database" / "migrations"
FRONTEND = ROOT / "frontend"
DIST = FRONTEND / "dist"
LOOPBACK = {"127.0.0.1", "localhost", "::1"}


def database_path(override: Path | None = None) -> Path:
    return (override or Path(os.environ.get("TRACKER_DATABASE", ROOT / "data" / "tracker.sqlite3"))).expanduser().absolute()


@dataclass(frozen=True)
class Settings:
    database: Path
    host: str
    port: int
    origin: str

    @classmethod
    def from_environment(cls, database: Path | None = None) -> "Settings":
        host = os.environ.get("TRACKER_HOST", "127.0.0.1")
        port = int(os.environ.get("TRACKER_PORT", "8000"))
        if not host or not 1 <= port <= 65535:
            raise ValueError("Set a nonempty TRACKER_HOST and a TRACKER_PORT from 1 to 65535.")
        origin = os.environ.get("TRACKER_ORIGIN", f"http://127.0.0.1:{port}").rstrip("/")
        url = urlsplit(origin)
        if (url.scheme not in {"http", "https"} or not url.hostname or url.username is not None
                or url.password is not None or url.path or url.query or url.fragment
                or (url.scheme == "http" and url.hostname not in LOOPBACK)):
            raise ValueError("TRACKER_ORIGIN must be an HTTPS origin or a loopback HTTP origin.")
        mode = os.environ.get("TRACKER_BIND_MODE", "local")
        if mode not in {"local", "upstream"} or (mode == "local" and host.lower() not in LOOPBACK):
            raise ValueError("Use a loopback listener, or configure an explicit upstream behind a private proxy/container boundary.")
        authority = f"[{url.hostname}]" if ':' in url.hostname else url.hostname
        if url.port is not None and url.port != {"http": 80, "https": 443}[url.scheme]:
            authority += f":{url.port}"
        return cls(database_path(database), host, port, f"{url.scheme}://{authority}")
