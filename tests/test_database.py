import shutil
import sqlite3
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

from backend.config import MIGRATIONS
from backend.database import initialize, inspect_database, load_migrations, migrate
from backend.storage import StorageError, atomic, connect


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / 'book #1.sqlite3'
        self.scripts = self.root / 'migrations'
        # Runner tests append synthetic migrations after the immutable first release.
        self.scripts.mkdir()
        shutil.copy2(MIGRATIONS / '0001_dataset.sql', self.scripts)
        self.manifest = load_migrations(self.scripts)
        self.original = initialize(self.path, self.manifest)

    def add_sql(self, name, sql):
        (self.scripts / name).write_text(sql, encoding='utf-8')
        return load_migrations(self.scripts)

    def test_creation_and_dataset_identity(self):
        other = initialize(self.root / 'other.sqlite3', self.manifest)
        self.assertNotEqual(self.original.dataset_id, other.dataset_id)
        with self.assertRaises(StorageError):
            initialize(self.path, self.manifest)
        with connect(self.path, writable=True) as db:
            for sql in ["UPDATE dataset SET dataset_id = lower(hex(randomblob(16)))", 'DELETE FROM dataset',
                        'INSERT OR REPLACE INTO dataset(singleton,dataset_id) VALUES(1,lower(hex(randomblob(16))))']:
                with self.subTest(sql=sql), self.assertRaises(sqlite3.IntegrityError):
                    db.execute(sql)
        self.assertEqual(inspect_database(self.path, self.manifest, full=True), self.original)

    def test_only_explicit_init_can_create_a_database(self):
        missing = self.root / 'missing.sqlite3'
        for operation in [migrate, inspect_database]:
            with self.subTest(operation=operation.__name__), self.assertRaises(sqlite3.OperationalError):
                operation(missing, self.manifest)
            self.assertFalse(missing.exists())

    def test_foreign_database_is_not_modified(self):
        foreign = self.root / 'elsewhere.db'
        with closing(sqlite3.connect(foreign)) as db:
            db.execute('CREATE TABLE owned_by_another_app (id INTEGER)')
        before = foreign.read_bytes()
        with self.assertRaisesRegex(StorageError, 'Not a Tracker dataset'):
            migrate(foreign, self.manifest)
        self.assertEqual(foreign.read_bytes(), before)

    def test_pending_migrations_must_be_explicit_and_rerunnable(self):
        next_manifest = self.add_sql('0002_new.sql', 'CREATE TABLE names(name TEXT NOT NULL) STRICT;')
        with self.assertRaisesRegex(StorageError, 'pending'):
            inspect_database(self.path, next_manifest)
        self.assertEqual(inspect_database(self.path, next_manifest, current=False), self.original)
        upgraded = migrate(self.path, next_manifest)
        self.assertEqual((upgraded.dataset_id, upgraded.schema_version), (self.original.dataset_id, 2))
        self.assertEqual(migrate(self.path, next_manifest), upgraded)
        with self.assertRaisesRegex(StorageError, 'history'):
            migrate(self.path, self.manifest)

    def test_failed_batch_rolls_back_schema_data_and_history_on_reopen(self):
        self.add_sql('0002_new.sql', "CREATE TABLE notes(n TEXT); INSERT INTO notes VALUES('a;b');")
        broken = self.add_sql('0003_broken.sql', 'CREATE TABLE more(id INTEGER); INSERT INTO absent VALUES(1);')
        with self.assertRaises(sqlite3.OperationalError):
            migrate(self.path, broken)
        self.assertEqual(inspect_database(self.path, self.manifest, full=True), self.original)
        with connect(self.path) as db:
            self.assertEqual(db.execute("SELECT name FROM sqlite_schema WHERE name IN ('notes','more')").fetchall(), [])

    def test_sql_script_cannot_commit_outside_the_runner(self):
        broken = self.add_sql('0002_commit.sql', 'CREATE TABLE stray(id INTEGER); COMMIT;')
        with self.assertRaises(sqlite3.DatabaseError):
            migrate(self.path, broken)
        with connect(self.path) as db:
            self.assertFalse(db.execute("SELECT 1 FROM sqlite_schema WHERE name = 'stray'").fetchone())
        self.assertEqual(inspect_database(self.path, self.manifest), self.original)

    def test_checked_column_addition_and_identity_replacement(self):
        self.add_sql('0002_accounts.sql', 'CREATE TABLE accounts(id INTEGER PRIMARY KEY) STRICT;')
        valid = self.add_sql('0003_scale.sql', 'ALTER TABLE accounts ADD COLUMN scale INTEGER NOT NULL '
                             'DEFAULT 2 CHECK(scale BETWEEN 0 AND 9);')
        state = migrate(self.path, valid)
        self.assertEqual(state.dataset_id, self.original.dataset_id)
        broken = self.add_sql('0004_replace.sql', 'DROP TRIGGER dataset_no_update; '
                              'UPDATE dataset SET dataset_id=lower(hex(randomblob(16)));')
        with self.assertRaisesRegex(StorageError, 'identity'):
            migrate(self.path, broken)
        self.assertEqual(inspect_database(self.path, valid, full=True), state)

    def test_migration_checksum_and_sequence_validation(self):
        original_file = next(self.scripts.glob('*.sql'))
        text = original_file.read_text(encoding='utf-8')
        original_file.write_bytes(text.replace('\n', '\r\n').encode())
        self.assertEqual(load_migrations(self.scripts), self.manifest)
        original_file.write_text(text + '\n-- edited after application\n', encoding='utf-8')
        with self.assertRaisesRegex(StorageError, 'history'):
            migrate(self.path, load_migrations(self.scripts))
        with self.assertRaisesRegex(StorageError, 'contiguous'):
            self.add_sql('0003_gap.sql', 'SELECT 1;')

    def test_two_migrators_apply_the_same_script_once(self):
        next_manifest = self.add_sql('0002_probe.sql', 'CREATE TABLE probe(n INTEGER); INSERT INTO probe VALUES(7);')
        start = threading.Barrier(2)

        def upgrade(_):
            start.wait(timeout=5)
            return migrate(self.path, next_manifest)

        with ThreadPoolExecutor(2) as pool:
            first, second = pool.map(upgrade, range(2))
        self.assertEqual(first, second)
        with connect(self.path) as db:
            self.assertEqual(db.execute('SELECT n FROM probe').fetchall(), [(7,)])
            self.assertEqual(db.execute('SELECT count(*) FROM schema_migrations').fetchone(), (2,))

    def test_deferred_constraint_failure_at_commit_rolls_back_linked_writes(self):
        with connect(self.path, writable=True) as db:
            db.execute('CREATE TABLE parent(id INTEGER PRIMARY KEY)')
            db.execute('CREATE TABLE child(parent_id INTEGER REFERENCES parent DEFERRABLE INITIALLY DEFERRED)')
            with self.assertRaises(sqlite3.IntegrityError), atomic(db):
                db.execute('INSERT INTO parent VALUES(1)')
                db.execute('INSERT INTO child VALUES(2)')
        with connect(self.path) as db:
            for table in ['parent', 'child']:
                self.assertEqual(db.execute(f'SELECT count(*) FROM {table}').fetchone(), (0,))
