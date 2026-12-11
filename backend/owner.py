"""Single-owner lifecycle. Authorization and the associated write share one transaction."""

import hashlib
import hmac
import secrets
import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from .book import currency_locked, minor_scale, preferences
from .contracts import Credentials, OwnerSession, OwnerSetup, PreferenceChanges, Preferences
from .database import Migration, dataset
from .storage import StorageError, atomic, connect

HASHER = PasswordHasher(type=Type.ID, time_cost=3, memory_cost=65536, parallelism=2)
SETUP_TTL, IDLE_TTL, SESSION_TTL = 15 * 60, 30 * 60, 12 * 3600
SESSION_REFRESH_INTERVAL = 60
LOGIN_WINDOW, MAX_FAILURES = 300, 5


class OwnerError(StorageError):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code = status, code


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def csrf_for(cookie: str) -> str:
    # Domain-separated proof; safe to return to the same-origin client, unlike its HttpOnly cookie.
    return hmac.digest(cookie.encode(), b"tracker:csrf:v1", "sha256").hex()


def audit(db: sqlite3.Connection, action: str, now: int) -> None:
    db.execute("INSERT INTO audit_events(user_id, action, recorded_at) VALUES(1, ?, ?)", (action, now))


def session_view(db: sqlite3.Connection, user: sqlite3.Row, token: str) -> OwnerSession:
    return OwnerSession(
        username=user["username"],
        csrf_token=csrf_for(token),
        preferences=preferences(db),
        currency_locked=currency_locked(db),
    )


