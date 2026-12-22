# Latency measurement and REQ-PERF-001

## Scope and current status

W15 clarification: the real chain is now selectable by AI_PROVIDER=chain and
0003 stores answering-model/prompt metadata. The default isolated runner still
injects mock, so its successful run is not real-AI p95 evidence. The 88-call
procedure in the Test Plan and the reduced essential AI Evaluation Plan need
an agreed final performance protocol; neither is silently replaced by this tool.


The 10-second p95 target remains unchanged. This package adds a browser-based
measurement tool and T-03 regression tests. It does not connect an AI model,
change the provider deadline, change the database schema or claim that the
performance requirement is satisfied.

Two distinct measurements must not be confused:

| Measurement | Boundary | What it establishes |
| --- | --- | --- |
| `generation_requests.latency_ms` | Provider call and output processing, before the request/suggestions write | Stored service timing, tested by T-03; not end-to-end latency |
| Browser `elapsed_ms` | Generate click until results are visible in the suggestions tab and the next rendering opportunity | Browser-observed generation latency, including auth wait, network, server work, storage, parsing and DOM update |

The browser clock uses `performance.now()`. The endpoint of the measurement is a
`requestAnimationFrame` followed by a task; this is a rendering opportunity, not
an exact physical-display or photon measurement. No speech or feedback request
is sent by the tool. Setup, sign-in and typing are outside the timed interval.

## Install once

From the project directory, with its Python 3.12 virtual environment:

```bash
python -m pip install -r requirements-performance.txt
python -m playwright install chromium
```

If Chromium cannot be downloaded and Google Chrome is installed on macOS, pass
`--browser-executable '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'`.
Browser binaries are local development tools; no application dependency or CI
workflow is changed.

## Safe run now: no AI calls or existing database changes

```bash
python -m scripts.measure_latency --requests 30
```

The command starts Uvicorn on an available loopback port with a temporary SQLite
file, applies existing migrations only to that file and creates a temporary
account with a random password. It explicitly injects `MockProvider`, regardless
of the application's dotenv values. It opens Chromium, signs in through the
actual page and runs 30 sequential generation clicks, alternating synthetic
water and coffee intentions. It closes the server and deletes that temporary
database afterwards. Existing accounts, requests and `.env` are left untouched.

Default report directory: `~/Downloads/26B-latency/<UTC timestamp>/`.
`--output /path/to/a/new-directory` selects another directory; it is never
overwritten. The command performs no Git operations or model calls in this mode.

Results are JSON (metadata and raw samples), CSV (one row per attempt), and a
short Markdown report. No password, cookie, CSRF token, intention text, sentence,
photo, screenshot or browser trace is saved. The temporary request IDs and
provider names are recorded. DB timings are joined only for the isolated run;
external runs do not read a server database.

## Interpretation

- The first generation of the new browser session is recorded separately as
  cold. It is not necessarily a cold application process or a cold vendor.
- The remaining 29 requests form the warm sample for the default run. No extra
  warm-up calls are hidden from the total request count.
- Percentiles use nearest rank: sort all successful warm durations and select
  element `ceil(n * p / 100)` (one-based). No slow successful response is removed.
- A timeout is a censored wait: its true completion is unknown. Its observed wait
  lower bound is recorded, never a made-up successful response time.
- HTTP errors, 503s, timeouts, empty responses, early stops and sample sizes are
  reported separately. A low successful-response p95 does not cancel failures.
- Runs stop at the first failure, duplicate request or provider mismatch, and
  never automatically repeat a generation. Closing the browser does not prove
  that an external server's pending work has been cancelled.
- An empty list returned with 201 is a successful protocol response, not evidence
  that the AI quality criteria passed.
- All reports say `srs_verdict: NOT_ASSESSED`. This synthetic cafe smoke run,
  especially with mock, cannot establish real-model p95 or the final SRS verdict.
- Per-model fallback counts and model/prompt versions remain unavailable in the
  current API; they are `null` rather than invented in the report.

Do not infer production p95 from test duration, the mean, the maximum, a single
26-second response, or the database's `latency_ms` alone. Increasing a client or
server timeout does not make responses faster and does not change the p95 target.

## Existing test server and future model integration

To measure the current mock deployment over its real HTTP connection:

```bash
python -m scripts.measure_latency --base-url http://127.0.0.1:8000 \
  --email latency-test@example.test --requests 30 \
  --network 'local HTTP over loopback' --location 'Beijing' --proxy 'none'
```

Use a dedicated account created with the existing user-management tool. The
password is prompted and not saved. This mode creates generation rows in the
chosen server database; use a test database/account. It does not read or change
that server's dotenv file, configuration or provider selection.

Before any generation, the runner checks `/health` and `/ready`. If health names
a non-mock provider, it refuses to generate unless the operator explicitly adds
`--allow-model-calls --max-model-requests N`, where N covers the requested total,
including the cold call. This is a cap on generation HTTP requests, not a cap on
vendor attempts: one request may spend several provider calls on fallback.
Never add those flags just to run the current offline/mock checks.

With the adapter integrated, T-10 still needs:

1. A fixed tested commit and an agreed demo network, device and browser.
2. The representative evaluation protocol (including photos and regeneration),
   rather than this tool's two text-only cafe intentions.
3. Enough quota days, separate cold/warm results, failures, actual answering
   models and fallback attempts. The planned 88-call set remains indicative.
4. A reviewed result against REQ-PERF-001. If the agreed target cannot be met,
   record the failed result and an approved change request; do not silently
   replace 10 seconds with the 20-second provider budget.

## Verification

```bash
python -m ruff check .
python -m pytest -q tests/test_generation_latency.py tests/test_latency_metrics.py
python -m pytest -q
node --test --test-timeout=10000 tests/frontend/latency_probe.test.cjs
python -m scripts.measure_latency --requests 30
```

The automated Python tests use mock providers and deterministic clocks, not
sleep-based speed assertions or real AI. Normal CI does not install a browser or
run a timing benchmark; machine-dependent speed is not an ordinary CI pass gate.
The five Node tests exercise the measurement probe with a deterministic DOM
stand-in, including a stalled body, hidden errors and stale callbacks. They do
not replace an actual browser run. Run them explicitly; the existing CI workflow
is not changed to add this new file.

## Updates to the Test Plan and slides

T-03 can be marked implemented once the two generation-timing regression tests
are committed and passing. T-10 remains partially prepared, with the real-chain
measurement and representative dataset run pending. Do not mark the performance
requirement Passed based on a mock smoke report.

Suggested wording: "Stored latency is now tested, and a browser measurement tool
records p50, p95, maximum and failures. The mock run validates the tool. Real AI
p95 remains unmeasured until provider integration and the agreed evaluation run."

The current Test Plan's old backend/CI/authentication baseline also needs a
separate refresh; this package deliberately adds a performance note without
overwriting teammates' Test Plan or SAD edits.
