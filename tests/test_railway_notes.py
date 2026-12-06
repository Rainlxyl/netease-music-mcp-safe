"""Verify the derived database never copies excluded rows or SQLite pages."""
from contextlib import closing
import hashlib
import io
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

from persistence import PersistentStore

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "deploy"))
from railway_import import restore, select_destination
from railway_notes import derive_notes
sys.path.pop(0)


def source_fixture():
    with closing(sqlite3.connect(":memory:")) as db:
        PersistentStore.initialize_schema(db)
        db.execute("PRAGMA secure_delete=OFF")
        db.execute("CREATE TABLE obsolete(contents TEXT)")
        db.execute("INSERT INTO obsolete VALUES(?)", ("old_free_page_marker" * 512,))
        db.execute("DROP TABLE obsolete")
        db.execute("INSERT INTO netease_session VALUES(1,'old_cookie_marker','old_csrf_marker','ok','fixture','now',NULL,NULL)")
        db.execute("INSERT INTO operations(operation_id,user_id,operation,sanitized_arguments_json,created_at,status,reversible) VALUES('old_operation_marker','u','fixture','{}','now','done',0)")
        for note_id, content, deleted in (("keep", "selected", None), ("skip", "unselected_marker", None), ("deleted", "deleted_marker", "now")):
            db.execute("INSERT INTO interaction_notes VALUES(?, 'u', 1, NULL, 'author', ?, 'private', 'now', 'now', 1, ?)", (note_id, content, deleted))
        db.commit()
        return db.serialize()


class NotesDerivationTests(unittest.TestCase):
    def test_production_import_target_is_fixed_and_requires_separate_mode(self):
        args = ["--notes-only", "1024", "a" * 64]
        for env in ({}, {"MUSIC_RAILWAY_REAL_RESTORE_MODE": "1", "MUSIC_RAILWAY_SYNTHETIC_MODE": "1"}):
            with self.assertRaisesRegex(ValueError, "NOTES_RESTORE_MODE_REQUIRED"):
                select_destination(args, env)
        env = {"MUSIC_RAILWAY_REAL_RESTORE_MODE": "1"}
        destination, metadata = select_destination(args, env)
        self.assertEqual(destination.as_posix(), "/data/music-production.sqlite3")
        self.assertEqual(metadata, args[1:])
        with self.assertRaisesRegex(ValueError, "EXPLICIT_NOTES_TARGET_REQUIRED"):
            select_destination(args[1:], env)

    def test_failure_keeps_existing_files_and_leaves_no_new_restore(self):
        payload = derive_notes(source_fixture(), ["keep"])
        digest = hashlib.sha256(payload).hexdigest()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            existing = root / "synthetic.sqlite3"
            existing.write_bytes(b"previous fixture")
            destination = root / "music-production.sqlite3"
            for message in (payload[:-1], payload + b"x"):
                with self.assertRaisesRegex(ValueError, "INPUT_LENGTH_OR_HASH_MISMATCH"):
                    restore(io.BytesIO(message), destination, len(payload), digest)
            with patch("railway_import.os.link", side_effect=OSError("synthetic publish failure")):
                with self.assertRaises(OSError):
                    restore(io.BytesIO(payload), destination, len(payload), digest)
            self.assertEqual(list(root.iterdir()), [existing])
            self.assertEqual(existing.read_bytes(), b"previous fixture")

    def test_only_selected_rows_survive_real_import_and_reopen(self):
        source = source_fixture()
        for marker in (b"old_free_page_marker", b"old_cookie_marker", b"old_operation_marker", b"unselected_marker", b"deleted_marker"):
            self.assertIn(marker, source)
        derived = derive_notes(source, ["keep"])
        for marker in (b"old_free_page_marker", b"old_cookie_marker", b"old_operation_marker", b"unselected_marker", b"deleted_marker"):
            self.assertNotIn(marker, derived)
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / "notes.sqlite3"
            digest = hashlib.sha256(derived).hexdigest()
            receipt = restore(io.BytesIO(derived), destination, len(derived), digest, include_digest=True)
            self.assertEqual(receipt, {"status": "PASS_IMPORT_INTEGRITY", "bytes": len(derived), "sha256": digest})
            with closing(sqlite3.connect(destination)) as readback:
                self.assertEqual(readback.execute("SELECT note_id,content FROM interaction_notes").fetchall(), [("keep", "selected")])
                for table in ("netease_session", "previews", "operations"):
                    self.assertEqual(readback.execute(f"SELECT count(*) FROM {table}").fetchone(), (0,))
                self.assertEqual(readback.execute("PRAGMA freelist_count").fetchone(), (0,))
            with self.assertRaisesRegex(ValueError, "DESTINATION_OCCUPIED"):
                restore(io.BytesIO(derived), destination, len(derived), digest)
            self.assertEqual(hashlib.sha256(destination.read_bytes()).hexdigest(), digest)

    def test_invalid_selection_fails_before_publish(self):
        source = source_fixture()
        for note_ids in ([], ["missing"], ["deleted"], ["keep", "keep"]):
            with self.subTest(note_ids=note_ids), self.assertRaises(ValueError):
                derive_notes(source, note_ids)
