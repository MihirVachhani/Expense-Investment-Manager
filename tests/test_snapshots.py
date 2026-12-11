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
from backend.snapshots import copy_dataset
from backend.storage import StorageError, connect


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.live = self.root / 'live.sqlite3'
        self.backup = self.root / 'snapshots' / 'copy.sqlite3'
        self.restored = self.root / 'recovered.sqlite3'
        self.manifest = load_migrations()
        self.original = initialize(self.live, self.manifest)

    def test_online_backup_captures_committed_wal_and_excludes_open_write(self):
        with connect(self.live, writable=True) as writer:
            self.assertEqual(writer.execute('PRAGMA journal_mode=WAL').fetchone(), ('wal',))
            writer.execute('PRAGMA wal_autocheckpoint=0')
            writer.execute('CREATE TABLE probe(n INTEGER NOT NULL) STRICT')
            writer.execute('INSERT INTO probe VALUES(17)')
            writer.execute('BEGIN IMMEDIATE')
            writer.execute('INSERT INTO probe VALUES(23)')
            self.assertGreater(Path(str(self.live) + '-wal').stat().st_size, 0)
            self.assertEqual(copy_dataset(self.live, self.backup, self.manifest), self.original)
            writer.execute('COMMIT')
            self.assertEqual(writer.execute('SELECT count(*) FROM probe').fetchone(), (2,))
        self.assertEqual(list(self.backup.parent.iterdir()), [self.backup])
        self.assertEqual(copy_dataset(self.backup, self.restored, self.manifest), self.original)
        with connect(self.restored) as db:
            self.assertEqual(db.execute('PRAGMA journal_mode').fetchone(), ('delete',))
            self.assertEqual(db.execute('SELECT n FROM probe').fetchall(), [(17,)])

    def test_preserves_existing_snapshot_live_book_and_orphan_sidecars(self):
        copy_dataset(self.live, self.backup, self.manifest)
        for source, target in [(self.live, self.backup), (self.backup, self.live), (self.live, self.live)]:
            before = target.read_bytes()
            with self.subTest(target=target), self.assertRaises(StorageError):
                copy_dataset(source, target, self.manifest)
            self.assertEqual(target.read_bytes(), before)
        orphan = Path(str(self.restored) + '-wal')
        orphan.write_bytes(b'old-sidecar')
        with self.assertRaises(StorageError):
            copy_dataset(self.backup, self.restored, self.manifest)
        self.assertFalse(self.restored.exists())
        self.assertEqual(orphan.read_bytes(), b'old-sidecar')

    def test_corrupt_or_missing_source_does_not_publish_a_restore(self):
        source = self.root / 'broken.sqlite3'
        with self.assertRaises(sqlite3.Error):
            copy_dataset(source, self.restored, self.manifest)
        self.assertFalse(source.exists())
        source.write_bytes(b'not a database')
        with self.assertRaises(sqlite3.DatabaseError):
            copy_dataset(source, self.restored, self.manifest)
        self.assertFalse(self.restored.exists())
        self.assertFalse(list(self.root.glob('.tracker-stage-*')))

    def test_recover_recognized_older_schema_then_upgrade_only_the_recovered_copy(self):
        scripts = self.root / 'new-release'
        shutil.copytree(MIGRATIONS, scripts)
        version = self.original.schema_version + 1
        (scripts / f'{version:04d}_marker.sql').write_text('CREATE TABLE marker(id INTEGER PRIMARY KEY) STRICT;', encoding='utf-8')
        newer = load_migrations(scripts)
        self.assertEqual(copy_dataset(self.live, self.backup, newer), self.original)
        self.assertEqual(copy_dataset(self.backup, self.restored, newer), self.original)
        with self.assertRaisesRegex(StorageError, 'pending'):
            inspect_database(self.restored, newer)
        upgraded = migrate(self.restored, newer)
        self.assertEqual((upgraded.dataset_id, upgraded.schema_version), (self.original.dataset_id, version))
        for original in [self.live, self.backup]:
            self.assertEqual(inspect_database(original, self.manifest, full=True), self.original)

    def test_foreign_key_violation_rejects_the_copy_before_publication(self):
        with closing(sqlite3.connect(self.live, isolation_level=None)) as db:
            db.execute('PRAGMA foreign_keys=OFF')
            db.execute('CREATE TABLE master(id INTEGER PRIMARY KEY)')
            db.execute('CREATE TABLE detail(ref INTEGER REFERENCES master)')
            db.execute('INSERT INTO detail VALUES(1)')
        with self.assertRaisesRegex(StorageError, 'foreign key'):
            copy_dataset(self.live, self.backup, self.manifest)
        self.assertFalse(self.backup.exists())
        self.assertEqual(list(self.backup.parent.iterdir()), [])

    def test_two_restores_racing_to_one_destination_publish_exactly_once(self):
        copy_dataset(self.live, self.backup, self.manifest)
        start = threading.Barrier(2)

        def restore(_):
            start.wait(timeout=5)
            try:
                copy_dataset(self.backup, self.restored, self.manifest)
                return 'published'
            except (FileExistsError, StorageError):
                return 'refused'

        with ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(pool.map(restore, range(2)), ['published', 'refused'])
        self.assertEqual(inspect_database(self.restored, self.manifest, full=True), self.original)
