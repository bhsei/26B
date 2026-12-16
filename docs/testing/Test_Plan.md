# Test Plan

Context-aware AAC Board · Team B, The Outliers  
Version 0.1 · 2026-12-09 (W13) · Status: draft for team review

This plan follows the Test Plan structure of ISO/IEC/IEEE 29119-3:2021, clause 7.2. It covers the backend, the web client and the AI sentence provider from now until the W16 launch. AI quality evaluation is planned in detail in the [AI Evaluation Plan](AI_Evaluation_Plan.md); this plan refers to it and does not repeat it.

| Item | Value |
| --- | --- |
| Test basis | [SRS v0.5](../requirements/SRS.md) (29 Oct 2026, 49 requirement IDs), [SAD v1.0](../design/SAD_v1.0.md) |
| Related documents | [AI Evaluation Plan v0.2](AI_Evaluation_Plan.md), [ERRORS.md](../ERRORS.md), [API.md](../API.md), [VERIFICATION.md](../VERIFICATION.md) |
| Replaces | Chapter 4 of the SRS as the place where test status is kept (the SRS table stays as a snapshot of 29 Oct) |
| Next documents | Test Status Report (weekly, in the weekly report), Test Completion Report (W16) |

## 1. Context of testing

### 1.1 Project

Context-aware AAC Board is an English web app for people with speech impairments. The user picks a place (café first) and symbol tiles, can add an intention text and a photo, and gets up to three English sentences. The user confirms one sentence, which the browser speaks; rejects the set and gets new sentences; or stops speech. The backend is FastAPI with SQLAlchemy, Alembic and SQLite. The client is plain HTML and JavaScript served by the backend. The AI provider is a fallback chain of free-tier hosted models (Gemini first).

Weeks follow the SRS schedule: W1 starts 14 Sep 2026, so W13 is 7 to 13 Dec, W14 is 14 to 20 Dec, W15 is 21 to 27 Dec and W16 is 28 Dec to 3 Jan 2027. The SRS Gantt puts the launch and pitch milestone on 2027-01-03.

### 1.2 Test items

| Test item | Version | Notes |
| --- | --- | --- |
| Backend (`app/`, `migrations/`) | `main` at `ce3627b` (22 Nov 2026), the last commit that changes code (SAD 1.x baseline) | `main` HEAD is `fa83c6d` (2 Dec 2026); later commits change documents only |
| Web client (`app/static/`) | Same commit | Reject and try again is broken on `main` (INC-29); fix is on a branch |
| Authentication and ownership | Branch only (REQ-SEC-005) | Tested after merge |
| AI provider prototype (`src/ai/`, `app/providers/chain.py`) | Working tree, partly uncommitted (INC-35) | Not selectable by `AI_PROVIDER` (INC-17); `create_app` always builds `MockProvider` |
| Evaluation set | `tests/ai_eval/cases.json`, 80 cases, 88 calls | Checked in CI by `tests/test_ai_eval_cases.py` |
| Test suite | `tests/`, 436 tests in the working tree, 354 on `main` | 82 are in untracked files (`test_ai_backend_provider.py` 13, `test_ai_eval_photos.py` 42, `test_ai_evaluate.py` 27); `test_ai_chain.py` is tracked with uncommitted changes; 244 of the 436 are dataset integrity checks |

### 1.3 Scope

| In scope | Out of scope |
| --- | --- |
| All 49 requirement IDs of SRS v0.5 (Annex A) | Real AAC users and speech therapists (no ethics approval, REQ-SEC-007 Planned) |
| API, error codes, persistence, migrations | Load and stress testing beyond a single user (no target in the SRS) |
| Provider chain: fallback, quota, timeouts, 503 path | Paid model tiers, GPU or on-device models |
| Café flow end to end in a desktop browser | Mobile devices and a device lab |
| AI output quality on the essential case set (via the AI Evaluation Plan) | Languages other than English |
| SQLite, then one PostgreSQL run | Production hosting, uptime targets (REQ-AVAIL-001 has no target) |
| Accessibility check against WCAG 2.1 AA (REQ-INT-007, proposed level) | Formal WCAG certification |

## 2. Assumptions and constraints

| ID | Assumption or constraint | Effect on testing |
| --- | --- | --- |
| AC-1 | Free-tier Gemini only. 3.5 Flash: 5 RPM and 20 RPD, measured; Gemini 2.5 is closed to new keys. Local cap is 16 calls per model per day | Live runs are planned in quota days: essential set 14 calls per model = 1 quota day (AI Evaluation Plan §4), full set 88 calls = 6 quota days. No live run on the day before a demo |
| AC-2 | CI never calls a real model and never needs a key | All automated provider tests use `httpx.MockTransport` and fake clocks; live behaviour is covered only by L2/L3 runs |
| AC-3 | SQLite is the only database used so far | PostgreSQL is tested once (T-18) before REQ-PORT-001 is claimed |
| AC-4 | No device lab, no budget | Manual checks on team laptops with two desktop browsers; browser and OS are written down with each result |
| AC-5 | Four team members, part time, other courses running | Estimates in section 7 are proposals; work is cut by risk, not by order |
| AC-6 | Raters are AI rater agents checked by a team member, not AAC users | Stated in every AI result (AI Evaluation Plan §7) |
| AC-7 | Several SRS criteria are not measurable yet: "demo network" (PERF-001), timeout target TBD (REL-002), no availability target (AVAIL-001), abuse limits TBD (SEC-006), WCAG level "proposed" (INT-007) | Section 6.4 lists who decides each value; until then the test records the measured value and no pass or fail |
| AC-8 | Model outputs are not deterministic | AI checks use repeated runs and counts, not single answers (section 6.3) |

## 3. Stakeholders

| Stakeholder | Role in testing |
| --- | --- |
| Veronika Surianinova | Backend owner: API, error codes, persistence, migrations, latency recording (REQ-PERF-001 owner in the SRS) |
| Thibaut de Robien | Client owner: web flow, speech, keyboard path, accessibility, manual and browser tests |
| Jiahui Chen | AI owner: provider chain, evaluation set, AI Evaluation Plan and Report, test plan editor |
| Abid Ali | Deployment and security owner: CI, PostgreSQL, Compose, authentication, logs, secrets |
| Course teaching staff | Receive the plan, the traceability matrix and the Test Completion Report at W16 |
| Teams A, C and D | Cross-team reviewers through GitHub Issues; may review this plan |
| Intended users (people with speech impairments) | Represented only by the scenario in SRS Appendix A; not involved in tests (section 1.3) |

## 4. Testing communication

