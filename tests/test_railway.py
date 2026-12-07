"""Synthetic disk/SQLite restore and reopen only; no provider or listener."""
from contextlib import closing
import hashlib
import io
from pathlib import Path
import sqlite3
import tempfile
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from persistence import PersistentStore

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "deploy"))
import railway_entry as entry
from railway_import import restore
from railway_fixture import configure_fixture, deny_outbound, fixture_snapshot
sys.path.pop(0)


class RailwayTests(unittest.TestCase):
    def test_port_and_readonly_mapping(self):
        env = entry.configure({"PORT": "9123"}, mounted=lambda _: True)
        self.assertEqual(env["MCP_PORT"], "9123")
        self.assertEqual(env["MCP_HOST"], "0.0.0.0")

    def test_real_runtime_requires_opt_in_and_uses_separate_restored_database(self):
        real = {"MUSIC_RAILWAY_REAL_RUNTIME": "1", "MCP_PUBLIC_URL": "https://fixture.up.railway.app",
                "MCP_ACCESS_TOKEN": "t" * 32, "MCP_OAUTH_PASSWORD": "p" * 32}
        env = dict(real)
        self.assertFalse(entry.configure_runtime(env, mounted=lambda _: True))
        self.assertEqual(env["MCP_STORAGE_PATH"], "/data/music-production.sqlite3")
        self.assertEqual(env["MCP_READ_ONLY"], "true")
        for change in ({"MUSIC_RAILWAY_SYNTHETIC_MODE": "1"},
                       {"MUSIC_RAILWAY_IMPORT_MODE": "1"},
                       {"NETEASE_COOKIE": "synthetic-fixture"},
                       {"MCP_OAUTH_PASSWORD": real["MCP_ACCESS_TOKEN"]},
                       {"MCP_PUBLIC_URL": "https://fixture.up.railway.app/fake"},
                       {"MCP_STORAGE_PATH": "/data/netease-music-mcp.sqlite3"}):
            with self.subTest(change=list(change)), self.assertRaises(ValueError):
                entry.configure_runtime({**real, **change}, mounted=lambda _: True)
        synthetic = {"MUSIC_RAILWAY_SYNTHETIC_MODE": "1"}
        self.assertTrue(entry.configure_runtime(synthetic, mounted=lambda _: True))
        self.assertEqual(synthetic["MCP_STORAGE_PATH"], "/data/netease-music-mcp.sqlite3")
        self.assertEqual(env["MCP_READ_ONLY"], "true")

    def test_unsafe_configuration_refused(self):
        for env in ({"PORT": "0"}, {"PORT": "8080;echo"}, {"MCP_READ_ONLY": "false"}, {"MCP_STORAGE_PATH": "/tmp/new.db"}):
            with self.assertRaises(ValueError):
                entry.configure(env, mounted=lambda _: True)
        with self.assertRaises(ValueError):
            entry.configure({}, mounted=lambda _: False)

    def test_missing_or_empty_database_refused(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(ValueError):
                entry.validate_database(Path(temp) / "absent.db")
            empty = Path(temp) / "empty.db"
            with closing(sqlite3.connect(empty)) as db:
                db.execute("CREATE TABLE unrelated(id)")
            with self.assertRaises(ValueError):
                entry.validate_database(empty)

    def test_synthetic_restore_and_reopen(self):
        with tempfile.TemporaryDirectory() as temp:
            source, target = (Path(temp) / name for name in ("synthetic-source.db", "synthetic-restored.db"))
            PersistentStore(str(source)).initialize()
            with closing(sqlite3.connect(source)) as db:
                db.execute("CREATE TABLE migration_fixture(id INTEGER PRIMARY KEY, value TEXT)")
                db.execute("INSERT INTO migration_fixture VALUES(1, 'synthetic-only')")
                db.commit()
            with closing(sqlite3.connect(source)) as src, closing(sqlite3.connect(":memory:")) as dst:
                src.backup(dst)
                payload = dst.serialize()
            received = restore(io.BytesIO(payload), target, len(payload), hashlib.sha256(payload).hexdigest())
            self.assertEqual(received["status"], "PASS_IMPORT_INTEGRITY")
            entry.validate_database(target)
            # New facade/connection models application reopen, not process/container restart.
            PersistentStore(str(target)).initialize()
            with closing(sqlite3.connect(target)) as db:
                self.assertEqual(db.execute("SELECT value FROM migration_fixture").fetchone(), ("synthetic-only",))

    def test_import_rejects_corruption_and_preserves_existing_database(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "target.db"
            raw = b"x" * 512
            digest = hashlib.sha256(raw).hexdigest()
            for invalid in (raw[:-1], raw + b"x", b"y" * len(raw)):
                with self.assertRaisesRegex(ValueError, "INPUT_LENGTH_OR_HASH_MISMATCH"):
                    restore(io.BytesIO(invalid), target, len(raw), digest)
                self.assertFalse(target.exists())
            with self.assertRaisesRegex(ValueError, "INVALID_SQLITE_HEADER"):
                restore(io.BytesIO(raw), target, len(raw), digest)
            target.write_bytes(b"existing")
            with self.assertRaisesRegex(ValueError, "DESTINATION_OCCUPIED"):
                restore(io.BytesIO(raw), target, len(raw), digest)
            self.assertEqual(target.read_bytes(), b"existing")

    def test_pilot_search_reads_restored_fixture_and_blocks_other_routes(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "restored.sqlite3"
            payload = fixture_snapshot(temp)
            restore(io.BytesIO(payload), path, len(payload), hashlib.sha256(payload).hexdigest())
            app = SimpleNamespace()
            with patch("sys.addaudithook") as audit:
                configure_fixture(app, path)
            audit.assert_called_once_with(deny_outbound)
            songs = app.netease_request("https://music.163.com/api/search/get?s=fixture")["result"]["songs"]
            self.assertEqual(songs[0]["name"], "Railway synthetic track")
            with self.assertRaisesRegex(RuntimeError, "SYNTHETIC_UPSTREAM_DISABLED"):
                app.netease_request("https://music.163.com/api/user/playlist")
            with self.assertRaisesRegex(PermissionError, "SYNTHETIC_UPSTREAM_DISABLED"):
                deny_outbound("socket.connect", ())


if __name__ == "__main__":
    unittest.main()
