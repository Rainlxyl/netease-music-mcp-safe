"""Fail closed before importing the application; never create an empty restore."""
import os
from contextlib import closing
from pathlib import Path
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[1]
DATABASE_PATH = Path("/data/netease-music-mcp.sqlite3")
MAX_DATABASE_BYTES = 16 * 1024 * 1024
REQUIRED_TABLES = {"previews", "operations", "interaction_notes", "netease_session"}


def configure(env, *, mounted=os.path.ismount):
    port = env.get("PORT", "8080")
    if not port.isascii() or not port.isdecimal() or not 1 <= int(port) <= 65535:
        raise ValueError("INVALID_PORT")
    if not mounted("/data"):
        raise ValueError("PERSISTENT_VOLUME_REQUIRED")
    expected = DATABASE_PATH.as_posix()
    if env.get("MCP_STORAGE_PATH", expected) != expected:
        raise ValueError("UNEXPECTED_STORAGE_PATH")
    if env.get("MCP_READ_ONLY", "true").lower() != "true":
        raise ValueError("READ_ONLY_PILOT_REQUIRED")
    env.update(MCP_HOST="0.0.0.0", MCP_PORT=str(int(port)),
               MCP_STORAGE_PATH=expected, MCP_READ_ONLY="true")
    return env


def validate_database(path):
    path = Path(path)
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_DATABASE_BYTES:
        raise ValueError("RESTORED_DATABASE_REQUIRED")
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            check_database(db)
    except sqlite3.Error:
        raise ValueError("DATABASE_CHECK_FAILED") from None


def check_database(db, *, full=False):
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("PRAGMA query_only=ON")
    check = "integrity_check" if full else "quick_check"
    if db.execute(f"PRAGMA {check}(1)").fetchone() != ("ok",):
        raise ValueError("DATABASE_CHECK_FAILED")
    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if not REQUIRED_TABLES.issubset(tables):
        raise ValueError("DATABASE_SCHEMA_MISMATCH")


def main():
    try:
        if os.environ.get("MUSIC_RAILWAY_IMPORT_MODE") == "1":
            raise ValueError("IMPORT_MODE_ACTIVE")
        configure(os.environ)
        validate_database(os.environ["MCP_STORAGE_PATH"])
    except ValueError as error:
        raise SystemExit(str(error)) from None
    # Existing application validates access token length, OAuth, timezone, etc.
    sys.path.insert(0, str(ROOT))
    if os.environ.get("MUSIC_RAILWAY_SYNTHETIC_MODE") != "1" or os.environ.get("NETEASE_COOKIE"):
        raise SystemExit("SYNTHETIC_MODE_REQUIRED_FOR_PILOT")
    from railway_fixture import configure_fixture
    import server
    configure_fixture(server, DATABASE_PATH)
    server.main()


if __name__ == "__main__":
    main()
