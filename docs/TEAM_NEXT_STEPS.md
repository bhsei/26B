# Final-week handoff - W15

Source baseline: a8d6cddbd7230776f6013f5029e614f7879fcb21, 22 December 2026.
The old starter handoff is superseded by this current task list.

| Area | Implemented on the source baseline | Final evidence / decisions still needed |
| --- | --- | --- |
| Backend | Routers/services, atomic feedback, scoped reuse, authentication, ownership, safe errors, migration-aware readiness | Accompanying 0004 integrity update needs final PR CI/merge and backed-up local migration; recorded integrated acceptance and final API/SAD traceability |
| AI | Chain factory/configuration, adapters, model/prompt DB metadata, evaluation report | Team review of failing gate rows, prompt fixes/fingerprint, final order and rerun |
| Performance | Browser timing tool and latency tests | Representative real-chain end-to-end run; agreed demo network/protocol and verdict/change request |
| Client | Speak-first/retry flow and Node tests; ARASAAC assets | Actual browser/audio/accessibility acceptance with the final code |
| Deployment | Runtime settings and health/readiness endpoints; 0004 integrity subset tested on live PostgreSQL | Abid: reproducible hosting, TLS/proxy/log rules, backups, coverage baseline and full PostgreSQL acceptance if claimed |
| Privacy | Synthetic-input restriction | This update adds query-redacted standard access logs, history deletion and explicit retention tooling; consent and the approved D-08 period remain open |

Do not treat mock timing, green offline tests, available provider code or an
operator tool as proof that all W16 exit criteria are satisfied. Record the
actual launch commit and measured results in the final test report.
