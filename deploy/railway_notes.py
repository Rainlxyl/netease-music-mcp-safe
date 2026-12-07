"""Construct a fresh Music database containing only explicitly selected notes."""
from contextlib import closing
import sqlite3

from persistence import PersistentStore

from railway_entry import MAX_DATABASE_BYTES, check_database

NOTE_COLUMNS = (
    "note_id", "user_id", "playlist_id", "song_id", "author", "content", "visibility",
    "created_at", "updated_at", "version", "deleted_at",
)


def derive_notes(snapshot: bytes, note_ids: list[str]) -> bytes:
    if not 100 <= len(snapshot) <= MAX_DATABASE_BYTES or not snapshot.startswith(b"SQLite format 3\0"):
        raise ValueError("SOURCE_SNAPSHOT_INVALID")
    if snapshot[18:20] not in (b"\x01\x01", b"\x02\x02"):
        raise ValueError("SOURCE_JOURNAL_MODE_INVALID")
    if not 1 <= len(note_ids) <= 1000 or any(not isinstance(x, str) or not 1 <= len(x) <= 128 for x in note_ids):
        raise ValueError("EXPLICIT_NOTE_IDS_REQUIRED")
    if len(set(note_ids)) != len(note_ids):
        raise ValueError("DUPLICATE_NOTE_IDS")

    names = ", ".join(NOTE_COLUMNS)
    params = ", ".join("?" for _ in NOTE_COLUMNS)
    with closing(sqlite3.connect(":memory:")) as source, closing(sqlite3.connect(":memory:")) as target:
        source.deserialize(snapshot[:18] + b"\x01\x01" + snapshot[20:])
        check_database(source, full=True)
        relation = source.execute("SELECT wr, strict, type FROM pragma_table_list WHERE schema='main' AND name='interaction_notes'").fetchone()
        if relation is None or relation[2] != "table":
            raise ValueError("SOURCE_NOTE_TABLE_INVALID")
        PersistentStore.initialize_schema(target)
        for note_id in note_ids:
            rows = source.execute(f"SELECT {names} FROM main.interaction_notes WHERE note_id=? AND deleted_at IS NULL LIMIT 2", (note_id,)).fetchall()
            if len(rows) != 1 or rows[0][0] != note_id:
                raise ValueError("SELECTED_NOTE_MISSING_OR_DELETED")
            target.execute(f"INSERT INTO interaction_notes ({names}) VALUES ({params})", rows[0])
        target.commit()
        check_database(target, full=True)
        result = target.serialize()
        if len(result) > MAX_DATABASE_BYTES:
            raise ValueError("DERIVED_DATABASE_LIMIT")
        return result
