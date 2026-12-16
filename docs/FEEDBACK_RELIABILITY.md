# Browser request and feedback reliability

Prepared against main at 333e10c4aea1e8a6c0ddcc3b49671e7955671d50.

## Behaviour

- Confirmation starts browser speech synchronously. Saving acceptance runs separately.
- Speech messages and save messages have separate live regions outside the two tabs.
- Feedback PUTs have a 5-second attempt timeout, including authentication and body reading.
- There are at most three automatic attempts. Normal retry delays are 1 and 2 seconds.
- Network failures and HTTP 408, 429, 500, 502, 503 and 504 may be retried.
- HTTP 400, 401, 403, 404, 409 and 422 are not automatically retried.
- Retry-After is respected. A wait above 5 seconds stops automatic retry; manual retry
  remains available after the requested time.
- Failed selections are kept in memory per request. A successful different request
  cannot erase an earlier failure. Retry save retries the failed selections.
- A newer choice for one request cancels older browser work and future retries.
- Reject is saved successfully before a new generation is requested.
- Repeated clicks for an identical running save share that operation.
- Sign-in and session lookup have a 5-second timeout. Sign-in is never retried automatically.
- Ordinary API operations have a 25-second browser deadline and are not automatically retried.
- A timed-out generation unlocks the form. It does not silently request another generation.
- Only an actual 401 session lookup redirects to sign-in. A temporary lookup failure
  can recover on the next action.

The settings are in app/static/app.js and app/static/feedback.js. The sign-in timeout
is in app/static/login.js. These are browser deadlines, independent of provider limits.

## Boundaries

Browser abort does not prove that the server transaction or model work was cancelled.
An identical feedback PUT is retry-safe because the backend upserts by request ID.
The server still uses last-completed-write semantics for concurrent different decisions;
this change adds no server revision or cross-device ordering protocol.

Pending saves are memory-only and are lost on reload, navigation or sign-out. No
password, user text, photo or session credential is persisted in browser storage by
this change. Retry save does not speak the sentence again. The package does not
connect a model, consume an AI API quota, add database migrations, or implement an
offline outbox. Reuse and vocabulary reconciliation remain separate tasks.

## Automated checks

Use Node.js 24 (no npm packages are required):

    node --test --test-timeout=10000 tests/frontend/feedback.test.cjs

The tests use deterministic clocks, mocked responses and a small DOM stand-in. They
cover deadlines, retry exhaustion, permanent errors, Retry-After, stale callbacks,
multiple requests, CSRF, speech-before-save, Reject ordering, login recovery and logout.
They do not establish actual browser speech playback or the behaviour of a deployed proxy.
GitHub Actions installs Node.js 24 and runs these checks after the Python checks.

## Manual browser checks

1. Sign in, choose Water, generate and confirm. Speech starts immediately; save says Saved.
2. With the page open, use browser developer tools to block only feedback requests.
   Confirm again. Speech still starts. After bounded retries, a persistent unsaved
   notice and Retry save remain, even when speech ends or the context tab is opened.
3. Unblock feedback and click Retry save. The notice becomes Saved and speech is not repeated.
4. Block feedback and click Reject. No generation follows a failed rejection.
5. Test a stalled suggestion request and a stalled sign-in request. The controls
   become available again after their deadlines; neither request is automatically repeated.
6. Check a normal photo submission, Stop speaking, Back, symbol table and sign-out.
