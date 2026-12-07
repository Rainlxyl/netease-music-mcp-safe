"""Exercise first publication and fail-closed startup with disposable data."""
from contextlib import closing
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

DEPLOY = Path(__file__).resolve().parents[1] / "deploy"
sys.path.insert(0, str(DEPLOY))
import railway_entry as entry
from railway_initialize import initialize_database
sys.path.pop(0)


class FreshDatabaseTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.database = Path(directory) / entry.PRODUCTION_DATABASE_PATH.name
        self.fixture = self.database.with_name(entry.DATABASE_PATH.name)
        self.fixture.write_bytes(b"accepted synthetic fixture")

    def test_initialization_and_restart_in_a_new_process(self):
        initialize_database(self.database)
        with closing(sqlite3.connect(self.database)) as db:
            for table in entry.REQUIRED_TABLES:
                self.assertEqual(db.execute(f"SELECT count(*) FROM {table}").fetchone(), (0,))
            db.execute(
                "INSERT INTO interaction_notes VALUES('restart-probe','u',1,NULL,'fixture','marker','private','now','now',1,NULL)"
            )
            db.commit()
        child = (
            "import sqlite3,sys; from pathlib import Path; sys.path.insert(0,sys.argv[1]);"
            "from railway_entry import validate_production_database;"
            "validate_production_database(Path(sys.argv[2]));"
            "db=sqlite3.connect(sys.argv[2],uri=True);"
            "assert db.execute('SELECT note_id FROM interaction_notes').fetchone()==('restart-probe',); db.close()"
        )
        subprocess.run([sys.executable, "-B", "-c", child, str(DEPLOY), str(self.database)],
                       check=True, timeout=15, capture_output=True)
        before = self.database.read_bytes()
        with self.assertRaisesRegex(ValueError, "ALREADY_RESERVED_OR_OCCUPIED"):
            initialize_database(self.database)
        self.assertEqual(self.database.read_bytes(), before)
        self.assertEqual(self.fixture.read_bytes(), b"accepted synthetic fixture")

    def test_missing_after_initialization_stays_missing(self):
        initialize_database(self.database)
        self.database.unlink()
        with self.assertRaisesRegex(ValueError, "PRODUCTION_DATABASE_MISSING_STOP"):
            entry.validate_production_database(self.database)
        with self.assertRaisesRegex(ValueError, "ALREADY_RESERVED_OR_OCCUPIED"):
            initialize_database(self.database)
        self.assertFalse(self.database.exists())

    def test_failed_publish_retains_reservation(self):
        with patch("railway_initialize.restore", side_effect=OSError("fixture failure")):
            with self.assertRaises(OSError):
                initialize_database(self.database)
        self.assertTrue(entry.bootstrap_marker_path(self.database).is_file())
        with self.assertRaisesRegex(ValueError, "ALREADY_RESERVED_OR_OCCUPIED"):
            initialize_database(self.database)

    def test_existing_db_or_sidecar_blocks_first_initialization(self):
        for path in (self.database, self.database.with_name(self.database.name + "-wal")):
            with self.subTest(path=path.name):
                path.write_bytes(b"occupied")
                with self.assertRaisesRegex(ValueError, "ALREADY_RESERVED_OR_OCCUPIED"):
                    initialize_database(self.database)
                self.assertEqual(path.read_bytes(), b"occupied")
                path.unlink()

    def test_only_explicit_real_mode_bootstraps_and_real_runtime_skips_fixture(self):
        env = {"MUSIC_RAILWAY_REAL_RUNTIME": "1", "MCP_PUBLIC_URL": "https://test.up.railway.app",
               "MCP_ACCESS_TOKEN": "a" * 32, "MCP_OAUTH_PASSWORD": "b" * 32}
        initialize = {**env, entry.BOOTSTRAP_FLAG: "1"}
        mounted = lambda _: True
        configure = entry.configure_runtime
        with self.assertRaisesRegex(ValueError, "EXPLICIT_REAL_INITIALIZATION_REQUIRED"):
            configure(env, mounted=mounted, initializing=True)
        self.assertFalse(configure(initialize, mounted=mounted, initializing=True))
        with self.assertRaisesRegex(ValueError, "DISABLE_INITIALIZATION_FLAG_BEFORE_RUNTIME"):
            configure(initialize, mounted=mounted)
        self.assertFalse(configure({**env, entry.BOOTSTRAP_FLAG: "0"}, mounted=mounted))
        with self.assertRaisesRegex(ValueError, "EXPLICIT_REAL_INITIALIZATION_REQUIRED"):
            configure({"MUSIC_RAILWAY_SYNTHETIC_MODE": "1", entry.BOOTSTRAP_FLAG: "1"},
                      mounted=mounted, initializing=True)
        self.assertFalse(configure(env, mounted=mounted))
        main = Mock()
        fixture = Mock(side_effect=AssertionError("synthetic fixture was called"))
        with (
            patch.dict("os.environ", env, clear=True),
            patch.dict(sys.modules, {"server": SimpleNamespace(main=main),
                                     "railway_fixture": SimpleNamespace(configure_fixture=fixture)}),
            patch.object(entry, "configure_runtime", side_effect=lambda value: configure(value, mounted=mounted)),
            patch.object(entry, "validate_production_database") as validate,
            patch.object(sys, "path", list(sys.path)),
        ):
            entry.main()
        validate.assert_called_once_with(entry.PRODUCTION_DATABASE_PATH)
        main.assert_called_once_with()
        fixture.assert_not_called()
