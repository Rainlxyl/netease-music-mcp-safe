"""Synthetic disk/SQLite restore and reopen only; no provider or listener."""
import importlib.util
from pathlib import Path
import sqlite3
import tempfile
import unittest

from persistence import PersistentStore

spec = importlib.util.spec_from_file_location("railway_entry", Path(__file__).resolve().parents[1] / "deploy/railway_entry.py")
entry = importlib.util.module_from_spec(spec)
spec.loader.exec_module(entry)


class RailwayTests(unittest.TestCase):
    def test_port_and_readonly_mapping(self):
        env = entry.configure({"PORT": "9123"}, mounted=lambda _: True)
        self.assertEqual(env["MCP_PORT"], "9123")
        self.assertEqual(env["MCP_HOST"], "0.0.0.0")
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
            with sqlite3.connect(empty) as db:
                db.execute("CREATE TABLE unrelated(id)")
            with self.assertRaises(ValueError):
                entry.validate_database(empty)

    def test_synthetic_restore_and_reopen(self):
        with tempfile.TemporaryDirectory() as temp:
            source, target = (Path(temp) / name for name in ("synthetic-source.db", "synthetic-restored.db"))
            PersistentStore(str(source)).initialize()
            with sqlite3.connect(source) as db:
                db.execute("CREATE TABLE migration_fixture(id INTEGER PRIMARY KEY, value TEXT)")
                db.execute("INSERT INTO migration_fixture VALUES(1, 'synthetic-only')")
            with sqlite3.connect(source) as src, sqlite3.connect(target) as dst:
                src.backup(dst)
            entry.validate_database(target)
            # New facade/connection models application reopen, not process/container restart.
            PersistentStore(str(target)).initialize()
            with sqlite3.connect(target) as db:
                self.assertEqual(db.execute("SELECT value FROM migration_fixture").fetchone(), ("synthetic-only",))


if __name__ == "__main__":
    unittest.main()
