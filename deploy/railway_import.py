"""Import one authenticated logical SQLite snapshot over binary stdin."""
from contextlib import closing
import hashlib
import hmac
import io
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import tempfile

from railway_entry import DATABASE_PATH, MAX_DATABASE_BYTES, NOTES_DESTINATION, check_database


def select_destination(args, env):
    if args[:1] == ["--notes-only"]:
        if env.get("MUSIC_RAILWAY_REAL_RESTORE_MODE") != "1" or env.get("MUSIC_RAILWAY_SYNTHETIC_MODE") == "1":
            raise ValueError("NOTES_RESTORE_MODE_REQUIRED")
        return NOTES_DESTINATION, args[1:]
    if env.get("MUSIC_RAILWAY_REAL_RESTORE_MODE") == "1":
        raise ValueError("EXPLICIT_NOTES_TARGET_REQUIRED")
    return DATABASE_PATH, args


def restore(stream, destination, expected_bytes, expected_sha256, *, include_digest=False):
    if not 100 <= expected_bytes <= MAX_DATABASE_BYTES or not re.fullmatch(r"[0-9a-f]{64}", expected_sha256):
        raise ValueError("INVALID_EXPECTED_METADATA")
    # Existing databases (even broken symlinks) and journal companions all block import.
    if any(os.path.lexists(str(destination) + suffix) for suffix in ("", "-wal", "-shm", "-journal")):
        raise ValueError("DESTINATION_OCCUPIED")
    data = stream.read(expected_bytes + 1)
    if len(data) != expected_bytes or not hmac.compare_digest(hashlib.sha256(data).hexdigest(), expected_sha256):
        raise ValueError("INPUT_LENGTH_OR_HASH_MISMATCH")
    if not data.startswith(b"SQLite format 3\0") or data[18:20] not in (b"\x01\x01", b"\x02\x02"):
        raise ValueError("INVALID_SQLITE_HEADER")
    # Accepted backup format is a logical SQLite snapshot, not a live DB/WAL pair.
    # Match the original backup verifier's normalization for deserialize.
    database = data[:18] + b"\x01\x01" + data[20:]
    try:
        with closing(sqlite3.connect(":memory:")) as db:
            db.deserialize(database)
            check_database(db, full=True)
    except sqlite3.Error:
        raise ValueError("DATABASE_CHECK_FAILED") from None

    # Private staging on the approved destination volume. A hard link publishes
    # the verified inode atomically and fails if another importer won the race.
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(dir=destination.parent, prefix=".music-import-", delete=False) as temp:
            temp_path = Path(temp.name)
            temp.write(database)
            temp.flush()
            os.fsync(temp.fileno())
        with temp_path.open("rb") as saved:
            disk_hash = hashlib.file_digest(saved, "sha256").hexdigest()
        if not hmac.compare_digest(disk_hash, hashlib.sha256(database).hexdigest()):
            raise ValueError("DESTINATION_READBACK_MISMATCH")
        if include_digest and not hmac.compare_digest(disk_hash, expected_sha256):
            raise ValueError("NOTES_REQUIRE_CANONICAL_BINARY")
        os.link(temp_path, destination)
    except FileExistsError:
        raise ValueError("DESTINATION_OCCUPIED") from None
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)
    receipt = {"status": "PASS_IMPORT_INTEGRITY", "bytes": len(database)}
    if include_digest:
        receipt["sha256"] = disk_hash
    return receipt


def main():
    if os.environ.get("MUSIC_RAILWAY_IMPORT_MODE") != "1" or not os.path.ismount("/data"):
        raise SystemExit("IMPORT_REQUIRES_MOUNT_AND_EXPLICIT_MODE")
    try:
        destination, args = select_destination(sys.argv[1:], os.environ)
        if args == ["--seed-synthetic"] and os.environ.get("MUSIC_RAILWAY_SYNTHETIC_MODE") == "1":
            from railway_fixture import fixture_snapshot
            data = fixture_snapshot(tempfile.gettempdir())
            receipt = restore(io.BytesIO(data), DATABASE_PATH, len(data), hashlib.sha256(data).hexdigest())
        elif len(args) == 2 and re.fullmatch(r"[0-9]{1,8}", args[0]) and not sys.stdin.isatty():
            receipt = restore(sys.stdin.buffer, destination, int(args[0]), args[1],
                              include_digest=(destination == NOTES_DESTINATION))
        else:
            raise ValueError("IMPORT_REQUIRES_BINARY_STDIN_OR_SYNTHETIC_FIXTURE")
    except ValueError as error:
        raise SystemExit(str(error)) from None
    except (OSError, sqlite3.Error, AttributeError):
        raise SystemExit("IMPORT_IO_OR_SQLITE_UNAVAILABLE_CHECK_TARGET_BEFORE_RETRY") from None
    print(json.dumps(receipt), flush=True)


if __name__ == "__main__":
    main()
