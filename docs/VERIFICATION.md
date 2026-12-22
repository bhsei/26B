# W15 backend privacy update - verification

Source baseline: `a8d6cddbd7230776f6013f5029e614f7879fcb21` (main, 22 December 2026).
Verification date: 23 December 2026. This record describes the accompanying
unmerged working-tree update, not a new successful GitHub CI run or release.

## Checks actually run

| Check | Result | Boundary |
| --- | --- | --- |
| `python -m ruff check .` | Passed | Python source/import checks |
| `python -m pytest -q` | 525 passed; 2 dependency deprecation warnings | Python 3.12; SQLite; offline/fake providers |
| Focused history/logging tests | 20 passed | Ownership, CSRF, rollback, FK references, cutoffs, preview/apply and log redaction |
| `node --test --test-timeout=10000 tests/frontend/*.test.cjs` | 36 passed | Existing simulated frontend tests; no new client code |
| `python -m alembic upgrade head` | Passed through 0003 | A new isolated SQLite verification DB |
| `python -m alembic check` | No new upgrade operations | Models agree with the migrated test schema |
| Runtime-only installation/import | Passed | Fresh environment with requirements.txt only; app and data CLI import without development packages |

The query-log test starts a real local Uvicorn server, sends a lexicon request
containing a synthetic private marker and verifies that the access record keeps
method/path/status but does not contain the query. No hosted model, real user
database or credential is used. Retention/erasure tests run only on temporary
fixtures, including injected storage failures to verify complete rollback.

The two warnings concern Starlette TestClient/httpx and an upstream telemetry
deprecation. They are not failing application assertions.

## Not established by these checks

- Real-model end-to-end p95, quota behaviour or the AI quality gates.
- Actual browser speech/audio, visual layout or assistive-device usability.
- A live PostgreSQL server, staging/production deployment, proxy logs or backups.
- A consent policy, an approved retention period or full REQ-SEC-007 compliance.
- External-provider erasure, physical media erasure or erasure of old log copies.

`DATA_RETENTION_DAYS` remains 0 by default; no cleanup runs automatically.
The retention CLI preview is read-only and `--apply` is required for erasure.
Test evidence does not authorise applying it to an existing personal database.

Before W16, record the final merged commit and CI result, the integrated cafe
acceptance scenario, the agreed real-chain timing protocol/results and updated
SRS/SAD traceability. The AI report still identifies unresolved gate failures.
