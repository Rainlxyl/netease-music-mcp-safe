"""Fail closed before importing the application; never create an empty restore."""
import os
from contextlib import closing
from pathlib import Path
import re
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[1]
DATABASE_PATH = Path("/data/netease-music-mcp.sqlite3")
PRODUCTION_DATABASE_PATH = Path("/data/music-production.sqlite3")
NOTES_DESTINATION = PRODUCTION_DATABASE_PATH
BOOTSTRAP_FLAG = "MUSIC_RAILWAY_INIT_FRESH"
BOOTSTRAP_MARKER = b"music-fresh-db-v1\n"
MAX_DATABASE_BYTES = 16 * 1024 * 1024
REQUIRED_TABLES = {"previews", "operations", "interaction_notes", "netease_session"}


def configure(env, *, mounted=os.path.ismount, database=DATABASE_PATH):
    port = env.get("PORT", "8080")
    if not port.isascii() or not port.isdecimal() or not 1 <= int(port) <= 65535:
        raise ValueError("INVALID_PORT")
    if not mounted("/data"):
        raise ValueError("PERSISTENT_VOLUME_REQUIRED")
    expected = database.as_posix()
    if env.get("MCP_STORAGE_PATH", expected) != expected:
        raise ValueError("UNEXPECTED_STORAGE_PATH")
    if env.get("MCP_READ_ONLY", "true").lower() != "true":
        raise ValueError("READ_ONLY_PILOT_REQUIRED")
    env.update(MCP_HOST="0.0.0.0", MCP_PORT=str(int(port)),
               MCP_STORAGE_PATH=expected, MCP_READ_ONLY="true")
    return env


def configure_runtime(env, *, mounted=os.path.ismount, initializing=False):
    if env.get("MUSIC_RAILWAY_IMPORT_MODE") == "1" or env.get("MUSIC_RAILWAY_REAL_RESTORE_MODE") == "1":
        raise ValueError("IMPORT_MODE_ACTIVE")
    synthetic = env.get("MUSIC_RAILWAY_SYNTHETIC_MODE") == "1"
    real = env.get("MUSIC_RAILWAY_REAL_RUNTIME") == "1"
    if synthetic == real:
        raise ValueError("EXPLICIT_SINGLE_RUNTIME_REQUIRED")
    if initializing:
        if not real or env.get(BOOTSTRAP_FLAG) != "1":
            raise ValueError("EXPLICIT_REAL_INITIALIZATION_REQUIRED")
    elif env.get(BOOTSTRAP_FLAG, "0") != "0":
        raise ValueError("DISABLE_INITIALIZATION_FLAG_BEFORE_RUNTIME")
    if env.get("NETEASE_COOKIE"):
        raise ValueError("ENVIRONMENT_COOKIE_REJECTED")
    if real:
        if not re.fullmatch(r"https://[a-z0-9-]+\.up\.railway\.app", env.get("MCP_PUBLIC_URL", "")):
            raise ValueError("RAILWAY_HTTPS_ORIGIN_REQUIRED")
        token = env.get("MCP_ACCESS_TOKEN", "").strip()
        password = env.get("MCP_OAUTH_PASSWORD", "").strip()
        if min(len(token), len(password)) < 32 or token == password:
            raise ValueError("DISTINCT_MCP_AND_OAUTH_CREDENTIALS_REQUIRED")
    configure(env, mounted=mounted, database=PRODUCTION_DATABASE_PATH if real else DATABASE_PATH)
    return synthetic


def validate_database(path):
    path = Path(path)
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_DATABASE_BYTES:
        raise ValueError("RESTORED_DATABASE_REQUIRED")
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            check_database(db)
    except sqlite3.Error:
        raise ValueError("DATABASE_CHECK_FAILED") from None


def bootstrap_marker_path(database):
    return database.with_name(f".{database.name}.initialized")


def validate_production_database(database):
    marker = bootstrap_marker_path(database)
    if marker.is_symlink() or not marker.is_file():
        raise ValueError("PRODUCTION_INITIALIZATION_MARKER_REQUIRED")
    with marker.open("rb") as marker_file:
        if marker_file.read(len(BOOTSTRAP_MARKER) + 1) != BOOTSTRAP_MARKER:
            raise ValueError("PRODUCTION_INITIALIZATION_MARKER_INVALID")
    if database.is_symlink() or not database.is_file():
        raise ValueError("PRODUCTION_DATABASE_MISSING_STOP")
    validate_database(database)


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
        synthetic = configure_runtime(os.environ)
        if synthetic:
            validate_database(DATABASE_PATH)
        else:
            validate_production_database(PRODUCTION_DATABASE_PATH)
    except ValueError as error:
        raise SystemExit(str(error)) from None
    except OSError:
        raise SystemExit("DATABASE_STARTUP_IO_FAILED") from None
    # Existing application validates access token length, OAuth, timezone, etc.
    sys.path.insert(0, str(ROOT))
    import server
    if synthetic:
        from railway_fixture import configure_fixture
        configure_fixture(server, DATABASE_PATH)
    server.main()


if __name__ == "__main__":
    main()
