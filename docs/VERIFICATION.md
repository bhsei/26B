# W15 backend update - verification

Source baseline: `ede3fef81aa677b70bc30898f7453ba036332268` (refactor-backend,
privacy/history update). Main was `a8d6cddbd7230776f6013f5029e614f7879fcb21`
when this update was prepared. Verification date: 23 December 2026.
This record describes the accompanying unmerged 0004 update, not a successful
GitHub CI run or release of these new files.

## Checks actually run

| Check | Result | Boundary |
| --- | --- | --- |
| `python -m ruff check .` | Passed | Python source/import checks |
| `python -m pytest -q` | 549 passed; 2 dependency deprecation warnings | Python 3.12; SQLite; offline/fake providers; inherited host proxy variables unset for the test process |
| New integrity suite, default SQLite | 24 passed | Direct writes, preserved populated history, valid upserts, safe service errors, stopped invalid upgrades and DDL rollback |
| Integrity suite with TEST_POSTGRESQL_URL | 48 passed = 24 SQLite + 24 PostgreSQL | Dedicated local PostgreSQL 17.12; new disposable schema per PG case |
| `node --test --test-timeout=10000 tests/frontend/*.test.cjs` | 36 passed | Existing simulated frontend tests; no new client code |
| `python -m alembic upgrade head` / `current` | Passed; head 0004 | New isolated SQLite verification DB |
| `python -m alembic check` | No new upgrade operations | Also exercised on populated SQLite and PostgreSQL fixtures |

The host test environment injects a SOCKS proxy without its optional HTTPX
transport package. Three construction-only fake-provider tests initially failed
for that environmental reason; the complete run above passed with those proxy
variables removed from its process environment. No project/provider code was
changed to bypass the proxy, and no hosted model was called.

The existing query-log test starts a real local Uvicorn server, sends a lexicon
request with a synthetic private marker and verifies method/path/status remain
without the query. Existing retention/erasure tests use temporary fixtures,
including storage failures to verify complete rollback. The two dependency
warnings concern Starlette TestClient/httpx and upstream telemetry.

The prior privacy package passed 525 Python tests, 36 Node tests, and a fresh
runtime-only requirements installation/import. This incremental update adds
24 default SQLite cases and changes no dependencies. Reuse/history tests that
deliberately seed invalid old feedback now use a legacy 0003 fixture; no test
disables the current schema's integrity rules to force such records in.

## Scope of PostgreSQL evidence

The PostgreSQL run verifies 0001 -> 0004, preservation of all five populated
tables during 0003 -> 0004 -> 0003 -> 0004, model/schema agreement, rejection
of invalid direct writes, valid service upserts/errors and transaction rollback.
It is not the full application suite, load testing, deployment or backup recovery.
The new postgres-integrity CI job runs this subset against its own PG 17 service;
its actual GitHub result must be checked after push/PR.

## Not established by these checks

- Real-model end-to-end p95, quota behaviour or the AI quality gates.
- Actual browser speech/audio, visual layout or assistive-device usability.
- Full PostgreSQL application acceptance, staging/production deployment,
  reverse-proxy logs or deployment backup/recovery.
- A consent policy, an approved retention period or full REQ-SEC-007 compliance.
- External-provider erasure, physical media erasure or erasure of old log copies.

`DATA_RETENTION_DAYS` remains 0 by default; no cleanup runs automatically.
The retention CLI preview is read-only and `--apply` is required for erasure.
Tests do not authorise applying retention to an existing personal database.

Before W16, record the final merged commit and CI result, the integrated cafe
acceptance scenario, the agreed real-chain timing protocol/results and updated
SRS/SAD traceability. The AI report still identifies unresolved gate failures.
