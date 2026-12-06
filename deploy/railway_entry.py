"""Fail closed before importing the application; never create an empty restore."""
import os
from pathlib import Path
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[1]


def configure(env, *, mounted=os.path.ismount):
    port = env.get("PORT", "8080")
    if not port.isascii() or not port.isdecimal() or not 1 <= int(port) <= 65535:
        raise ValueError("INVALID_PORT")
    if not mounted("/data"):
        raise ValueError("PERSISTENT_VOLUME_REQUIRED")
    expected = "/data/netease-music-mcp.sqlite3"
    if env.get("MCP_STORAGE_PATH", expected) != expected:
        raise ValueError("UNEXPECTED_STORAGE_PATH")
    if env.get("MCP_READ_ONLY", "true").lower() != "true":
        raise ValueError("READ_ONLY_PILOT_REQUIRED")
    env.update(MCP_HOST="0.0.0.0", MCP_PORT=str(int(port)),
               MCP_STORAGE_PATH=expected, MCP_READ_ONLY="true")
    return env


def validate_database(path):
    path = Path(path)
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 16 * 1024 * 1024:
        raise ValueError("RESTORED_DATABASE_REQUIRED")
    try:
        with sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True) as db:
            db.execute("PRAGMA query_only=ON")
            if db.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                raise ValueError("DATABASE_CHECK_FAILED")
            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not {"previews", "operations", "interaction_notes"}.issubset(tables):
                raise ValueError("DATABASE_SCHEMA_MISMATCH")
    except sqlite3.Error:
        raise ValueError("DATABASE_CHECK_FAILED") from None


def main():
    try:
        configure(os.environ)
        validate_database(os.environ["MCP_STORAGE_PATH"])
    except ValueError as error:
        raise SystemExit(str(error)) from None
    # Existing application validates access token length, OAuth, timezone, etc.
    sys.path.insert(0, str(ROOT))
    from server import main as serve
    serve()


if __name__ == "__main__":
    main()
