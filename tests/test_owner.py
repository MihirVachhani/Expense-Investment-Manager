import os
import secrets
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from backend.config import Settings
from backend.contracts import Credentials, OwnerSetup, PreferenceChanges
from backend.database import initialize, inspect_database, load_migrations, migrate
from backend.owner import IDLE_TTL, LOGIN_WINDOW, MAX_FAILURES, SESSION_TTL, SETUP_TTL, OwnerError, OwnerStore
from backend.snapshots import copy_dataset
from backend.storage import StorageError, atomic, connect


class OwnerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "owner.sqlite3"
        self.migrations = load_migrations()
        self.identity = initialize(self.path, self.migrations)
        self.store = OwnerStore(self.path, self.migrations)
        self.credentials = Credentials(username="Test.Owner", password=secrets.token_urlsafe(24))

    def form(self, token):
        return OwnerSetup(**self.credentials.model_dump(), setup_token=token)

    def own(self):
        return self.store.setup(self.form(self.store.issue_proof()["setup_token"]))

    def test_proof_rotation_expiry_and_single_winner(self):
        old = self.store.issue_proof()["setup_token"]
        self.store.issue_proof()
        with self.assertRaises(OwnerError):
            self.store.setup(self.form(old))
        with patch("backend.owner.time.time", return_value=2_000_000_000):
            expiring = self.store.issue_proof()["setup_token"]
        with (
            patch("backend.owner.time.time", return_value=2_000_000_000 + SETUP_TTL),
            self.assertRaises(OwnerError),
        ):
            self.store.setup(self.form(expiring))
        current = self.store.issue_proof()["setup_token"]
        start = threading.Barrier(2)

        def claim(_):
            start.wait(timeout=5)
            try:
                self.store.setup(self.form(current))
                return 201
            except OwnerError as exc:
                return exc.status

        with ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(pool.map(claim, range(2)), [201, 409])
        with self.assertRaises(OwnerError):
            self.store.issue_proof()
        with connect(self.path) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM setup_proof").fetchone(), (0,))
            self.assertTrue(
                db.execute("SELECT password_hash FROM users").fetchone()[0].startswith("$argon2id$")
            )

    def test_session_rotation_idle_absolute_and_revocation(self):
        start = 2_000_000_000
        with patch("backend.owner.time.time", return_value=start):
            old, _ = self.own()
            current, view = self.store.login(self.credentials, old)
            self.assertNotEqual(old, current)
            with self.assertRaises(OwnerError):
                self.store.session(old)
        with patch("backend.owner.time.time", return_value=start + IDLE_TTL), self.assertRaises(OwnerError):
            self.store.session(current)
        with connect(self.path, writable=True) as db:
            db.execute("UPDATE sessions SET last_seen_at=?", (start + SESSION_TTL - 1,))
        with (
            patch("backend.owner.time.time", return_value=start + SESSION_TTL),
            self.assertRaises(OwnerError),
        ):
            self.store.session(current)
        with patch("backend.owner.time.time", return_value=start + SESSION_TTL):
            token, view = self.store.login(self.credentials, None)
            self.store.logout(token, view.csrf_token)
            with self.assertRaises(OwnerError):
                self.store.session(token)

    def test_fresh_session_reads_while_writer_is_busy_and_refreshes_at_sixty_seconds(self):
        start = 2_000_000_000
        with patch("backend.owner.time.time", return_value=start) as clock:
            token, view = self.own()
            for last_touch in (start, start + 60):
                clock.return_value = last_touch + 59
                # A reserved writer still permits reads, but not a second writer transaction.
                with connect(self.path, writable=True) as writer, atomic(writer):
                    self.assertEqual(self.store.session(token), view)
                    self.assertEqual(writer.execute("SELECT last_seen_at FROM sessions").fetchone(), (last_touch,))
                clock.return_value = last_touch + 60
                self.assertEqual(self.store.session(token), view)
                with connect(self.path) as db:
                    self.assertEqual(db.execute("SELECT last_seen_at FROM sessions").fetchone(), (last_touch + 60,))

    def test_due_refresh_rechecks_expiry_and_revocation_after_waiting_for_writer(self):
        start = 2_000_000_000
        waiting = threading.Event()

        class ObservedStore(OwnerStore):
            def transaction(self, *, write=False):
                if write:
                    waiting.set()
                return super().transaction(write=write)

        reader = ObservedStore(self.path, self.migrations)
        with patch("backend.owner.time.time", return_value=start) as clock, ThreadPoolExecutor(1) as pool:
            token, _ = self.own()
            for outcome in ("idle expiry", "revocation"):
                with self.subTest(outcome=outcome):
                    waiting.clear()
                    clock.return_value = start + 60
                    with connect(self.path, writable=True) as writer, atomic(writer):
                        if outcome == "revocation":
                            writer.execute("UPDATE sessions SET revoked_at=?", (start + 60,))
                        result = pool.submit(reader.session, token)
                        self.assertTrue(waiting.wait(timeout=5), "reader did not request its due refresh")
                        if outcome == "idle expiry":
                            clock.return_value = start + IDLE_TTL
                    with self.assertRaises(OwnerError) as denied:
                        result.result(timeout=5)
                    self.assertEqual(denied.exception.status, 401)
                    with connect(self.path) as db:
                        self.assertEqual(db.execute("SELECT last_seen_at FROM sessions").fetchone(), (start,))

    def test_partial_settings_and_currency_precision(self):
        token, view = self.own()
        self.assertEqual(view.preferences.currency, "INR")
        self.store.save_preferences(token, view.csrf_token, PreferenceChanges(currency="KWD", timezone="UTC"))
        saved = self.store.save_preferences(token, view.csrf_token, PreferenceChanges(theme="dark"))
        self.assertEqual((saved.currency, saved.timezone, saved.theme), ("KWD", "UTC", "dark"))
        with self.assertRaises(OwnerError):
            self.store.save_preferences(token, None, PreferenceChanges(currency="JPY"))
        with connect(self.path) as db:
            self.assertEqual(
                db.execute("SELECT currency,minor_scale FROM book_settings").fetchone(), ("KWD", 3)
            )

    def test_login_limit_persists_until_window_expires(self):
        self.own()
        wrong = Credentials(username=self.credentials.username, password=secrets.token_urlsafe(16))
        with patch("backend.owner.time.time", return_value=2_000_000_000):
            for _ in range(MAX_FAILURES):
                with self.assertRaises(OwnerError) as failure:
                    self.store.login(wrong, None)
                self.assertEqual(failure.exception.status, 401)
            with self.assertRaises(OwnerError) as blocked:
                OwnerStore(self.path, self.migrations).login(self.credentials, None)
            self.assertEqual(blocked.exception.status, 429)
        with patch("backend.owner.time.time", return_value=2_000_000_000 + LOGIN_WINDOW):
            self.assertEqual(self.store.login(self.credentials, None)[1].username, "test.owner")

    def test_copy_preserves_owner_settings_and_invalidates_only_copied_credentials(self):
        token, view = self.own()
        self.store.save_preferences(token, view.csrf_token, PreferenceChanges(theme="dark"))
        recovered = self.path.with_name("recovered.sqlite3")
        self.assertEqual(copy_dataset(self.path, recovered, self.migrations), self.identity)
        restored = OwnerStore(recovered, self.migrations)
        with self.assertRaises(OwnerError):
            restored.session(token)
        self.assertFalse(restored.setup_required())
        self.assertEqual(restored.login(self.credentials, None)[1].preferences.theme, "dark")
        self.assertEqual(self.store.session(token).username, "test.owner")

    def test_invalid_settings_or_orphan_session_fails_recovery_without_publication(self):
        with connect(self.path, writable=True) as db:
            db.execute("PRAGMA foreign_keys=OFF")
            db.execute("INSERT INTO sessions VALUES ('unlinked',1,1,1,1,2,NULL)")
        out = self.path.with_name("new.sqlite3")
        with self.assertRaisesRegex(StorageError, "foreign key"):
            copy_dataset(self.path, out, self.migrations)
        self.assertFalse(out.exists())
        with connect(self.path, writable=True) as db:
            db.execute("DELETE FROM sessions")
            db.execute("DELETE FROM book_settings")
        with self.assertRaisesRegex(StorageError, "settings"):
            inspect_database(self.path, self.migrations, full=True)
        with self.assertRaises(StorageError):
            copy_dataset(self.path, out, self.migrations)
        self.assertFalse(out.exists())

    def test_unowned_copy_requires_a_new_local_setup_proof(self):
        old = self.store.issue_proof()["setup_token"]
        path = self.path.with_name("unowned-copy.db")
        copy_dataset(self.path, path, self.migrations)
        recovered = OwnerStore(path, self.migrations)
        with self.assertRaises(OwnerError):
            recovered.setup(self.form(old))
        recovered.setup(self.form(recovered.issue_proof()["setup_token"]))
        self.assertTrue(self.store.setup_required())
        self.store.setup(self.form(old))

    def test_migrate_baseline_copy_preserves_identity_and_baseline_source(self):
        old, upgraded = self.path.with_name("phase0.db"), self.path.with_name("upgraded.db")
        before = initialize(old, self.migrations[:1])
        copy_dataset(old, upgraded, self.migrations)
        after = migrate(upgraded, self.migrations)
        self.assertEqual((after.dataset_id, after.schema_version), (before.dataset_id, len(self.migrations)))
        self.assertTrue(OwnerStore(upgraded, self.migrations).setup_required())
        self.assertEqual(inspect_database(old, self.migrations[:1], full=True), before)

    def test_listener_configuration(self):
        with (
            patch.dict(os.environ, {"TRACKER_HOST": "0.0.0.0", "TRACKER_BIND_MODE": "local"}),
            self.assertRaises(ValueError),
        ):
            Settings.from_environment()
        with patch.dict(
            os.environ, {"TRACKER_ORIGIN": "https://BOOK.Example:443", "TRACKER_BIND_MODE": "upstream"}
        ):
            self.assertEqual(Settings.from_environment().origin, "https://book.example")
        with patch.dict(os.environ, {"TRACKER_ORIGIN": "http://book.example"}), self.assertRaises(ValueError):
            Settings.from_environment()
