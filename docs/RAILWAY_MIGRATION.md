# Railway Music migration candidate

Draft preparation only: no cloud deployment, real restore or secret upload performed.
Runtime source baseline: `39c995e89498f3044fb964f89f275ecf6b46b0b7`.

## Build and start

Use this repository as the build root; Dockerfile copies exactly four runtime
modules, license, pinned candidate requirements and the entrypoint. Do not upload
any encrypted backup, `.env`, local session, screenshot or wrapper workspace.
Target CPython 3.13.18/Linux amd64. The official image index and PyPI wheel
hashes are pinned. Linux installation and execution are pending.

Mount one persistent volume at `/data`, one replica, fixed port 8080, health `/health`.
`PORT` is mapped to `MCP_PORT`, public listen address is `0.0.0.0`.
`MCP_STORAGE_PATH=/data/netease-music-mcp.sqlite3`; pilot enforces read-only.
Entrypoint refuses a missing mount/database or unrelated database schema instead
of silently starting an empty installation. Existing application startup still
validates token/OAuth/timezone. `/health` is liveness, not full business readiness.

## Variables (names only)

- PORT, MCP_HOST/MCP_PORT: platform mapping; ignore legacy Zeabur PASSWORD.
- MCP_STORAGE_PATH, MCP_READ_ONLY, MCP_DEFAULT_TIMEZONE.
- MCP_ACCESS_TOKEN: private, minimum length enforced by existing application.
- MCP_PUBLIC_URL + MCP_OAUTH_PASSWORD: new HTTPS origin and distinct secret,
  configured together. Never put values in Docker build args, repository or logs.
- NETEASE_COOKIE is optional fallback, not a requirement to expose a cookie.
  Prefer privately verifying/restoring the persisted session, or fresh user QR login.

## Synthetic verification

Set TEMP/TMP to a new task directory on D before running:
`python -B -m unittest discover -s tests -v`.
New `test_railway.py` uses only generated SQLite data and no providers/listeners;
it covers mount/port/write-mode refusal, schema guard, consistent copy and reopen.
Do not describe this as an actual container restart or restored real account.
Existing application tests mock provider responses; review network behavior before
running. Production calls are outside the synthetic phase.

## Isolated Railway import and verification

Use a single new service and one `/data` volume. First deploy with a temporary
start command `sh -c 'python -B /app/deploy/railway_import.py --seed-synthetic && exec sleep 900'`
and both `MUSIC_RAILWAY_IMPORT_MODE=1` and `MUSIC_RAILWAY_SYNTHETIC_MODE=1`.
Set no public domain or application health check at this phase. This generates
the artificial fixture inside the import container and runs the same receiver
used for binary input. Confirm the `PASS_IMPORT_INTEGRITY` receipt before starting
the application. If the import fails, inspect the fixed target before retrying.

For the separate authenticated transfer check, generate the database with `railway_fixture.fixture_snapshot` using a D-drive
temporary directory. Compute its byte count and SHA-256 locally. Pipe bytes from
a subprocess API to the pinned instance via `railway ssh -- python -B
/app/deploy/railway_import.py <bytes> <sha256>`. The importer validates in memory,
stages privately on the target volume, checks disk readback and publishes without
overwriting. Quit if the mount cannot support the atomic operation.

After valid import, unset import mode and restore the Dockerfile start command.
Set `MUSIC_RAILWAY_SYNTHETIC_MODE=1` and supply only dedicated test authentication.
The entrypoint requires the mounted fixture and blocks outbound provider sockets.
MCP `search_song` reads the synthetic track from the mounted database. Verify
health, unauthenticated rejection, authenticated search and OAuth, then restart
and verify the same track. Confirm an actual sleep interval before claiming cold
wake acceptance. This phase is limited to synthetic input and one service.

## Real restore and rollback (separate approval)

1. Choose either accepted 2026-11-25 Music snapshot or a specifically approved
   newer consistent snapshot. Do not assume a later encryption date is newer data.
2. Privately unlock age locally; select only this database, retain authentication
   and member integrity checks in memory. Never upload the age passphrase/archive.
3. In a new recovery-only service, run an approved bounded receiver instead of the
   application. Transfer over verified authenticated Railway transport; SQLite
   input must pass full integrity/schema checks before publishing to the empty
   target. No application writes during import, no old WAL/SHM, no overwrites.
   Receiver code is included. Railway transport, volume and real data acceptance
   remain separate checks. A subsequent reviewed deployment change is required to
   replace the synthetic provider guard with approved real connectivity.
4. Start this entrypoint only after import. Confirm login-session status without
   printing cookie material, MCP initialize/list tools, authentication rejection,
   OAuth browser flow, one read-only playlist operation, container restart and
   persistent session/records. User completes actual ChatGPT reconnect acceptance.
5. Free-only project: monthly paid budget $0, one project/three services, one
   Music volume, at most 1 vCPU/512 MB per service. Serverless and platform-selected
   region are accepted constraints. Verify cold starts, retries and state loss:
   QR attempts and OAuth authorization codes are process memory and may be lost.
   Do not add keepalive traffic to defeat sleeping; never upgrade the plan or
   attach payment details. Observe usage before enabling additional services.
6. Rollback keeps original source/backup/Zeabur unchanged. Stop target writes only
   after approval, restore a separate compatible database copy with matching image;
   reverting code does not undo database writes. Domain/client switch and source
   retirement require explicit approval. Never run both writers against one DB.