@dataclass(frozen=True)
class OwnerStore:
    path: Path
    migrations: tuple[Migration, ...]

    @contextmanager
    def transaction(self, *, write: bool = False) -> Iterator[sqlite3.Connection]:
        with connect(self.path, writable=write) as db:
            # Verify the actual file inside the same transaction before accessing owner tables.
            if write:
                with atomic(db):
                    dataset(db, self.migrations, current=True)
                    db.row_factory = sqlite3.Row
                    yield db
            else:
                db.execute("BEGIN")
                dataset(db, self.migrations, current=True)
                db.row_factory = sqlite3.Row
                yield db

    def setup_required(self) -> bool:
        with self.transaction() as db:
            return db.execute("SELECT 1 FROM users").fetchone() is None

    @staticmethod
    def _require_unowned(db: sqlite3.Connection) -> None:
        if db.execute("SELECT 1 FROM users").fetchone():
            raise OwnerError(409, "owner_exists", "This book already has an owner. Sign in instead.")

    def issue_proof(self) -> dict[str, str | int]:
        token = secrets.token_urlsafe(32)
        with self.transaction(write=True) as db:
            self._require_unowned(db)
            db.execute(
                "INSERT OR REPLACE INTO setup_proof VALUES(1, ?, ?)",
                (digest(token), int(time.time()) + SETUP_TTL),
            )
        return {"setup_token": token, "expires_in_seconds": SETUP_TTL}

    @staticmethod
    def _new_session(
        db: sqlite3.Connection, user: sqlite3.Row, now: int, previous: str | None
    ) -> tuple[str, OwnerSession]:
        if previous:
            db.execute("UPDATE sessions SET revoked_at=? WHERE verifier=?", (now, digest(previous)))
        db.execute(
            "DELETE FROM sessions WHERE expires_at<=? OR last_seen_at<=? OR revoked_at IS NOT NULL",
            (now, now - IDLE_TTL),
        )
        token = secrets.token_urlsafe(32)
        db.execute(
            "INSERT INTO sessions VALUES (?, 1, ?, ?, ?, ?, NULL)",
            (digest(token), user["credential_version"], now, now, now + SESSION_TTL),
        )
        return token, session_view(db, user, token)

    def setup(self, data: OwnerSetup) -> tuple[str, OwnerSession]:
        with self.transaction(write=True) as db:
            self._require_unowned(db)
            row = db.execute("SELECT * FROM setup_proof WHERE id=1").fetchone()
            now = int(time.time())
            if (
                not row
                or row["expires_at"] <= now
                or not secrets.compare_digest(row["verifier"], digest(data.setup_token.get_secret_value()))
            ):
                raise OwnerError(
                    403, "invalid_setup_token", "Generate a new setup token on the server and try again."
                )
            db.execute(
                "INSERT INTO users(id, username, password_hash, created_at) VALUES(1, ?, ?, ?)",
                (data.username.lower(), HASHER.hash(data.password.get_secret_value()), now),
            )
            db.execute("DELETE FROM setup_proof")
            audit(db, "owner.created", now)
            return self._new_session(db, db.execute("SELECT * FROM users").fetchone(), now, None)

    def login(self, data: Credentials, previous: str | None) -> tuple[str, OwnerSession]:
        with self.transaction(write=True) as db:
            now = int(time.time())
            window = db.execute("SELECT * FROM login_window WHERE id=1").fetchone()
            active = window and window["started_at"] + LOGIN_WINDOW > now
            if active and window["failures"] >= MAX_FAILURES:
                raise OwnerError(
                    429, "login_throttled", "Too many sign-in attempts. Try again in five minutes."
                )
            user = db.execute("SELECT * FROM users").fetchone()
            if not user:
                raise OwnerError(409, "setup_required", "Create the owner account first.")
            try:
                valid = HASHER.verify(user["password_hash"], data.password.get_secret_value())
            except VerifyMismatchError:
                valid = False
            except (VerificationError, InvalidHashError) as exc:
                raise StorageError("The saved owner credential could not be verified.") from exc
            if valid and user["username"] == data.username.lower():
                db.execute("DELETE FROM login_window")
                if HASHER.check_needs_rehash(user["password_hash"]):
                    db.execute(
                        "UPDATE users SET password_hash=? WHERE id=1",
                        (HASHER.hash(data.password.get_secret_value()),),
                    )
                audit(db, "session.login", now)
                return self._new_session(db, user, now, previous)
            db.execute(
                "INSERT OR REPLACE INTO login_window VALUES(1, ?, ?)",
                (window["started_at"] if active else now, window["failures"] + 1 if active else 1),
            )
        # Commit the failed attempt even though the HTTP result is an error.
        raise OwnerError(401, "invalid_credentials", "Username or password is incorrect.")

    @staticmethod
    def _authorize(db: sqlite3.Connection, token: str | None, now: int) -> tuple[sqlite3.Row, str]:
        if not token:
            raise OwnerError(401, "not_signed_in", "Sign in to open your workspace.")
        row = db.execute(
            "SELECT u.username,s.last_seen_at FROM sessions s JOIN users u ON u.id=s.user_id "
            "WHERE s.verifier=? AND s.revoked_at IS NULL AND s.expires_at>? AND s.last_seen_at>? "
            "AND s.credential_version=u.credential_version",
            (digest(token), now, now - IDLE_TTL),
        ).fetchone()
        if row is None:
            raise OwnerError(401, "not_signed_in", "Sign in to open your workspace.")
        return row, token

    def _authorize_and_touch(
        self, db: sqlite3.Connection, token: str | None, now: int, *, interval: int = 1
    ) -> tuple[sqlite3.Row, str]:
        row, token = self._authorize(db, token, now)
        if now - row["last_seen_at"] >= interval:
            db.execute("UPDATE sessions SET last_seen_at=? WHERE verifier=?", (now, digest(token)))
        return row, token

    @staticmethod
    def _csrf(token: str, supplied: str | None) -> None:
        if not supplied or not secrets.compare_digest(csrf_for(token).encode(), supplied.encode()):
            raise OwnerError(403, "invalid_csrf", "Refresh this page and try again.")

    def session(self, token: str | None) -> OwnerSession:
        with self.transaction() as db:
            now = int(time.time())
            user, token = self._authorize(db, token, now)
            if now - user["last_seen_at"] < SESSION_REFRESH_INTERVAL:
                return session_view(db, user, token)

        # End the read snapshot before taking the writer. Recheck revocation, expiry
        # and the touch interval under the lock: another request may have acted first.
        with self.transaction(write=True) as db:
            user, token = self._authorize_and_touch(
                db, token, int(time.time()), interval=SESSION_REFRESH_INTERVAL
            )
            return session_view(db, user, token)

    @contextmanager
    def observe(self, token: str | None) -> Iterator[sqlite3.Connection]:
        """A passive dashboard change probe must not renew an idle owner's session."""
        with self.transaction() as db:
            self._authorize(db, token, int(time.time()))
            yield db

    @contextmanager
    def access(
        self, token: str | None, *, write: bool = False, csrf: str | None = None
    ) -> Iterator[sqlite3.Connection]:
        """Authorize within the same snapshot/transaction as the financial operation."""
        if not write:
            self.session(token)  # keep the established bounded idle-refresh policy
        with self.transaction(write=write) as db:
            if write:
                _, checked = self._authorize_and_touch(db, token, int(time.time()))
                self._csrf(checked, csrf)
            else:
                self._authorize(db, token, int(time.time()))
            yield db

    def save_preferences(
        self, token: str | None, csrf: str | None, changes: PreferenceChanges
    ) -> Preferences:
        with self.transaction(write=True) as db:
            now = int(time.time())
            _, token = self._authorize_and_touch(db, token, now)
            self._csrf(token, csrf)
            old = preferences(db)
            value = Preferences.model_validate(old.model_dump() | changes.model_dump(exclude_unset=True))
            if value.currency != old.currency and currency_locked(db):
                raise OwnerError(
                    409, "currency_locked", "Book currency is locked by posted financial activity."
                )
            db.execute(
                "UPDATE book_settings SET currency=?,minor_scale=?,date_format=?,timezone=?,theme=? WHERE id=1",
                (value.currency, minor_scale(value.currency), value.date_format, value.timezone, value.theme),
            )
            audit(db, "preferences.updated", now)
            return preferences(db)

    def logout(self, token: str | None, csrf: str | None) -> None:
        with self.transaction(write=True) as db:
            now = int(time.time())
            _, token = self._authorize_and_touch(db, token, now)
            self._csrf(token, csrf)
            db.execute("UPDATE sessions SET revoked_at=? WHERE verifier=?", (now, digest(token)))
            audit(db, "session.logout", now)
