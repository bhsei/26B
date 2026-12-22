# SAD backend update - W15

Date: 23 December 2026. Scope: backend, database, authentication and data lifecycle.
Source baseline: `a8d6cddbd7230776f6013f5029e614f7879fcb21` (main, 22 December).
This document also describes the accompanying W15 working-tree update. Those
changes are not claimed to be on GitHub until the team merges them and records
the resulting commit. This is an addendum, not an approved replacement SAD v1.1.

## Current structure

`create_app(settings, provider)` composes thin routers, services, SQLAlchemy
sessions and a `SentenceProvider`. Normal startup reads `AI_PROVIDER`: mock is
the default/off-switch; chain constructs the configured provider chain once.
The existing per-user session/CSRF dependencies protect generation, feedback and
reuse. The W15 update reuses the same dependency for `DELETE /api/history`.

The five tables are users, auth_sessions, generation_requests, suggestions and
feedback. `0002` adds account/session tables and nullable legacy ownership;
`0003` adds request `ai_model` and `prompt_version`. Readiness compares actual
Alembic heads to the shipped heads. The privacy/history update changed no schema.
The subsequent integrity update adds migration `0004_feedback_integrity` for
accepted SAD Finding 16, preserving all five tables and existing valid rows.
It is an accompanying update to branch baseline
`ede3fef81aa677b70bc30898f7453ba036332268`, pending merge and final CI.
Relations and foreign keys remain enforced; erasure uses an explicit transaction,
removing dependent rows and breaking only parent links in rows being erased.

## Status reconciliation with SAD v1.0

| Item | On the source baseline | Accompanying W15 update / remaining work |
| --- | --- | --- |
| Auth, D-06 | Accounts, sessions, CSRF, ownership and CLI are merged; not merely Branch | No auth-policy expansion or signup/recovery flow |
| INC-16 | Readiness follows migration heads, including 0003 | Retained and regression-tested |
| INC-17, INC-35 | Chain selection and provider/evaluation code are merged | Live acceptance and final AI quality gates still need evidence |
| INC-04 | Answering model and prompt version stored with 0003 | The prompt hash still covers only SYSTEM_PROMPT; INC-22 remains open |
| INC-03 | httpx was listed only among development requirements | The same tested httpx pin is now a runtime dependency because app startup imports the provider registry |
| INC-05 | Empty-result message is provider-neutral outside mock | Retained |
| INC-27 | Main CI passed on the source baseline | Recheck the final merged launch commit |
| INC-08 | Feedback retries/timeouts and their Node tests are merged | Actual browser/audio acceptance is separate evidence |
| INC-12 | ARASAAC replacement/source attribution merged in PR 7 | Does not establish every compliance requirement |
| INC-42 | Lexicon query can appear in the Uvicorn access log | Standard access records redact queries in this update; proxy/custom logs remain deployment work |
| INC-43, D-08 | No history erasure or retention mechanism | Owner-scoped erasure + explicit retention CLI implemented here; approved period, consent and backup/vendor policy remain open |
| SAD Finding 16 (Issue 5) | Input/service checks, but missing database integrity rules | Migration 0004 adds named CHECKs, unique suggestion slots and a same-request composite FK; table below separates DB and service rules |

Older Branch/Prototype labels in SAD v1.0 describe its dated baseline. They must
not be used as evidence of the current code or final requirement completion.

## Data integrity (Finding 16)

`suggestions.position` uses only 0, 1 or 2 and is unique within one request.
Together these rules limit a request to three stored suggestions. Feedback action
and action/selection pairing have named database checks. A composite foreign key
`feedback(suggestion_id, request_id)` references unique
`suggestions(id, request_id)`, preventing a selection from another request.
Existing friendly input/service validation and the atomic upsert remain in place.

The current integrity-rule table is in [DATABASE.md](../DATABASE.md#integrity-migration-0004).
It explicitly leaves sentence-length and user/chain checks in their existing
services; it does not claim that every domain rule is now a DB constraint.
The [migration procedure](../DATABASE_INTEGRITY.md) stops on invalid legacy data
and preserves correct rows during upgrade/downgrade. SQLite and live PostgreSQL
integrity tests are recorded in [VERIFICATION.md](../VERIFICATION.md).

## New API and lifecycle policy proposal

`DELETE /api/history` uses authentication and CSRF, accepts no owner selector,
and returns counts of erased requests/suggestions/feedback. It preserves accounts,
sessions and others' records. Retained references produce a safe 409; a storage
failure rolls back and produces the existing safe 503. No frontend deletion
control is delivered in this backend update.

`DATA_RETENTION_DAYS=0` disables operator retention. No background cleanup runs.
The proposed rule keeps an entire chain if any row is within the retention window.
`python -m app.manage_data prune` previews eligible counts; `--apply` is explicit
and should run with application writes stopped. Details and exclusions are in
[DATA_PRIVACY.md](../DATA_PRIVACY.md). These mechanisms do not alone satisfy
REQ-SEC-007: consent and a reviewed policy remain prerequisites for real-user trials.

## Verification and release evidence

See [VERIFICATION.md](../VERIFICATION.md) for the exact offline package checks.
New tests exercise owner isolation, login/CSRF, repeat-safe erasure, cross-owner
references, rollback, multi-batch/cyclic history, retention cutoffs and previews,
and a real local Uvicorn request with query redaction. No test calls a hosted AI.

Still separate: representative live-chain p95, AI gate-row review, real browser
speech, full PostgreSQL application acceptance, deployment/backup validation, full prompt fingerprinting and
the remaining SRS/SAD review findings. Team review must reconcile SRS timeout
wording with D-02 and refresh final requirement traceability.
