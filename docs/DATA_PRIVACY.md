# Backend data lifecycle - W15 implementation proposal

This update implements the technical history controls of INC-43/D-08 and the
Uvicorn query-log fix of INC-42. It does not approve a retention policy or close
REQ-SEC-007 by itself. The consent interface, approved period, vendor allow-list,
backup rotation and operator responsibilities remain team decisions.

## Access logs

`create_app` installs `AccessLogPrivacyFilter` on `uvicorn.access`. Standard
Uvicorn HTTP records keep method, path, status and client address, but omit the
query and fragment. This includes `/api/lexicon?query=...` and other endpoints.
Unknown access-record formats are replaced with a generic message, rather than
printing an unreviewed string. Repeated app-factory calls do not add duplicate filters.

This is not a filter for every logging system. A reverse proxy, gateway, custom
structured handler or third-party logger can independently record URLs or bodies.
The deployment owner must apply equivalent rules there. Client addresses and
request paths are still operational metadata and need a log-retention decision.

## Erase one's own history

`DELETE /api/history` requires the existing session, allowed origin and
`X-CSRF-Token`. It selects the authenticated user's request IDs on the server;
there is no user-ID selector. Requests, suggestions and feedback are removed in
one transaction. On success it returns deletion counts; a repeat returns zeros.
Exact reuse no longer sees erased feedback or suggestions.

The account, active sessions, other owners' data and NULL-owner legacy records
are preserved. This is history erasure, not account erasure. No client page is
changed by this update. Do not promise that erasing history revokes an ongoing
model call: in-flight or later generations may create new records. Start a new
request instead of regenerating from an erased parent.

References from retained rows cause `409 HISTORY_DELETE_CONFLICT` without any
partial deletion. A concurrent FK conflict also rolls back. Operational database
failures use the existing `503 STORAGE_UNAVAILABLE` response. Neither includes
SQL, submitted text or foreign IDs. SQLite FK enforcement remains enabled.

## Accepted history also orders symbols

`POST /api/suggestions/symbols` uses the signed-in user's accepted requests for one
more purpose: to decide which symbols of a place are shown first. It counts the
symbols in those requests, photo requests included, each time the button is used,
and uses the stored date of each decision so that recent choices count more.
Nothing new is stored and no data is sent to a provider. Other owners' data and
NULL-owner legacy records are not read. Erasing history resets the order.

Consent for this use and the retention period are still open (D-08, REQ-SEC-007).

## The tutorial leaves one mark in the browser

`static/tutorial.js` stores `outliers.tutorial.<account id>` in the browser's
`localStorage`, so the tutorial opens by itself only once. It holds no email and no
input, and it is not sent to the server. Erasing history does not remove it;
clearing the browser's site data does.

## Retention is disabled until configured

`DATA_RETENTION_DAYS=0` is the default. The application installs no timer or
startup cleanup. A positive value must be chosen by the team under D-08; no
number in an example is an approved project policy.

The proposed unit is a complete regeneration chain. A component is eligible only
when **every request in that component is strictly older than the cutoff**.
Any recent child keeps its entire chain, including old ancestors. Therefore this
is an inactivity window for chains, not a hard maximum age for each individual
row. The team must approve that distinction or change the rule before enabling it.

The operator command covers all owners and unowned legacy rows. It scans only
request IDs, parent IDs and creation timestamps to form components; no intention,
photo or sentence is printed. The scan is intended for this small prototype,
not an unbounded production archive. SQL writes use bounded parameter batches.

After selecting the correct test/database environment and agreeing a positive
`DATA_RETENTION_DAYS`, use:

```bash
python -m app.manage_data prune
```

This is a read-only preview. `counts` are eligible rows, not completed erasures.
For maintenance on a populated database: stop application writes, take a protected
backup under the agreed backup policy, inspect the preview, then explicitly run:

```bash
python -m app.manage_data prune --apply
```

The apply operation is transactional. A reference or database failure rolls back
the operation. The JSON summary contains counts and the configured period only.
Backup retention must not defeat the user's deletion policy.

## Limits of deletion

This is logical deletion from live relational tables. It does not erase external
provider copies, old logs, backups or residual SQLite free pages/WAL storage.
Standalone AI prototype/evaluation files under `ai_data/` are not SQL history
and need their own artifact-retention rules.
Account deletion, consent records, secure media disposal and deployment-wide
scheduling are outside this update. Use synthetic data for the course demonstration
until the remaining REQ-SEC-007/D-08 decisions are implemented and reviewed.
