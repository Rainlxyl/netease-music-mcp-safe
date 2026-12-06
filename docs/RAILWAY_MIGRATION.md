# Railway Music migration candidate

Draft preparation only: no cloud deployment, real restore or secret upload performed.
Runtime source baseline: `39c995e89498f3044fb964f89f275ecf6b46b0b7`.

## Build and start

Use this repository as the build root; Dockerfile copies exactly four runtime
modules, license, pinned candidate requirements and the entrypoint. Do not upload
any encrypted backup, `.env`, local session, screenshot or wrapper workspace.
Target CPython 3.13.18/Linux amd64. Base digest, wheel hashes, Linux installation
and dependency/security checks are pending; pins alone are not a verified build.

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

## Synthetic verification (pending an approved interpreter/dependency environment)

Set TEMP/TMP to a new task directory on D before running:
`python -B -m unittest discover -s tests -v`.
New `test_railway.py` uses only generated SQLite data and no providers/listeners;
it covers mount/port/write-mode refusal, schema guard, consistent copy and reopen.
Do not describe this as an actual container restart or restored real account.
Existing application tests mock provider responses; review network behavior before
running. Production calls are outside the synthetic phase.

## Real restore and rollback (separate approval)

1. Choose either accepted 2026-11-25 Music snapshot or a specifically approved
   newer consistent snapshot. Do not assume a later encryption date is newer data.
2. Privately unlock age locally; select only this database, retain authentication
   and member integrity checks in memory. Never upload the age passphrase/archive.
3. In a new recovery-only service, run an approved bounded receiver instead of the
   application. Transfer over verified authenticated Railway transport; SQLite
   input must pass full integrity/schema checks before publishing to the empty
   target. No application writes during import, no old WAL/SHM, no overwrites.
   Receiver implementation/transport tests are pending, not implied by this guide.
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
