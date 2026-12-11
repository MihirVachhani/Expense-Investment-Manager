"""Run with python -m backend from the repository root."""

import argparse
import json
import sqlite3
import sys
from dataclasses import asdict
from pathlib import Path

from .config import DIST, Settings, database_path
from .database import initialize, inspect_database, load_migrations, migrate
from .snapshots import copy_dataset
from .storage import StorageError


def main() -> int:
    parser = argparse.ArgumentParser(description="Expense Tracker and Investment Manager")
    parser.add_argument("--database", type=Path, help="override TRACKER_DATABASE for this command")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init", help="initialize a new dataset; never overwrite")
    commands.add_parser("migrate", help="apply pending migrations atomically")
    commands.add_parser("check", help="check identity, schema, integrity and foreign keys")
    commands.add_parser("serve", help="serve the built React workspace and FastAPI API")
    commands.add_parser("setup-token", help="issue a one-time owner setup proof (valid for 15 minutes)")
    commands.add_parser("openapi", help="print the API contract; does not open a database")
    backup = commands.add_parser("backup", help="snapshot the configured dataset to a new file")
    backup.add_argument("destination", type=Path)
    restore = commands.add_parser("restore", help="restore a snapshot to a new dataset file")
    restore.add_argument("source", type=Path)
    restore.add_argument("destination", type=Path)
    args = parser.parse_args()
    try:
        path = database_path(args.database)
        migrations = load_migrations()
        match args.command:
            case "init":
                result = initialize(path, migrations)
            case "migrate":
                result = migrate(path, migrations)
            case "check":
                result = inspect_database(path, migrations, full=True)
            case "backup":
                result = copy_dataset(path, args.destination, migrations)
            case "restore":
                result = copy_dataset(args.source, args.destination, migrations)
            case "setup-token":
                from .owner import OwnerStore

                print(json.dumps(OwnerStore(path, migrations).issue_proof()))
                return 0
            case "openapi":
                from .web import create_app

                print(json.dumps(create_app(Settings(path, '127.0.0.1', 8000, 'http://127.0.0.1:8000'), migrations).openapi()))
                return 0
            case "serve":
                import uvicorn

                from .web import create_app

                settings = Settings.from_environment(path)
                if not (DIST / 'index.html').is_file():
                    raise StorageError('Build the frontend first: npm --prefix frontend ci and npm --prefix frontend run build.')
                inspect_database(settings.database, migrations)
                uvicorn.run(create_app(settings, migrations), host=settings.host, port=settings.port,
                            proxy_headers=False, access_log=False, server_header=False)
                return 0
        print(json.dumps(asdict(result)))
        return 0
    except (StorageError, sqlite3.Error, OSError, ValueError) as exc:
        print(f"tracker: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