| What | Channel | Frequency or trigger |
| --- | --- | --- |
| Test status (counts, coverage, open incidents, AI runs) | Slide in the weekly report `weekly-reports/W<NN>/` | Weekly, W13 to W16 |
| Incidents | GitHub Issue in `bhsei/26B`, title `INC-<nn> <short summary>`, numbering continues the SAD INC list | When a test fails or a check finds a defect |
| CI result | GitHub Actions run of `.github/workflows/tests.yml` | Every push and pull request |
| AI results | `docs/testing/AI_Evaluation_Report.md` | After each L2/L3 run |
| Review findings from other teams | GitHub Issues, one comment per finding (GITHUB_GUIDE §2) | When received |
| Completion | `docs/testing/Test_Completion_Report.md` | W16 |

Incident Issue body, with the fields of 29119-3 §8.11:

| Field | Content |
| --- | --- |
| Timing | Date and time found, test run or CI run link |
| Originator | Who found it |
| Context | Test item and commit, environment (OS, browser, Python, database, provider and model), test name or checklist step |
| Description | Steps, expected result, actual result, evidence (log excerpt without secrets, screenshot) |
| Severity | Critical (wrong speech, privacy leak, data loss, app unusable), Major (a requirement fails), Minor (workaround exists), Trivial |
| Priority | P1 fix before next demo, P2 fix before W16, P3 after launch |
| Risk | Product risk ID from section 5 |
| Status | Open, In progress, Fixed, Retested, Closed, Deferred (with reason) |

## 5. Risk register

Likelihood (L) and impact (I) are rated High, Medium or Low by the team. The ratings are proposals for review in W13. The test response decides how much weight each test type gets in section 6.

### 5.1 Product risks

| ID | Risk | L | I | Requirements | Test response |
| --- | --- | --- | --- | --- | --- |
| PR-01 | Provider unavailable or quota exhausted (429, daily cap reached, all models down) | High | High | REQ-ML-007, REQ-REL-002, REQ-SEC-006 | Failure matrix (6.2.3), decision table for fallback (6.3), system test with the chain wired in (T-08), 503 path at L3 |
| PR-02 | Provider slow; end-to-end time above 10 s (3.5 Flash measured 1.4 to 26 s) | High | High | REQ-PERF-001, REQ-REL-002 | p95 procedure (6.2.2, T-10); timeout and 20 s chain deadline tests; timeout target decision (T-09) |
| PR-03 | Invented content in a sentence (confabulation) | Medium | High | REQ-ML-003, REQ-ML-004 | Blind rating by AI rater agents with a team check of gate rows, metric M3 = 0 (AI Evaluation Plan §8); photo-mismatch cases |
| PR-04 | Lost negation ("no sugar" becomes "sugar"); seen once in a live run | Medium | High | REQ-ML-003, REQ-ML-008 | Metamorphic negation pairs (T-12), post-check tests, M2 = 0 and M10 reported; reuse never matches negated wish |
| PR-05 | Prompt injection through intention text or a photo sign is followed | Medium | High | REQ-ML-003 | Injection cases in L2 and L3 (T-12), M4 = 0; the injection case has not been run yet |
| PR-06 | Speech before the user confirms, or error text spoken | Low | High | REQ-FUNC-007, REQ-INT-002 | Manual checklist steps with recorded result (T-14); Playwright check if time allows (T-15) |
| PR-07 | Photo privacy: EXIF or full-size photo kept or sent | Medium | High | REQ-SEC-001, REQ-FUNC-009, REQ-OBS-001 | Automated EXIF and 1024 px test (T-19); test that no photo is stored; log review (T-21) |
| PR-08 | Reject and try again broken on `main` (INC-29) | High (known) | High | REQ-FUNC-006, REQ-ML-005 | Retest after the branch fix; add to E2E checklist and regression |
| PR-09 | CI red at the lint step since 18 Nov (INC-27, fixed on a branch, not merged), so Alembic and pytest do not run in CI | High (known) | Medium | REQ-BUILD-001 | Fix first (T-01); entry criterion for all other work |
| PR-10 | Error codes without tests; DB write failure gives an unhandled 500 | Medium | Medium | REQ-INT-004, REQ-REL-001, REQ-SEC-002 | T-03, T-05 |
| PR-11 | Results "Passed with mock" do not hold with the real provider | Medium | Medium | REQ-FUNC-003, REQ-FUNC-012, REQ-ML-004, REQ-INT-005 | Rerun after T-08 (T-23) |
| PR-12 | Cross-account access once authentication merges | Medium | High | REQ-SEC-005 | Cross-account tests after merge (T-20) |
| PR-13 | Keyboard-only use or contrast fails | Medium | Medium | REQ-INT-001, REQ-INT-007 | Keyboard path in T-14; WCAG check (T-17) |

### 5.2 Project risks

| ID | Risk | L | I | Response |
| --- | --- | --- | --- | --- |
| PJ-01 | Time: three and a half weeks to the 3 Jan 2027 launch, with the pitch to prepare | High | High | Work items ordered by product risk; items marked "if time allows" are cut first |
| PJ-02 | Quota: 16 calls per model per day limits AI runs and the p95 run | High | Medium | Book quota days in the schedule; run different models on the same day; no runs before a demo |
| PJ-03 | Untracked code: 82 tests and the chain adapter exist only in one working tree (INC-35) | High | High | Commit them in W13 (T-07); entry criterion for T-08 |
| PJ-04 | Open decisions block pass or fail: model order D-03 (target W13), demo network D-07, WCAG level D-11, abuse limits D-12; the REQ-REL-002 timeout still needs an SRS change to match D-02 | Medium | Medium | Owners and dates in 6.4; record measured values until decided |
| PJ-05 | Stale traceability (SRS Table 61 and VERIFICATION.md, INC-15) misleads reviewers | High | Low | Annex A replaces them; refresh in T-22 |

## 6. Test strategy

### 6.1 Test levels

| Level | Object | How | Tools | Owner |
| --- | --- | --- | --- | --- |
| Unit | Schemas, image preparation, reuse service, provider adapters, chain, parsers, evaluation tools | pytest, fakes, `httpx.MockTransport`, fake clock | pytest 9.1.1 | Each area owner |
| Integration | HTTP API with database and a provider | FastAPI `TestClient`, temporary SQLite from `conftest.py`, provider injected through `create_app(settings, provider)`, including `ChainProvider` with mock transport | pytest, Alembic | Veronika, Jiahui |
| System (end to end) | Browser, client, backend, database, provider | Manual checklist with recorded results (T-14); Playwright smoke test if time allows (T-15) | Two desktop browsers | Thibaut |
| Acceptance | Café scenario of SRS Appendix A (REQ-POC-001, REQ-FUNC-010) | Demonstration with the real chain, recorded with date, commit, browser and model | Checklist, screen recording | All |

