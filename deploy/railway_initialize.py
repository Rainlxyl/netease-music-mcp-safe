"""Run once against the approved Music production volume at container startup."""
from contextlib import closing
import hashlib
import io
import os
import sqlite3
import sys

from railway_entry import (
    BOOTSTRAP_MARKER, PRODUCTION_DATABASE_PATH, ROOT, bootstrap_marker_path,
    configure_runtime, validate_production_database,
)
from railway_import import restore


def sync_directory(directory):
    if os.name == "posix":
        descriptor = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)


def initialize_database(database):
    from persistence import PersistentStore

    marker = bootstrap_marker_path(database)
    occupied = (database, marker, *(str(database) + suffix for suffix in ("-wal", "-shm", "-journal")))
    if any(os.path.lexists(path) for path in occupied):
        raise ValueError("PRODUCTION_INITIALIZATION_ALREADY_RESERVED_OR_OCCUPIED")
    with closing(sqlite3.connect(":memory:")) as db:
        PersistentStore.initialize_schema(db)
        db.commit()
        snapshot = db.serialize()
    # A reservation survives interruption and prevents a second bootstrap after
    # loss of a database. Startup still validates the database independently.
    try:
        fd = os.open(marker, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        raise ValueError("PRODUCTION_INITIALIZATION_ALREADY_RESERVED_OR_OCCUPIED") from None
    with os.fdopen(fd, "wb") as output:
        output.write(BOOTSTRAP_MARKER)
        output.flush()
        os.fsync(output.fileno())
    sync_directory(database.parent)
    restore(io.BytesIO(snapshot), database, len(snapshot), hashlib.sha256(snapshot).hexdigest())
    sync_directory(database.parent)
    validate_production_database(database)


def main():
    try:
        if len(sys.argv) != 1:
            raise ValueError("INITIALIZER_ACCEPTS_NO_ARGUMENTS")
        configure_runtime(os.environ, initializing=True)
        sys.path.insert(0, str(ROOT))
        initialize_database(PRODUCTION_DATABASE_PATH)
    except ValueError as error:
        raise SystemExit(str(error)) from None
    except (OSError, sqlite3.Error):
        raise SystemExit("INITIALIZATION_IO_FAILED_INSPECT_VOLUME_BEFORE_RETRY") from None
    print("PASS_FRESH_PRODUCTION_DATABASE", flush=True)


if __name__ == "__main__":
    main()
