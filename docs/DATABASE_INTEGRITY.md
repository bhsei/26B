# Database integrity - SAD Finding 16

Date: 23 December 2026. Package baseline: `ede3fef81aa677b70bc30898f7453ba036332268`
on refactor-backend. This document describes the accompanying update, not an
already merged release. Migration 0003 remains unchanged; the new head is 0004.

## Resulting behaviour

`suggestions` has a named check on the three positions 0, 1, 2, unique
`(request_id, position)` and unique `(id, request_id)`. At most three suggestions
can therefore be stored for a request, including through direct SQL writes.
The IN check is intentional: a BETWEEN-only check would allow fractional
positions in SQLite's flexible type system.

`feedback` checks action (`accepted` / `rejected`) and its selection pairing.
Accepted feedback must select a suggestion; rejected feedback must have NULL.
Its composite foreign key `(suggestion_id, request_id)` references
`suggestions(id, request_id)`, so another request's suggestion cannot be accepted.
The existing request FK still validates rejected feedback when the selection is NULL.
One feedback row per request and repeat-safe atomic upserts remain unchanged.

No auth, provider, frontend or retention-policy contract is expanded here.
The [integrity table](DATABASE.md#integrity-migration-0004) identifies checks that
remain in Pydantic/services, including sentence validation and owner isolation.

## Upgrade an existing database

1. Stop Uvicorn and other application writers. Use the same environment and
   DATABASE_URL that the server uses.
2. Make a private, verified database backup. For SQLite use its backup API,
   rather than copying only the .db file while a WAL may exist. The delivered
   update folder includes `backup_sqlite.py` for ordinary local SQLite paths.
   It writes beside the installer, outside the repository. For PostgreSQL use
   the operator's pg_dump/restore procedure.
3. Apply the checked source update, then run `python -m alembic upgrade head`.
4. Run `python -m alembic current`, `python -m alembic check`, Ruff, pytest and
   the Node tests. Restart the server only after the migration succeeds.

The source installer never runs migrations or alters the database itself.
`/ready` returns MIGRATIONS_REQUIRED until the DB reaches the shipped head.

Before changing the schema, 0004 checks aggregate counts for invalid positions,
duplicate slots, invalid actions/selections and mismatched suggestion links.
SQLite also checks existing foreign-key violations. If a check fails, the
migration stops without choosing, deleting or changing user decisions. Do not
remove a database or disable checks to force it through; review the reported
categories locally using the backup and make an explicit data-correction decision.
Aggregate counts do not identify records, so diagnosis remains local to the operator.

## Migration safety and rollback

SQLite keeps foreign_keys ON. It creates replacement suggestions and feedback
tables together, copies rows, removes the old child before the old parent, then
renames the replacements and restores the lookup index. Explicit transaction
start compensates for Python's legacy SQLite DDL behaviour. A failure during
the swap rolls back copied data, DDL and the migration revision.

PostgreSQL locks the two affected tables and applies the named constraints in
one transaction. On either backend, correct IDs, timestamps, text, model/prompt
metadata, owners, parent links, accounts and sessions remain unchanged.

`python -m alembic downgrade 0003` removes these added restrictions without
deleting valid data. This relaxes data protection; use it only as a deliberate
rollback with writers stopped. No columns from 0003 are removed by this downgrade.

This procedure assumes the repository-managed schema, without externally added
tables/triggers depending on suggestions or feedback. Assess custom schema
extensions separately before rebuilding SQLite tables.

## Verification

`tests/test_db_integrity.py` exercises direct writes that bypass HTTP validation,
valid feedback updates/upserts, friendly service errors, populated upgrade and
downgrade, model/schema agreement, rejection of invalid legacy data and failure
after DDL writes with complete rollback. It uses synthetic data only.

SQLite runs by default. To add the PostgreSQL cases, set TEST_POSTGRESQL_URL to a
dedicated test database with CREATE SCHEMA permission, then run:

```bash
python -m pytest -q tests/test_db_integrity.py
```

Each PostgreSQL case creates its own `integrity_test_<uuid>` schema and removes
only that schema afterwards. Never point tests at a personal/production database.
The postgres-integrity CI job provides an isolated PostgreSQL 17 service for this
subset. This does not claim full PostgreSQL deployment or all application tests.
The existing main CI job continues SQLite, Ruff, Alembic and the Node tests.

The reuse and history defensive tests that deliberately seed cross-request
feedback now use an explicitly downgraded legacy 0003 fixture. They continue to
exercise old-data handling without disabling foreign keys on the current schema.