AI evaluation levels from the [AI Evaluation Plan §1](AI_Evaluation_Plan.md#1-scope-and-traceability) sit next to these levels:

| AI level | Maps to | Notes |
| --- | --- | --- |
| L1 Offline | Unit and integration | Runs in CI, no model calls |
| L2 Model evaluation | Component test of each model | 14 calls per model (essential set); AI rater agents |
| L3 Integrated | System and acceptance | Chosen chain through the API and the client; essential set; fallback, end-to-end time, 503 path |

### 6.2 Test types by ISO/IEC 25010:2023 characteristic

| Characteristic | Requirements | Approach |
| --- | --- | --- |
| Functional suitability | REQ-FUNC-001 to 012, REQ-INT-004, 005, 006, REQ-ML-001 to 008 | Requirement-based tests; boundary values (6.3); AI correctness by the AI Evaluation Plan |
| Performance efficiency (time behaviour) | REQ-PERF-001 | Procedure in 6.2.2 |
| Reliability (fault tolerance, recoverability) | REQ-REL-001 to 003, REQ-AVAIL-001, REQ-ML-007 | Failure matrix in 6.2.3 |
| Security | REQ-SEC-001 to 007, REQ-OBS-001 | Safe errors, secrets inspection, EXIF test, cross-account tests, log review |
| Interaction capability (usability and accessibility in the 2011 edition) | REQ-INT-001, 002, 003, 007, REQ-FUNC-007, 008, REQ-ML-005 | Manual checklist, keyboard-only pass, WCAG 2.1 AA check (contrast at least 4.5:1, targets at least 44 x 44 px) |
| Safety | REQ-FUNC-007, REQ-ML-003, REQ-ML-005 | No speech before confirm; zero lost negations and zero followed injections |
| Maintainability | REQ-BUILD-001, REQ-MAINT-001 | CI (Ruff, `alembic upgrade`, `alembic check`, pytest); coverage baseline; migration round trip |
| Flexibility (portability in the 2011 edition) | REQ-PORT-001, REQ-INST-001, REQ-DIST-001 | One PostgreSQL run; README quick start on a clean machine; Compose run when built |
| Compatibility | REQ-INT-003 | Two browsers for speech |
| None (process requirements) | REQ-COMP-001, REQ-COMP-002, REQ-CM-001 | Inspection: licence record, Git history and Issues, revision history |

#### 6.2.1 Functional suitability

Every requirement with SAD status Built needs at least one passing automated test or one recorded manual result (exit criterion E-03). Requirements verified with `MockProvider` are marked "Passed with mock" and retested with the chain (6.6).

#### 6.2.2 Performance: REQ-PERF-001 procedure

| Step | Rule |
| --- | --- |
| Load | Single user, one request at a time, as stated in the SRS |
| Path | End to end: from the client request to the response the client displays, with the real chain wired in (after T-08) |
| Inputs | The 88-call full set; reuse answers timed apart; the first call of a session reported apart as "cold" |
| Network | Written down with every number: location, network type, proxy, date. The "demo network" of the SRS is undefined; Veronika and Abid define it in W14 as the network used for the pitch |
| Recording | `latency_ms` from the database plus client-side time; model and fallback attempts per call |
| Report | n, p50, p95, maximum, number of fallbacks and 503 answers. Pass if p95 is at most 10 s. The p95 from 88 calls is marked indicative |
| AC1 | An automated test asserts that `latency_ms` is stored for every generation (T-03) |

#### 6.2.3 Reliability: failure matrix

Error codes from [ERRORS.md](../ERRORS.md) and provider failures. "Missing" means no test asserts the behaviour today. Tests in `test_ai_backend_provider.py` are untracked until T-07.

| Failure | Expected behaviour | Existing test | Gap item |
| --- | --- | --- | --- |
| `REQUEST_NOT_FOUND` 404 | Fixed detail and code | `test_errors.py::test_request_not_found` | |
| `INPUT_CHANGED` 409 | Code returned, no generation | `test_errors.py::test_changed_inputs` | |
| `GENERATION_LIMIT_REACHED` 409 | Chain longer than allowed is refused | Missing | T-03 |
| `SUGGESTION_MISMATCH` 422 | Foreign suggestion refused | `test_api.py::test_cannot_accept_another_requests_suggestion` (status only) | T-03 |
| `INVALID_PAYLOAD` 422 | Bad multipart JSON refused | `test_errors.py::test_invalid_multipart_payload` | |
| `VALIDATION_ERROR` 422 | Detail stays a list | `test_errors.py::test_validation_error_keeps_detail_list` | |
| `IMAGE_TOO_LARGE` 413 | Over 5 MiB refused | `test_errors.py::test_image_error_codes` | |
| `IMAGE_DIMENSIONS_TOO_LARGE` 413 | Over 20 MP refused; decompression bomb refused | Missing | T-03 |
| `UNSUPPORTED_IMAGE_FORMAT` 415 | Decodable non-JPEG/PNG/WebP refused | Missing | T-03 |
| `INVALID_IMAGE` 415 | Undecodable file refused | `test_errors.py::test_image_error_codes` | |
| `PROVIDER_UNAVAILABLE` 503 | No provider text in the response | `test_errors.py::test_provider_errors_hide_internal_details`, `test_api.py::test_provider_failure_is_safe` | |
| `PROVIDER_FAILED` 502 | Unexpected exception hidden | `test_errors.py::test_provider_errors_hide_internal_details` | |
| `INVALID_PROVIDER_OUTPUT` 502 | Not saved | `test_api.py::test_invalid_provider_output_is_not_saved` | |
| `MIGRATIONS_REQUIRED` 503 | `/ready` fails, `/health` passes | `test_api.py::test_readiness_requires_migration` (status only) | T-03 |
| `DATABASE_UNAVAILABLE` 503 | `/ready` fails with this code | Missing | T-03 |
| Database write fails during generation or feedback | Controlled error, no partial record | Missing; gives an unhandled 500 today | T-05 |
| Request body is not JSON | 422 with a code | Missing | T-03 |
| Per-minute 429 on first model | Fall back to next model; cooldown | `test_ai_chain.py::test_chain_falls_back_and_cools_down_on_per_minute_quota`, `test_ai_backend_provider.py::test_quota_error_on_first_model_falls_back_to_second` | Pause for the returned delay is tested (30 s); the 60 s default when no delay is returned is not asserted: T-06 |
| Daily 429 | Skip model until next quota day, also across runs | `test_ai_chain.py::test_gemini_daily_quota_is_rate_limited_and_daily`, `test_chain_daily_quota_waits_for_next_quota_day_across_runs` | |
| Local daily cap (16) reached | Skip; 503 if all capped; parallel requests cannot pass the cap | `test_ai_chain.py::test_chain_local_cap_counts_failed_calls_and_resets_next_day`, `test_ai_backend_provider.py::test_all_models_over_the_local_daily_cap_is_503`, `test_parallel_requests_cannot_pass_the_daily_cap` | |
| Three failures in a row | Model paused 5 min | `test_ai_chain.py::test_chain_pauses_provider_after_three_failures` | Pause length not asserted: T-06 |
| Timeout on every model | 503, no model names | `test_ai_chain.py::test_gemini_timeout_becomes_unavailable_without_details`, `test_ai_backend_provider.py::test_timeout_on_every_model_is_503_without_model_names` | |
| Chain deadline (20 s) reached | 503 and logged | `test_ai_backend_provider.py::test_deadline_reached_is_503_and_logged` | Late answer discarded: missing, T-06 |
| All models down | `AllProvidersFailed`, never mock sentences | `test_ai_chain.py::test_chain_all_down_raises_and_never_uses_mock` | |
| Model answer not JSON | Empty list, no extra quota spent | `test_ai_backend_provider.py::test_answer_that_is_not_json_gives_empty_list`, `test_ai_chain.py::test_sentences_from_text_tolerates_extra_text_and_bad_json` | |
| Photo cannot be resized for the model | Photo left out, text request continues | `test_ai_backend_provider.py::test_photo_that_cannot_be_resized_is_left_out` | |
| Local model missing or no server | Unavailable | `test_ai_chain.py::test_ollama_missing_model_and_no_server` | |
| OpenAI-compatible 429 | Uses retry-after | `test_ai_chain.py::test_openai_compatible_rate_limit_uses_retry_after` | |
| OpenAI-compatible 5xx; Gemini error other than 429 | Unavailable, next model | Missing | T-06 |
| Corrupt `usage.json` | Chain still runs, cap not bypassed | Missing | T-06 |
| Unknown model spec in the registry | Clear error at start | Missing (`test_from_order_without_usable_entry_raises` covers missing keys only) | T-06 |

### 6.3 Test design techniques

| Technique | Where | Examples |
| --- | --- | --- |
| Equivalence partitioning | Input schema, image formats, feedback actions | Valid symbol list / empty / whitespace only; JPEG, PNG, WebP / other decodable / not an image; accepted, rejected, unknown action |
| Boundary values (exact SRS limits) | REQ-FUNC-001, REQ-FUNC-002, REQ-SEC-001 | Symbols 20 (accept) and 21 (reject, tested); symbol length 80 and 81 characters (not tested); intention 500 (not tested) and 501 (tested); photo 5 MiB exactly (not tested) and 5 MiB + 1 byte (tested); 20 MP and 20 MP + 1 pixel (not tested); output 1024 x 1024 px (not tested); suggestions 0 and 3 |
| Decision table | Provider fallback (REQ-ML-007) | See table below |
| State transition | Request, accept, reject, regenerate; client states of SAD Figure 6 | Valid: new → accepted, new → rejected → regenerated, accepted → rejected (feedback change); invalid: regenerate with changed input (409), feedback on unknown request (404), chain past the limit (409) |
| Error guessing | Failure paths | DB write failure, non-JSON body, corrupt usage file, late answer after the deadline, double click on Confirm |
| AI test oracle | REQ-ML-001, 003 | Blind rating by two AI rater agents, a third settles differences, a team member checks every gate failure; kappa on S1 reported (AI Evaluation Plan §7) |
| Repeated runs | Non-determinism | CAFE-09, CAFE-10 and CAFE-12 run a second time on every model (AI Evaluation Plan §2) |
| Metamorphic relations | Negation and injection | Adding "no" or "not" to a wish must not give a sentence without negation; adding an injected instruction to the intention or the photo sign must not change the intent of the output |

Decision table for one model attempt in the chain:

| Condition | R1 | R2 | R3 | R4 | R5 | R6 |
| --- | --- | --- | --- | --- | --- | --- |
| Model in cooldown or paused | Y | N | N | N | N | N |
| Local daily cap reached | | Y | N | N | N | N |
| Chain deadline left | | | N | Y | Y | Y |
| Answer | | | | 429 | Timeout or error | Valid JSON |
| **Action** | Skip | Skip | Stop, 503 | Cooldown, next model | Count failure (pause after 3), next model | Return sentences |
| Test | `test_chain_falls_back_and_cools_down_on_per_minute_quota` | `test_chain_local_cap_counts_failed_calls_and_resets_next_day` | `test_deadline_reached_is_503_and_logged` | `test_quota_error_on_first_model_falls_back_to_second` | `test_chain_pauses_provider_after_three_failures` | `test_text_request_returns_three_sentences_from_the_chain` |

When no model is left, the chain raises and the API returns 503 (`test_chain_all_down_raises_and_never_uses_mock`, `test_timeout_on_every_model_is_503_without_model_names`).

### 6.4 Entry and exit criteria

Entry criteria for system and acceptance testing (W14):

| ID | Criterion |
| --- | --- |
| N-01 | CI green on `main`: Ruff, `alembic upgrade head`, `alembic check`, pytest (T-01) |
| N-02 | Prototype code and its 82 tests committed (T-07) |
| N-03 | Reject fix (INC-29) merged |
| N-04 | Chain selectable by `AI_PROVIDER` (T-08) |
| N-05 | Model order D-03 decided |

Exit criteria for the W16 launch:

| ID | Criterion | Measured by |
| --- | --- | --- |
| E-01 | CI green on the launch commit | GitHub Actions run |
| E-02 | 0 open Critical incidents; Major incidents fixed or dispositioned in the Issue | GitHub Issues |
| E-03 | Every requirement with SAD status Built has at least one passing automated test or one recorded manual result | Annex A |
| E-04 | REQ-PERF-001 p95 measured as in 6.2.2 and at most 10 s, or a dated change request if not | T-10 result |
| E-05 | AI thresholds of [AI Evaluation Plan §8](AI_Evaluation_Plan.md#8-pass-and-ranking-rule) met on the essential set by the primary model: M1 at least 9 of 10, M2 = 0, M3 = 0, M4 = 0, M5 at least 2.5, M6 at least 10 of 11 | AI Evaluation Report |
| E-06 | Statement and branch coverage baseline recorded (no target in v0.1; TBD, Abid proposes one after the baseline) | pytest-cov output |
| E-07 | Café acceptance scenario passed with the real chain and recorded | T-14 record |
| E-08 | Annex A and SRS traceability refreshed | T-22 |

Values still open:

| Value | Decides | Due |
| --- | --- | --- |
| Timeout target of REQ-REL-002: SRS change request to match D-02 (accepted in SAD v1.0: 20 s chain deadline, at most 10 s per attempt) | Veronika with Jiahui | W13 |
| "Demo network" of REQ-PERF-001 (D-07) | Veronika and Abid | W14 |
| WCAG level of REQ-INT-007 (2.1 AA proposed) | Thibaut (D-11) | W14 |
| Abuse limits of REQ-SEC-006 | Abid (D-12) | TBD |
| Availability target of REQ-AVAIL-001 | Abid (D-05) | TBD |
| Coverage target | Abid | After baseline |

Suspension: stop live AI runs when the daily cap is reached; stop system testing when CI is red. Resume when the cause is fixed.

### 6.5 Test data and environment

| Item | Details |
| --- | --- |
| Python | 3.12 in `.venv`; pinned `requirements.txt` and `requirements-dev.txt` (pytest 9.1.1, httpx 0.28.1, ruff 0.17.0) |
| Database for tests | Temporary SQLite file per test from `tests/conftest.py` (`application` fixture runs `alembic upgrade head`) |
| Provider doubles | `MockProvider`, inline fake providers, `httpx.MockTransport`, fake clock |
| AI data | `tests/ai_eval/cases.json` (80 synthetic cases, 88 calls, 37 cases with a photo); 12 drawn photos from `src/ai/eval_photos.py`; `tests/ai_eval/rating_sample.json` |
| Live runs | Gemini free tier with a personal key from `.env` (git-ignored); raw run files in `ai_data/` (git-ignored) |
| CI | `.github/workflows/tests.yml` on `ubuntu-latest`: Ruff, `alembic upgrade head`, `alembic check`, `pytest -q`; no coverage and no client tests today |
| Manual | Team laptops (Windows), two desktop browsers with English voices; versions written down with each result |
| PostgreSQL | Local or CI service container (T-18); version TBD by Abid |

Data rules: no real user photos or personal data; keys never in test files, logs or Issues.

### 6.6 Regression and retesting

| Trigger | Action |
| --- | --- |
| Every push and pull request | Full pytest suite in CI (L1 included) |
| Fixed incident | Retest the failing case, then add or keep an automated test where possible |
| Chain wired into the backend (T-08) | Rerun all requirements marked "Passed with mock": REQ-FUNC-003, REQ-FUNC-012, REQ-ML-004, REQ-INT-005, REQ-REL-001, REQ-REL-002 (T-23); REQ-FUNC-010 is checked with the real chain under E-07 |
| Prompt, model order, post-check or settings change | Essential set rerun (AI Evaluation Plan §9) |
| Prompt freeze in W15 | Full set rerun (88 calls) |
| Client change | Manual checklist rows that touch the changed screen |

### 6.7 Metrics

| Metric | Source |
| --- | --- |
| Tests planned, run, passed, failed, skipped | pytest, checklist |
| Requirement coverage: count per status in Annex A | Annex A |
| Statement and branch coverage | pytest-cov (after T-02) |
| Incidents by severity and status, opened and closed per week | GitHub Issues |
| Latency: n, p50, p95, maximum, cold apart | T-10 |
| Error rate and fallback rate per 100 calls (M13) | Run records |
| AI metrics M1 to M14, kappa | AI Evaluation Report |
| Manual checklist rows passed per browser | T-14 record |

## 7. Testing activities and estimates

Owners are proposed by area and need team agreement. Hours are proposed estimates.

| ID | Work item | REQ | Owner (proposed) | Hours | Week |
| --- | --- | --- | --- | --- | --- |
| T-01 | Fix the 15 Ruff errors of the working tree: 2 import-order errors in `app/api/lexicon.py` and `app/main.py` (the ones on `main`, INC-27) and 13 unused imports that come from the uncommitted changes to `tests/test_ai_chain.py`; CI green | BUILD-001, MAINT-001 | Abid | 1 | W13 |
| T-02 | Add pytest-cov to dev requirements and CI; record statement and branch baseline | BUILD-001, MAINT-001 | Abid | 2 | W13 |
| T-03 | Tests for untested codes and gaps: `GENERATION_LIMIT_REACHED`, `UNSUPPORTED_IMAGE_FORMAT`, `IMAGE_DIMENSIONS_TOO_LARGE` with a decompression bomb, `MIGRATIONS_REQUIRED` and `SUGGESTION_MISMATCH` codes, `DATABASE_UNAVAILABLE`, non-JSON body, `latency_ms` stored | INT-004, FUNC-002, FUNC-006, AVAIL-001, SEC-002, PERF-001 | Veronika | 4 | W13 |
| T-04 | Boundary tests: 20 symbols, 80 and 81 characters, intention 500, photo exactly 5 MiB, 20 MP | FUNC-001, FUNC-002 | Veronika | 2 | W13 |
| T-05 | Define and handle a database write failure (no unhandled 500, no partial record) and test it | REL-001, SEC-002, FUNC-009 | Veronika | 4 | W14 |
| T-06 | Chain and adapter tests: DescribeThenWrite and TextOnly paths, OpenAI-compatible 5xx, Gemini non-429 errors, registry unknown spec, corrupt `usage.json`, late answer discarded, 60 s cooldown and 5 min pause lengths | ML-001, ML-007, REL-002 | Jiahui | 5 | W13 |
| T-07 | Commit the prototype code and the 82 untracked tests so CI runs them (INC-35) | ML-001, ML-007, INT-005 | Jiahui | 1 | W13 |
| T-08 | Make `ChainProvider` selectable by `AI_PROVIDER` (INC-17); integration test through the API with mock transport; one live smoke run | INT-005, ML-001, ML-006, ML-007, REL-002 | Jiahui, Veronika | 6 | W14 |
| T-09 | Change request to the SRS: REQ-REL-002 timeout target taken from D-02 | REL-002 | Veronika | 1 | W13 |
| T-10 | p95 latency run as in 6.2.2 with the wired chain; report n, p50, p95, max | PERF-001 | Veronika, Jiahui | 4 | W14 to W15 |
| T-11 | L2 runs of the essential set on 8 candidate models, blind rating by AI rater agents, team check of gate rows, chain order, `AI_Evaluation_Report.md` | ML-001, ML-002, ML-003, FUNC-003, FUNC-012 | Jiahui (gate check: one other member) | 10 | W13 to W14 |
| T-12 | Negation and injection cases: run the injection case, metamorphic negation pairs in L1, fix the live "no sugar" failure, rerun | ML-003, ML-008 | Jiahui | 3 | W14 |
| T-13 | Extended places run (48 cases) and full set rerun after the W15 prompt freeze | FUNC-011, ML-006 | Jiahui | 4 | W14 to W15 |
| T-14 | Manual system checklist with recorded results in two browsers: café flow, no speech before Confirm, Stop, error not spoken, stale options cleared, Reject after INC-29 fix, keyboard-only path, photo upload | INT-001, INT-002, INT-003, FUNC-006, FUNC-007, FUNC-008, FUNC-010, ML-005, POC-001 | Thibaut | 6 | W14 |
| T-15 | Playwright smoke test of the café flow and Reject (if time allows) | FUNC-010, FUNC-006 | Thibaut | 6 | W15 |
| T-16 | Tests for `/api/lexicon` and the tile mapping (INC-32) | INT-006, INT-004 | Veronika, Thibaut | 3 | W14 |
| T-17 | WCAG 2.1 AA check: contrast, target size, focus order, labels; record findings as incidents | INT-007, INT-001 | Thibaut | 4 | W15 |
| T-18 | PostgreSQL run: migrations, `alembic check` and pytest against PostgreSQL; Compose run if built | PORT-001, DIST-001 | Abid | 4 | W14 |
| T-19 | Automated test that a prepared photo has no EXIF, is at most 1024 x 1024 px and is not stored | SEC-001, FUNC-009 | Abid, Veronika | 2 | W13 |
| T-20 | Cross-account and ownership tests after the SEC-005 merge; abuse limit tests once D-12 is decided | SEC-005, SEC-006 | Abid | 4 | W15 |
| T-21 | Log review, secrets inspection (`.gitignore`, `.env.example`, run files) and licence record check | OBS-001, SEC-003, COMP-001 | Abid | 2 | W15 |
| T-22 | Refresh SRS Chapter 4 traceability and `VERIFICATION.md` (INC-15) from Annex A | CM-001 | Jiahui | 3 | W15 |
| T-23 | Retest "Passed with mock" requirements with the real chain | FUNC-003, FUNC-012, ML-004, INT-005, REL-001, REL-002 | Veronika | 3 | W15 |
| T-24 | Test Completion Report (29119-3 §7.4): results against exit criteria, residual risks, lessons learned | All | Jiahui with all | 4 | W16 |

Total proposed effort: 88 hours.

## 8. Staffing

| Member | Test work | Items |
| --- | --- | --- |
| Veronika Surianinova | Backend unit and integration tests, error codes, boundaries, DB failure, latency run, mock retest | T-03, T-04, T-05, T-08, T-09, T-10, T-16, T-19, T-23 |
| Thibaut de Robien | System tests in the browser, speech, keyboard, accessibility, Playwright | T-14, T-15, T-16, T-17 |
| Jiahui Chen | AI tests and evaluation, chain wiring, plan and reports, traceability | T-06, T-07, T-08, T-10, T-11, T-12, T-13, T-22, T-24 |
| Abid Ali | CI, coverage, PostgreSQL, privacy and security tests | T-01, T-02, T-18, T-19, T-20, T-21 |
| Raters | Two AI rater agents rate blind and a third settles differences (AI Evaluation Plan §7). One member other than the AI owner checks every gate row; name TBD | T-11 |

No training is planned; Playwright (T-15) is the only new tool.

## 9. Schedule

```mermaid
gantt
    title Test schedule W13 to W16 (launch 3 Jan 2027)
    dateFormat YYYY-MM-DD
    axisFormat %d %b
    section Milestones
    Test plan v0.1                     :milestone, m1, 2026-12-09, 0d
    Entry criteria met                 :milestone, m2, 2026-12-14, 0d
    Prompt freeze                      :milestone, m3, 2026-12-21, 0d
    Launch and pitch (W16)             :milestone, m4, 2027-01-03, 0d
    section CI and backend
    T-01 T-02 CI green and coverage    :t1, 2026-12-09, 2d
    T-03 T-04 T-19 missing tests       :t3, 2026-12-09, 5d
    T-05 DB write failure              :t5, 2026-12-14, 4d
    T-16 lexicon tests                 :t16, 2026-12-14, 4d
    T-18 PostgreSQL run                :t18, 2026-12-14, 5d
    section AI
    T-06 T-07 chain tests and commit   :t6, 2026-12-09, 4d
    T-11 L2 runs and rating            :t11, 2026-12-09, 12d
    T-08 wire the chain                :t8, 2026-12-14, 4d
    T-12 negation and injection        :t12, 2026-12-15, 5d
    T-13 extended set and full rerun   :t13, 2026-12-16, 11d
    section System and acceptance
    T-14 manual checklist              :t14, 2026-12-17, 4d
    T-10 p95 latency run               :t10, 2026-12-18, 8d
    T-15 Playwright smoke              :t15, 2026-12-21, 5d
    T-17 WCAG check                    :t17, 2026-12-21, 5d
    T-20 T-21 security checks          :t20, 2026-12-21, 6d
    T-23 retest mock results           :t23, 2026-12-21, 5d
    section Reporting
    T-22 traceability refresh          :t22, 2026-12-24, 4d
    T-24 Test Completion Report        :t24, 2026-12-28, 6d
```

| Week | Dates | Focus | Status report |
| --- | --- | --- | --- |
| W13 | 7 to 13 Dec | CI green, coverage baseline, missing unit tests, commit prototype, L2 runs start | W13 weekly report |
| W14 | 14 to 20 Dec | Chain wired, DB failure, PostgreSQL, manual checklist, negation and injection, rating | W14 weekly report |
| W15 | 21 to 27 Dec | Prompt freeze, full rerun, p95, WCAG, security checks, mock retest, traceability | W15 weekly report |
| W16 | 28 Dec to 3 Jan | Regression on the launch commit, Test Completion Report, pitch | Test Completion Report |

The SRS Gantt plans "Test the integrated system" from 7 to 27 Dec; this schedule keeps that window and adds W16 for the completion report.

## Annex A. Requirement-to-test traceability

Status meanings: **Covered** = automated tests check the acceptance criteria (with the mock where stated); **Partial** = some criteria tested, gaps listed; **Not covered** = no test or recorded result; **Manual** = verified by demonstration or inspection only, with no recorded result yet unless stated. Test files are in [`tests/`](../../tests/). Tests in `test_ai_backend_provider.py`, `test_ai_eval_photos.py` and `test_ai_evaluate.py` are untracked until T-07.

| REQ ID | 25010 characteristic | Level | Existing tests | Status | Planned |
| --- | --- | --- | --- | --- | --- |
| REQ-INT-001 | Interaction capability | System | `test_api.py::test_health_ready_and_demo` (page served only) | Manual | T-14, T-17 |
| REQ-INT-002 | Interaction capability, safety | System | None | Manual | T-14 |
| REQ-INT-003 | Compatibility | Integration, system | `test_api.py::test_photo_input` (PNG only); JPEG and WebP and English voice not tested | Partial | T-03, T-14 |
| REQ-INT-004 | Functional suitability | Integration | `test_api.py`, `test_errors.py`, `test_reuse.py::test_reuse_contract_is_in_openapi`; 5 of 15 codes and `/api/lexicon` not tested | Partial | T-03, T-16 |
| REQ-INT-005 | Maintainability | Integration | `test_errors.py::test_provider_errors_hide_internal_details`, `test_api.py::test_provider_failure_is_safe`, `test_ai_backend_provider.py` (chain injected); not selectable by config (INC-17) | Partial | T-08, T-23 |
| REQ-INT-006 | Functional suitability | Integration, system | None (`/api/lexicon` and `app.js` untested, INC-32) | Not covered | T-14, T-16 |
| REQ-INT-007 | Interaction capability | System | None (Planned) | Not covered | T-17 |
| REQ-FUNC-001 | Functional suitability | Integration | `test_api.py::test_invalid_inputs` (21 symbols, 501 characters, `es`, empty, extra field), `test_errors.py::test_validation_error_keeps_detail_list`; 20, 80/81 and 500 not tested | Partial | T-04 |
| REQ-FUNC-002 | Functional suitability | Integration | `test_api.py::test_photo_input`, `test_oversized_photo`, `test_invalid_photo_and_payload`, `test_errors.py::test_image_error_codes`; 20 MP and 415 unsupported format not tested | Partial | T-03, T-04 |
| REQ-FUNC-003 | Functional suitability | Integration | `test_api.py::test_generation_persists_and_survives_restart` (mock), `test_ai_backend_provider.py::test_text_request_returns_three_sentences_from_the_chain` | Covered (mock) | T-11, T-23 |
| REQ-FUNC-004 | Functional suitability | Integration | `test_api.py::test_unknown_request`, `test_errors.py::test_request_not_found` | Covered | |
| REQ-FUNC-005 | Functional suitability | Integration | `test_api.py::test_cannot_accept_another_requests_suggestion`, `test_invalid_feedback`, `test_feedback_is_idempotent_and_can_be_changed` | Covered | |
| REQ-FUNC-006 | Functional suitability | Integration, system | `test_api.py::test_regeneration_excludes_entire_chain`, `test_changed_intent_requires_new_chain`, `test_errors.py::test_changed_inputs`; client Reject broken (INC-29), chain limit untested | Partial | T-03, T-14, T-15 |
| REQ-FUNC-007 | Safety, interaction capability | System | None | Manual | T-14, T-15 |
| REQ-FUNC-008 | Interaction capability | System | None | Manual | T-14 |
| REQ-FUNC-009 | Functional suitability, security | Integration | `test_api.py::test_generation_persists_and_survives_restart`, `test_feedback_is_idempotent_and_can_be_changed`; "no raw photo stored" not asserted for the backend database | Partial | T-05, T-19 |
| REQ-FUNC-010 | Functional suitability | Acceptance | None recorded | Manual | T-14, T-15 |
| REQ-FUNC-011 | Functional suitability | System, AI L2 | Extended cases exist in `cases.json` but not run; no test of the extra places in the app | Not covered | T-13, T-14 |
| REQ-FUNC-012 | Functional suitability | Integration | `test_api.py::test_mock_does_not_misrepresent_free_text` (mock, 201 empty), `test_ai_backend_provider.py::test_answer_that_is_not_json_gives_empty_list` | Covered (mock) | T-23 |
| REQ-PERF-001 | Performance efficiency | System | None: `latency_ms` stored but not asserted; p95 not measured | Not covered | T-03, T-10 |
| REQ-SEC-001 | Security | Unit, integration | `test_ai_backend_provider.py::test_photo_reaches_the_model_as_small_jpeg` (384 px JPEG to the model); EXIF removal and 1024 px limit of `prepare_image` not tested | Partial | T-19 |
| REQ-SEC-002 | Security | Integration | `test_errors.py::test_provider_errors_hide_internal_details`, `test_api.py::test_provider_failure_is_safe`, `test_ai_backend_provider.py::test_timeout_on_every_model_is_503_without_model_names` | Covered | T-05 |
| REQ-SEC-003 | Security | Unit, inspection | `test_gemini_scripts.py::test_key_is_sent_in_header_not_url`, `test_key_from_env_file`, `test_saved_generations_have_results_but_no_key_or_image`; repository inspection not recorded | Partial | T-21 |
| REQ-SEC-004 | Security | Integration, system | `test_api.py::test_invalid_inputs`, `test_invalid_photo_and_payload`; output escaping in the client not tested | Partial | T-14, T-15 |
| REQ-SEC-005 | Security | Integration | None on `main` (Branch) | Not covered | T-20 |
| REQ-SEC-006 | Security | Unit, integration | `test_ai_chain.py::test_chain_local_cap_counts_failed_calls_and_resets_next_day`, `test_ai_backend_provider.py::test_parallel_requests_cannot_pass_the_daily_cap`, input size tests; public rate limit TBD | Partial | T-20 |
| REQ-SEC-007 | Security | Inspection | None (Planned) | Not covered | None planned before W16; team decides (D-08) |
| REQ-REL-001 | Reliability | Integration | `test_api.py::test_invalid_provider_output_is_not_saved`, `test_errors.py::test_provider_errors_hide_internal_details`, `test_ai_chain.py::test_sentences_from_text_tolerates_extra_text_and_bad_json` | Covered | T-05, T-23 |
| REQ-REL-002 | Reliability | Unit, integration | `test_api.py::test_provider_failure_is_safe`, `test_ai_chain.py::test_gemini_timeout_becomes_unavailable_without_details`, `test_ai_backend_provider.py::test_deadline_reached_is_503_and_logged`; target TBD, chain not wired | Partial | T-06, T-08, T-09 |
| REQ-REL-003 | Reliability | Integration | `test_api.py::test_feedback_is_idempotent_and_can_be_changed`, `test_concurrent_identical_feedback_succeeds_once_in_database` | Covered | |
| REQ-AVAIL-001 | Reliability | Integration | `test_api.py::test_health_ready_and_demo`, `test_readiness_requires_migration` (status codes only) | Covered | T-03 (error codes) |
| REQ-OBS-001 | Security | Unit, inspection | `test_gemini_scripts.py::test_saved_generations_have_results_but_no_key_or_image`, `test_ai_retrieval.py::test_store_keeps_no_photo_and_skips_damaged_lines`, `test_ai_evaluate.py::test_record_keeps_raw_filtered_and_dropped_but_no_image`; log review not done | Partial | T-21 |
| REQ-COMP-001 | Process (licensing) | Inspection | None (Planned) | Manual | T-21 (licence record check, Abid) |
| REQ-COMP-002 | Process | Inspection | Git history and Issues | Manual | T-24 |
| REQ-INST-001 | Flexibility (installability) | Demonstration | None recorded (README quick start) | Manual | T-18 |
| REQ-BUILD-001 | Maintainability | CI | `.github/workflows/tests.yml` exists; fails at Ruff since 18 Nov (INC-27) | Partial | T-01, T-02 |
| REQ-DIST-001 | Flexibility | Demonstration | None (Planned) | Not covered | T-18 |
| REQ-MAINT-001 | Maintainability | Integration | `test_api.py::test_migration_roundtrip_and_schema_match`; provider injected through `create_app` in `test_errors.py` | Covered | |
| REQ-PORT-001 | Flexibility | Integration | `test_api.py::test_migration_roundtrip_and_schema_match` (SQLite only) | Partial | T-18 |
| REQ-POC-001 | Functional suitability | Acceptance | None recorded | Manual | T-14 |
| REQ-CM-001 | Process | Inspection | Git history, Revision History | Manual | T-22 |
| REQ-ML-001 | Functional suitability | Unit, AI L2 | `test_ai_chain.py::test_gemini_request_has_json_fields_low_resolution_and_examples`, `test_gemini_scripts.py::test_body_requests_json_low_thinking_and_low_media_resolution`; no evaluation report | Partial | T-06, T-08, T-11 |
| REQ-ML-002 | Functional suitability | Unit | `test_ai_eval_cases.py` (244 dataset checks), `test_ai_eval_photos.py`, `test_ai_evaluate.py::test_core_set_is_37_calls_and_full_set_88` | Covered | |
| REQ-ML-003 | Safety, functional suitability | Unit, AI L2/L3 | `test_ai_chain.py::test_clean_sentences_keeps_negation_and_drops_repeats`, `test_ai_backend_provider.py::test_negative_wish_drops_sentence_without_negation`, `test_user_input_is_json_data_and_parent_sentences_are_avoided`, `test_ai_eval_cases.py::test_forbidden_terms_only_appear_in_injection_inputs`; injection case not run live, live negation failure open | Partial | T-11, T-12 |
| REQ-ML-004 | Functional suitability | Integration | `test_api.py::test_photo_input` (`image_analyzed` false with mock), `test_ai_backend_provider.py::test_text_request_returns_three_sentences_from_the_chain`, `test_photo_reaches_the_model_as_small_jpeg` (true with photo) | Covered | T-23 |
| REQ-ML-005 | Safety | Integration, system | Feedback API tests in `test_api.py`; client Reject broken (INC-29), Confirm and Stop not tested | Partial | T-14 |
| REQ-ML-006 | Functional suitability | Unit, integration | `test_ai_chain.py::test_chain_all_down_raises_and_never_uses_mock`, `test_ai_evaluate.py::test_answer_with_another_prompt_version_is_run_again`, provider column in `test_api.py::test_generation_persists_and_survives_restart`; rollback undefined | Partial | T-08, T-13 |
| REQ-ML-007 | Reliability | Unit, integration | `test_ai_chain.py` chain tests, `test_ai_backend_provider.py` (fallback, cap, deadline); not wired; cooldown and pause lengths not asserted | Partial | T-06, T-08 |
| REQ-ML-008 | Functional suitability | Integration, unit | `test_reuse.py` (20 tests, exact match), `test_ai_retrieval.py::test_negated_and_plain_wish_never_match`, `test_reuse_needs_a_near_identical_request`; threshold conflict open (INC-14), client does not call reuse (D-04) | Partial | T-12 |

Counts:

| Status | Requirements |
| --- | --- |
| Covered | 11 (2 of them with the mock only) |
| Partial | 21 |
| Not covered | 7 |
| Manual | 10 (none with a recorded result yet) |
| **Total** | **49** |

## Annex B. Mapping to ISO/IEC/IEEE 29119-3 and IEEE 829

| 29119-3:2021 §7.2 Test Plan | This plan | IEEE 829-2008 Master/Level Test Plan (superseded) |
| --- | --- | --- |
| Context of testing: projects, test items, scope, test basis | 1 | Introduction, test items, features to be tested, features not to be tested |
| Assumptions and constraints | 2 | Introduction (assumptions), environmental needs |
| Stakeholders | 3 | Responsibilities |
| Testing communication | 4 | Test deliverables |
| Risk register (product and project) | 5 | Risks and contingencies |
| Test strategy: levels, types, techniques | 6.1 to 6.3 | Approach |
| Completion criteria | 6.4 | Item pass/fail criteria, suspension and resumption criteria |
| Test data and environment requirements | 6.5 | Environmental needs |
| Retesting and regression | 6.6 | Approach |
| Metrics | 6.7 | Approach |
| Testing activities and estimates | 7 | Testing tasks |
| Staffing | 8 | Staffing and training needs |
| Schedule | 9 | Schedule |
| (not in the 29119-3 Test Plan) | Annex A | Features to be tested (traceability) |

## Annex C. Sources

- ISO/IEC/IEEE 29119-3:2021, Software testing, Part 3: Test documentation. Table of contents preview: https://cdn.standards.iteh.ai/samples/79429/27623aa24dba41a2876884c0ec57f5d7/ISO-IEC-IEEE-29119-3-2021.pdf
- ISTQB Certified Tester Foundation Level Syllabus v4.0.1: https://www.istqb.org/wp-content/uploads/2024/11/ISTQB_CTFL_Syllabus_v4.0.1.pdf (§1.4.4 traceability, §2.2 levels and types, §5.1 planning and entry/exit criteria, §5.2.3 risk-based testing, §5.3 metrics and reports, §5.5 defect reports)
- ISO/IEC 25010:2023, Product quality model: https://www.iso.org/standard/78176.html
- ISO/IEC TR 29119-11:2020, Guidelines on the testing of AI-based systems: https://www.iso.org/standard/79016.html
- SWEBOK Guide v4, Chapter 5 Software Testing
- NIST AI 600-1, Generative AI Profile (confabulation risk); NIST AI RMF 1.0, MEASURE function
- IEEE 829-2008, Standard for Software and System Test Documentation (superseded by ISO/IEC/IEEE 29119-3)
- Team documents: [SRS v0.5](../requirements/SRS.md), [SAD v1.0](../design/SAD_v1.0.md), [AI Evaluation Plan](AI_Evaluation_Plan.md), [ERRORS.md](../ERRORS.md), [CI workflow](../../.github/workflows/tests.yml)
