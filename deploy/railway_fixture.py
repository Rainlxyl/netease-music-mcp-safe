"""Generate and use deliberately synthetic Music data for the approved pilot."""
from contextlib import closing
from pathlib import Path
import sqlite3
import sys
import tempfile
from urllib.parse import urlsplit

FIXTURE_ID = "rain-railway-music-fixture-v1"
FIXTURE_TRACK = "Railway synthetic track"


def fixture_snapshot(directory):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from persistence import PersistentStore

    with tempfile.TemporaryDirectory(dir=directory) as temp:
        path = Path(temp) / "fixture.sqlite3"
        PersistentStore(str(path)).initialize()
        with closing(sqlite3.connect(path)) as source, closing(sqlite3.connect(":memory:")) as snapshot:
            source.execute("CREATE TABLE migration_pilot_fixture(id TEXT PRIMARY KEY, track TEXT NOT NULL)")
            source.execute("INSERT INTO migration_pilot_fixture VALUES(?, ?)", (FIXTURE_ID, FIXTURE_TRACK))
            source.commit()
            source.backup(snapshot)
            return snapshot.serialize()


def deny_outbound(event, _args):
    if event in {"socket.connect", "socket.sendto", "socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr"}:
        raise PermissionError("SYNTHETIC_UPSTREAM_DISABLED")


def configure_fixture(server, path):
    def fixture_track():
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            row = db.execute("SELECT track FROM migration_pilot_fixture WHERE id=?", (FIXTURE_ID,)).fetchone()
        if row != (FIXTURE_TRACK,):
            raise RuntimeError("PILOT_FIXTURE_MISSING")
        return row[0]

    fixture_track()
    sys.addaudithook(deny_outbound)

    def search_fixture(url, *args, **kwargs):
        route = urlsplit(url)
        if (route.hostname, route.path) != ("music.163.com", "/api/search/get"):
            raise RuntimeError("SYNTHETIC_UPSTREAM_DISABLED")
        return {"result": {"songs": [{"id": 1, "name": fixture_track(), "artists": [{"name": "Synthetic artist"}]}]}}

    # Synthetic-only, local provider replacement. Search reads the mounted DB,
    # so successful calls after restart demonstrate persistence of this fixture.
    server.netease_request = search_fixture
