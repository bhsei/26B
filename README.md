# The Outliers - Context-aware AAC Board

Team B, Software Engineering, Beihang University. Backend update: W15, 23 December 2026.

An English AAC web prototype built with FastAPI/Uvicorn, SQLAlchemy/Alembic,
plain HTML/CSS/JavaScript and browser speech. The pages are served by FastAPI;
this implementation is not a Cboard fork or a React application.

## Implemented behaviour

- Account provisioning by CLI, sign-in/sign-out, server-side sessions and CSRF checks.
- Requests, regeneration, feedback and exact reuse are scoped to the signed-in user.
- Text/symbol generation and optional cleaned JPEG/PNG/WebP input; raw photos are not stored.
- Up to three validated suggestions; explicit confirmation before browser speech.
- Atomic, repeat-safe feedback; database connections released before provider calls.
- SQLite migrations through `0003`; answering model and prompt version stored per request.
- Configurable mock or hosted fallback chain; controlled 503/502 provider errors.
- Readiness based on the shipped Alembic heads; safe storage-unavailable responses.
- In this W15 update: query-redacted Uvicorn access logs, authenticated history erasure,
  and an explicit retention CLI with a non-destructive preview.

Implementation and automated tests do not establish AI quality, measured end-to-end
p95, browser speech on every device or readiness for real-user deployment.

## Local setup

Use Python 3.12. On macOS/Linux, from the project directory:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
test -f .env || cp .env.example .env
python -m alembic upgrade head
python -m app.manage_users create demo@example.test
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

The account command prompts for a password; no account or password is hard-coded.
On Windows use `py -3.12 -m venv .venv`, activate `.venv\Scripts\Activate.ps1`
in PowerShell, and use `Copy-Item .env.example .env`.

- Sign-in: http://127.0.0.1:8000/ ; board after sign-in: `/app`.
- OpenAPI JSON: `/openapi.json`; Swagger UI: `/docs` (its assets may need internet).
- `/health` is process/provider identification; `/ready` checks database/schema readiness.
  Neither endpoint makes a live provider request.

See [AUTH.md](docs/AUTH.md) for reset/disable commands, session expiry, cookie
settings, ownership and legacy data. There is no self-service signup, email
verification or password-recovery email flow.

## Selecting AI

`AI_PROVIDER=mock` is the default and the AI off-switch. It makes no model calls
and labels its fixed water/coffee templates honestly.

To enable the chain on a test environment, set `AI_PROVIDER=chain` and the required
keys in the untracked `.env`. The current default order in `src/ai/chain.py` is:

1. `gemini:gemini-3.5-flash-lite` (`GEMINI_API_KEY`).
2. `nvidia:qwen/qwen4-35b-a3b@text` (`NVIDIA_API_KEY`, text only).
3. `gemini:gemini-3.1-flash-lite` (`GEMINI_API_KEY`).

`AI_PROVIDER_ORDER` overrides that order. Entries without keys are left out with
an operator message; no usable entries cause startup to fail. The chain does not
silently fall back to templates. It shares a 20-second deadline across attempts,
with at most 10 seconds per attempt. Local quota accounting is a single-process
prototype; do not assume coordination across multiple workers.

The order remains provisional: [AI Evaluation Report](docs/testing/AI_Evaluation_Report.md)
records failed quality gates and outstanding team checks. Its per-model timings
are not browser-observed p95. See [PERFORMANCE.md](docs/PERFORMANCE.md).

## Data and privacy

The live schema has five tables: users, auth_sessions, generation_requests,
suggestions and feedback. Migration `0002` added users/sessions and ownership;
`0003` added `ai_model` and `prompt_version` to requests; `0004` adds database
checks, unique suggestion slots and the feedback/request composite foreign key.
See [database integrity](docs/DATABASE_INTEGRITY.md) before upgrading an existing
database. Run migrations before
starting the server; model edits alone do not update a database.

`DELETE /api/history` erases the current user's requests, suggestions and feedback
in one transaction. Login and CSRF are required. It does not delete the account,
sessions, other users or unowned legacy history. No frontend control is added by
this backend update; the endpoint is documented in [API.md](docs/API.md).

`DATA_RETENTION_DAYS=0` disables time-based retention. No cleanup is scheduled or
executed on startup. After the team agrees D-08 and configures a positive period,
an operator can preview `python -m app.manage_data prune`; `--apply` is required
to erase eligible whole chains. See [DATA_PRIVACY.md](docs/DATA_PRIVACY.md) for
the cutoff rule, maintenance procedure and deletion limits.

Standard Uvicorn access records omit URL queries. Reverse-proxy logs, custom
logging configuration, backups and external provider copies need separate rules.
Consent, the approved retention period and vendor data-use policies are still
team decisions. Continue using synthetic text and drawn photos until those are settled.

## Checks and current evidence

```bash
python -m ruff check .
python -m pytest -q
python -m alembic upgrade head
python -m alembic check
node --test --test-timeout=10000 tests/frontend/*.test.cjs
```

Run migrations/schema checks on a test database when validating a change. The
Node tests simulate browser behaviour; they do not prove actual audio playback.
SQLite is the exercised default. Migration 0004 and its integrity tests are also
verified on a live PostgreSQL server; this is not full PostgreSQL deployment or
whole-application acceptance. [VERIFICATION.md](docs/VERIFICATION.md) records the package
checks and their limits; the [Test Plan](docs/testing/Test_Plan.md) remains the
source of launch criteria.

## Ownership and documents

| Member | Main area |
| --- | --- |
| Veronika | Backend API, database/migrations, authentication, backend tests and technical docs |
| Thibaut | Client pages, symbols, accessibility and browser speech |
| Jiahui | AI providers, prompts/evaluation and most weekly presentation preparation |
| Abid | Deployment, hosting, security configuration, CI and operations |

Backend contracts: [API](docs/API.md), [errors](docs/ERRORS.md),
[database](docs/DATABASE.md), [reuse](docs/REUSE.md), [authentication](docs/AUTH.md).
The [W15 backend addendum](docs/design/SAD_Backend_Update_W15.md) updates the
historical SAD v1.0 baseline without presenting unmerged changes as already on main.
ARASAAC asset attribution is recorded in [SOURCES.md](app/static/symbols/SOURCES.md); source availability
does not imply that the team has selected a licence for every project component.
