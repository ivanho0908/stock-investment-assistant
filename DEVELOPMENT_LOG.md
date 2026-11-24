# Person B Development Record

Date: 2026-11-14 (Asia/Hong_Kong). Scope: Week 8–9 baseline only.

## Phase 1 — Environment Setup and Person A Acceptance

- Created: project-local `.python/` (Python 3.12.16), `.venv/`, `reports/original_manifest.json`, `reports/acceptance_A_mac.json`, `reports/acceptance_A_mac.txt`, `reports/tests_A_mac.txt`, `reports/five_stock_queries.json`.
- Read: README, HANDOFF, STOCK_SELECTION, experiment config/lock, profiles, pipeline, database, validation, test_project, verify_delivery, requirements, quality/self-check reports. Confirmed CSV, SQLite, SHA256SUMS and .gitignore exist.
- Implemented: isolated environment; installed A dependencies; independently reran verification and regression tests before starting B code. Saved hashes of every original delivered file.
- Results: 19 acceptance checks, 25 regression tests PASS. Offline reconstruction and repeat import PASS in temporary storage. Each ticker has 1,258 rows from 2020-01-02 to 2024-12-31; inclusive 2024-12-23 to 2024-12-31 queries each return six rows. Zero post-cutoff rows; test-period queries rejected.
- Problems: system Python is 3.8.10 and no 3.12 executable existed. Installed Python 3.12 into the project with temporary uv bootstrap; did not modify system Python. Dependency downloads required network permission. No A implementation blocker found and no A code/data correction needed.

## Phase 2 — GPT-4o API Client

- Created: `backend/__init__.py`, `backend/api_client.py`, `requirements_B.txt`, `requirements_B-lock.txt`, `.env.example`, `logs/.gitkeep`; later added `backend/cost_report.py` for read-only usage aggregation.
- Modified: `.gitignore` only, adding secrets/logs/runtime/test exclusions. Original copy: `reports/original_gitignore.txt`; its hash matches the original manifest. A's requirements and lock are unchanged.
- Implemented: official OpenAI Python SDK, GPT-4o, 20-second timeout/5-second connect timeout, two bounded SDK retries, JSON object format, no output regeneration, safe MockTransport, explicit live/paid/key gates, UTC run IDs, full request/response/usage/model/fingerprint records, per-run atomic 0600 logs, pricing provenance, cached-token costing, unknown-cost handling and cost summary.
- Results: mocked official SDK round trips, cache-aware costing, missing usage, 429/500/401, connection/timeout, bounded retry, sanitized errors, key gates and unavailable audit storage PASS. No OpenAI network requests made.
- Problems: actual API access cannot be accepted without an owner-supplied Key and approved paid call. Official GPT-4o documentation marks the model Deprecated; requested model retained without fallback. Failed/interrupted calls may have unknown costs; the ledger explicitly reports that uncertainty.

## Phase 3 — Baseline Model

- Created: `backend/settings.py`, `backend/schemas.py`, `backend/baseline.py`, `baseline_manifest.json`, `tests/test_baseline.py`.
- Implemented: reusable Baseline and standalone CLI; one simple fixed system prompt and investor-only user message. Reads original frozen Profile values and fixed ticker pool with hash checking. Separately records JSON/constraint issues without modifying, retrying or replacing raw responses. No price/database dependency in the baseline path.
- Results: P1/P2/P3 exact values PASS; transport capture confirms only allowed conditions and fixed format go to the model. Invalid JSON, non-finite constants, duplicate keys, wrong types, unknown/duplicate ticker, over-cap/over-budget amounts, cash/percentage mismatches, refusal/truncation all reported without repair. Prompt/settings match B manifest.
- Problems: temperature zero and model alias do not guarantee reproducibility. Actual returned model/fingerprint retained for later comparison. Mock fixture uses synthetic allocations and zero tokens, never research evidence.

## Phase 4 — Backend API

- Created: `backend/main.py`, `tests/test_api.py`.
- Implemented: GET health/stocks/profiles/model-info and POST recommend; Pydantic strict inputs, fixed profile OR explicit custom conditions, forbidden extra fields, exact universe, positive finite numeric constraints, same-origin static frontend, safe error responses and hidden server files.
- Results: exact profile JSON, stock universe, all five endpoints, custom input, invalid amounts/types/parameters/profiles/universe, errors and key/storage protection PASS. Real Uvicorn startup observed on 127.0.0.1:8000.
- Problems: discovered FastAPI's default validation-error serializer fails on NaN input. Added a handler emitting only loc/msg/type to return clean 422 without echoing arbitrary input. Regression test PASS. Local port binding required execution permission in this environment.

## Phase 5 — Frontend

- Created: `frontend/index.html`, `frontend/style.css`, `frontend/app.js`; `reports/browser_P1.txt`, `browser_P2.txt`, `browser_P3.txt`, desktop/mobile observation JSON and `frontend_desktop.png`/`frontend_mobile.png`.
- Implemented: English profile selector with original values; allocation table/reasons, remaining cash, purchase steps, chart, original JSON/run details, mock/live badges, loading and API errors, responsive cards and horizontally scrollable mobile table. Uses same-origin Backend only; textContent prevents model text becoming executable HTML. Invalid outputs remain visible with issues and no allocation chart.
- Results: real browser submits for P1/P2/P3 all rendered correct fixture results; remaining cash $5,000/$12,500/$25,000 respectively. Desktop and iPhone 14 390px layouts visually inspected. JavaScript syntax check PASS. Agent browser session closed after inspection.
- Problems: installed browser extension protocol 1.8 does not support the CLI's newer `read`; used supported `sync` and current observation receipts instead. No extension update or browser setting changes required.

## Phase 6 — Integration Tests and Documentation

- Created: `README_B.md`, this log, final evidence in `reports/tests_B.txt`, `tests_A_final.txt`, `acceptance_A_final.json/.txt`, `cost_summary.json`, `final_summary.json`.
- Implemented: Mac installation/startup/testing instructions, standalone CLI, API contract, model/paid gate instructions, output issue semantics, research caveats, evidence links and Week 10–11 extension interfaces. Full tested dependency versions captured separately from A's locks.
- Results: final B suite **53 PASS**; original A unittest **25 PASS**; final A delivery verification **19 checks + 25 tests PASS**. `pip check`: no broken requirements. Original A file hashes unchanged except documented .gitignore extension. Six local demonstration runs, all mock, zero live calls and zero API cost.
- Problems: one dependency TestClient/httpx deprecation warning, no test failure; versions captured. Real Key/account/model availability and true recommendation/usage/cost remain untested by design. No original Proposal document was supplied beyond the requested requirements, so completion is assessed against this task's stated Week 8–9 scope.

## Next-stage interfaces (prepared, not implemented)

`APIClient.complete(messages)` can be reused for the same model settings and audit format. `Conditions`, `Portfolio`, and `RecommendationResult` define contracts for a separate Enhanced module. Keep baseline prompt and implementation fixed and assign Enhanced a separate version/run identity. A's `database.query_prices()` remains available for a future historical-only Enhanced path; it is never called by the current Baseline. RAG, Enhanced prompting, self-loop validation, test-price collection and portfolio return evaluation have not been implemented.

---

# Conversational Chatbot Refactor — 2026-11-14

This section supersedes the earlier form-first UI description. The earlier 53-test report describes the initial Person B delivery; all those tests are preserved.

## Inspection and implementation

The previous homepage submitted a single profile to `/recommend`; it had no session mechanism. Refactored incrementally around the existing Client and Backend instead of replacing the Baseline.

Modified files:

- `backend/api_client.py`: optional workflow/session audit metadata and deterministic chat fixture dispatch; unchanged default Baseline SDK settings/transport/response format.
- `backend/main.py`: registers independent `/api` chat routes before static-file mount; existing endpoints and `/recommend` implementation remain intact.
- `frontend/index.html`, `style.css`, `app.js`: chat-first layout, message history/composer, compact Profile selector, starter prompts, loading/errors, portfolio cards/chart/risks, mobile collapsible results and refresh restore.
- `README_B.md`, `DEVELOPMENT_LOG.md`: current running instructions, API contract, limitations, demo conversation and evidence.

New files:

- `backend/chat_schemas.py`: validated chat/session input and optional portfolio response contracts.
- `backend/conversations.py`: UUID session persistence in gitignored `logs/conversations/`, per-session flock, atomic 0600 writes and clear/read operations. No changes to A's stocks.db.
- `backend/chat.py`: dedicated conversational prompt/context, explicit custom preference collection, retained active constraints/current portfolio, raw-output issue recording and valid-only portfolio commits.
- `backend/chat_mock.py`: deterministic recommendation, selected-stock explanation/comparison, cash revision, named reduction, risk explanation and missing-input clarification.
- `backend/chat_routes.py`: POST /api/sessions, GET/DELETE /api/sessions/{id}, POST /api/chat; no-cache session responses.
- `frontend/portfolio.js`: independently tested portfolio state transition.
- `frontend/baseline.html`, `baseline.js`, `baseline.css`: preserves the form workflow separately; JS and CSS are byte-for-byte the pre-refactor assets.
- `tests/test_chat.py`, `tests/test_portfolio_state.cjs`: new regression coverage without overwriting any previous test.
- `reports/chat_refactor/`: before hashes, test outputs, acceptance report, screenshots, browser checks and final summary.

## Session behavior and isolation

Sessions retain the latest 40 ordered messages; model requests include the latest 12 messages plus the active investor conditions and valid current portfolio. Earlier messages are dropped explicitly rather than summarized by another model. Inputs are limited to 2,000 characters, natural-language replies to 6,000. Start/profile switch creates a fresh UUID. New conversation clears the current saved session and starts another; audit records remain retained. Browser localStorage contains only the current bearer session ID.

A per-session nonblocking flock prevents concurrent turns and clear/read races across local workers. Request IDs prevent immediate duplicate completions; revisions reject stale-tab submissions. Failed transport requests do not append a half-completed turn. UI keeps the draft, reports errors and does not auto-retry. An interrupted or storage-failed request may still incur unknown provider usage in a future live deployment; the local demo is not a distributed exactly-once billing service.

Fixed profiles always use the original A parameters. Custom scenarios start with missing fields and gather explicit preferences across turns. Ambiguous risk input is not assumed. A custom condition change invalidates an old portfolio, preventing display against a new budget. Cash requests remain separate hypothetical state. Invalid model output is audited with original text; the last valid portfolio remains in place, with no silent repair or regeneration.

`/recommend`, baseline.py, original schemas, baseline_manifest, all original A/B tests and A experiment/data files are unchanged. Baseline receives exactly its original two messages. Chat has its own prompt, version, context and `workflow=conversational_demo` log label; baseline_version is null for chat. Chat observations must not enter controlled experimental samples.

## Actual validation

- Full Python suite: **112 tests passed** = 25 Person A + 53 pre-existing Person B + 34 added chat cases; 8 unittest subtests also reported passing. See `tests_final.txt`.
- A verification: **19 acceptance checks and 25 regression tests passed**, 6,290 historical rows, no post-cutoff data. See `acceptance_A.json` and `acceptance_A.txt`.
- JavaScript: **8 portfolio-state assertions passed**; app.js and preserved baseline.js syntax checks passed.
- `pip check`: no broken requirements. No dependency changes needed.
- File hashes confirm all A data/config/source files are unchanged and .gitignore has not changed again; original B tests, Baseline implementation/Prompt/schema/manifest and baseline JS/CSS are preserved.
- Expected dependency deprecation warnings remain (TestClient/httpx and exchange-calendars/NumPy); no test failures.

Browser tests were executed against the real local Mock Backend at port 8001, not inferred from API tests:

1. Desktop 1280×720: initial natural-language request, observed loading/disabled controls, five-stock allocation and $2,000 cash.
2. MSFT-versus-TSLA explanation preserved the portfolio; first-two comparison used MSFT/AMZN.
3. Requested 40% cash updated the preview to $4,000 cash and five $1,200 positions.
4. Risk explanation preserved the revised portfolio.
5. Page reload restored ten messages and the same $4,000 cash preview.
6. Mobile viewport 390×844: conversation-first layout, collapsed portfolio on reload, expand to show the restored allocation, message send and Shift+Enter without premature submission.
7. Scroll interaction exercised in the chat container, with scrollable content and nonzero scroll offset observed.
8. New conversation cleared messages/portfolio; P2 selected with $25,000/36 months/30% cap and no prior history.
9. `Keep 101% in cash` showed a readable error, preserved the draft and did not add a message pair.
10. Custom with only $10,000 asked for missing risk, horizon and cap instead of inventing them.
11. Preserved Baseline page submitted successfully and displayed the original Mock $5,000 remaining cash.

Browser-skill's test tab repeatedly stayed at about:blank with unavailable observation coverage. Closed/reconciled that failed attempt and used the Codex in-app browser via CUA for the tests listed above. Reset temporary viewport and closed the successful test tab. Screenshots: `chat_desktop.jpg`, `chat_mobile.jpg`. Detailed outcome record: `browser_results.json`.

## Remaining limitations and future interface

No real API Key was used or paid API call activated. Actual GPT-4o access, real dialogue quality, provider latency/usage and bills remain untested. Mock is a deterministic scripted demo, not a trained financial model. Custom parsing supports explicit English values and asks for unsupported/ambiguous preferences. Context is bounded; very old references may need restatement.

This is a localhost single-user demo with bearer UUIDs, not a multi-user authenticated deployment. Sessions survive service restart on the same storage; browser restore depends on localStorage. Clearing a session does not purge audit logs or delete previous profile sessions. General provider/cost uncertainty from the initial README still applies.

A future Enhanced service may reuse the `/api/chat` assistant-message/optional-portfolio contract, so the frontend can remain. It must receive a separate workflow/version; controlled `/recommend` stays independent. No vector database, RAG, self-loop, image/voice features, market-data feed, holdout-price retrieval, trades or portfolio-return evaluation were added.

---

# Final Real-API Acceptance Preparation — 2026-11-15 (Asia/Shanghai)

Status: **free preparation completed; credential-dependent and paid stages NOT executed.** The owner explicitly requested a separate approval before the first paid call. No approval or Key has been supplied in this turn.

## Inspected

Read the existing Client/Baseline, API/chat/session modules, frontend assets, original tests, README_B, development log and frozen experiment files. Official SDK, GPT-4o, live/mock gates, Baseline/chat endpoints and usage/cost audit exist. No rebuild was needed. A's files, stocks.db, experiment config/lock and profiles remain unchanged.

A safe credential check printed only booleans: no environment Key, no .env, effective mock, paid flag false. Local audit review: 15 Mock runs, 0 live runs, US$0 known local estimated cost. No account invoice or account-level spending access is available; this is a local evidence statement. No Key was printed, entered, copied or sent.

## Minimal additions

- Added `backend/budget.py`: hard local US$5 project budget, prior-cost reconciliation, pre-call byte-based conservative input/output/retry reservation, cross-process lock, persisted ledger under ignored logs/budget, retained unknown/retry liability, fail-closed handling of unresolved prior live records.
- Modified `backend/api_client.py`: applies live budget guard; preserves default Baseline generation settings, allows a smaller explicit connection probe output limit and zero-retry acceptance transport; saves elapsed time and response ID; price provenance rechecked 2026-11-15. Actual live construction refuses stale pricing dates. No environment paid flag changed.
- Added `backend/final_acceptance.py`: free prepare, immutable experiment conditions/Prompt/hash, explicit approval + owner-configured credential/live gates, sequential one-shot connection/chat/baseline stages, original-answer archiving and reviewable quality report generation. No automatic retries, corrections, best-answer selection or Enhanced logic.
- Added `tests/test_final_acceptance.py`: budget limits, prior/unknown cost, retry liability, audit failure, preserved original results, no SDK without approval/credentials, safe current-source freeze and full synthetic archive rehearsal in pytest temporary storage only.
- Added `experiments/baseline/` condition-only files, `experiments/acceptance/` plan/preparation/environment records, and `BASELINE_ACCEPTANCE_REPORT.md` with explicit pending status. No P1/P2/P3 raw result files were created.
- Updated README_B and this log; evidence recorded in `reports/final_acceptance/`.

## Cost plan and research conditions

Plan: eight primary requests (one minimal probe, four specified P1 chat messages, one independent Baseline for each original profile). Expected input/output 12,028/5,816 tokens; expected cost $0.08823. Conservative capped single-attempt total $0.39856. Planning reserve for two additional attempts per request $1.19568, but those retries are not authorized or automatic. Acceptance SDK retries are zero and request failure stops execution for review. General Client retains its original bounded retry default with conservative retry budget reservations.

Official GPT-4o page checked for applicable direct API text rates on 2026-11-15: input $2.50, cached input $1.25, output $10 per million. Planning uses no cache discount. Model marked Deprecated, retained exactly as requested; real availability remains unverified. Recheck if approval occurs on another day. Local guard does not replace account-level limits.

Saved exact original Prompt (SHA-256 97673b42cce089e8e364a925711a245f44d54e0620d8baff036b230be39d41f5), original profiles, stock order, temperature 0, output cap 2000, response format and store settings. No future/holdout data or chat history is in Baseline inputs. A dates and original freeze are untouched. Potential pretrained 2025 information and alias drift are explicitly recorded as research limitations.

## Results and pending work

All tests executed in this turn are offline/MockTransport. Full synthetic acceptance-stage rehearsal saves only into disposable pytest directories, never project official Baseline result paths. The invalid synthetic P2 allocation stays invalid in its test archive, proving no automatic repair or resampling. Final numeric results are in `reports/final_acceptance/tests_all.txt`; A acceptance and frontend assertions were rerun separately. Existing deprecation warnings are retained and not treated as test failures.

Actual connection, returned real model ID, real Token Usage, live four-turn semantics/frontend rendering, official P1/P2/P3 results and post-result factual review are all pending. Mock success does not establish any of them. Root BASELINE_ACCEPTANCE_REPORT is a preparation status report, not a claim of completed acceptance. No holdout returns, RAG, self-loop or Enhanced output was produced.

Before Week 10–11 controlled comparison: obtain approved actual Baseline outputs once, preserve returned IDs/settings/hash, finish human review of chat and unsupported claims, then define separate Prompt Engineering/RAG/validation workflow versions and an evaluation rubric. Keep holdout prices separate and obtain them only at the appropriate later evaluation stage.

Final free verification outcome: **138 Python tests PASS**, **8 unittest subtests PASS**, **8 frontend assertions PASS**, **19 A acceptance checks + 25 A regression tests PASS**, pip check PASS. No current test failures. No real result files or paid calls exist. Remaining local budget is US$5; no Key/paid flags were enabled. This directory has no Git repository metadata, so security checks establish absence of .env/key-like strings in local source and records, not a Git-history audit. See `reports/final_acceptance/summary.json`.

---

# Owner-Approved Real Acceptance Attempt — 2026-11-16 (Asia/Shanghai)

The owner explicitly approved the planned eight primary calls, with a US$1.20 round reserve and US$5 cumulative project cap, and required an immediate stop on any API/model/budget error. Approval was recorded without changing the original frozen conditions or Prompt.

## Preflight and minimal necessary control

- Confirmed `.env` exists with nonempty Key, permissions 0600. Neither the value nor a fingerprint/prefix was printed. Key/account validity cannot be inferred from file presence.
- Before the first call, local costs/reserves were US$0 and no prior real intent/result existed.
- Used OpenAI Docs to recheck the same numerical GPT-4o text rates on 2026-11-16. Original 2026-11-15 frozen config/environment snapshots were preserved byte-for-byte.
- Added `backend/approved_acceptance.py` plus `tests/test_approved_acceptance.py`. The new controller records today's additive price/approval provenance, checks original source hashes, allows exactly one SDK completion per ordered stage with retries 0, caps new round exposure at US$1.20 and keeps the existing project US$5 guard. It has no fallback-model path.
- Approval saved at `experiments/acceptance/approval_20261116.json`. Process-local paid activation was authorized by the owner; `.env` remains mock/false and was not rewritten.

## Actual first request and mandatory stop

Initiated exactly one completion against official OpenAI using requested model `gpt-4o`, the minimal JSON status prompt, max_completion_tokens 64, SDK retries 0. Started UTC 2026-11-16T04:45:40.855590+00:00 (12:45:40.855590 Asia/Shanghai).

It failed after 5.195744958 seconds with **APIConnectionError**, no HTTP status/provider error code, no returned model/response ID and no usage. Audit run ID: `50cf7134-2f67-4f3c-baae-3dc3c5efb2d5`.

Immediately stopped: no network/model diagnostic retry, no alternate model, no four-turn real chat, no P1/P2/P3 Baseline generation. Actual Key validity, billing permission and model availability remain unverified. The sanitized audit does not preserve the lower-level transport cause, so DNS/TCP/TLS cannot be distinguished without further diagnostic scope. No unsupported root-cause claim was made.

Provider charges and tokens are **unknown**, not asserted zero. Local accounting retained the original full upper reservation **US$0.00156** with unknown outcome. Project charged-or-reserved total is US$0.00156, remaining US$4.99844. This is not a confirmed invoice charge. Failed-stage marker prevents any subsequent paid stage; an offline test of the next-stage gate confirmed the stop.

## Artifacts and verification

- Preserved audit: `logs/50cf7134-2f67-4f3c-baae-3dc3c5efb2d5.json` and budget ledger.
- One-shot intent: `experiments/acceptance/intents/connection.json`.
- Stop/failure: `experiments/acceptance/failures/connection.json`.
- Round outcome: `experiments/acceptance/round_20261116_run_log.json`.
- Immutable report: `experiments/acceptance/report_20261116.md`; current report: `BASELINE_ACCEPTANCE_REPORT.md`.
- Updated README_B with actual failed status. No formal raw Baseline files exist.
- After the failure: **145 Python tests PASS**, **8 unittest subtests PASS**, **8 frontend assertions PASS**, **19 A acceptance checks + 25 A regression tests PASS**. Existing deprecation warnings remain; no offline test failed. The actual API connection did fail.
- Verified A source/data/config/lock/Profile and Baseline implementation/Prompt/hash unchanged. Exact Key scan found no copies in source, logs, reports or experimental artifacts. No credentials went to GitHub. `.env` is 0600 and its mode/paid flag are still mock/false.

## Closure decision

Person B implementation and offline/Mock acceptance pass, but **Week 8–9 cannot be formally closed as real GPT-4o acceptance**. Connection, billing/access verification, real multi-turn behavior and three official Baseline observations remain missing. No fabricated allocations or substituted Mock results were supplied.

Before further paid testing: agree on connection-diagnostic scope, reconcile provider usage for this unknown attempt, and make a separate decision on a new connection attempt. The remaining calls do not resume automatically under this stopped round. Week 10–11 controlled Enhanced comparisons still require immutable real Baseline outputs and consistent model/settings, with separate Prompt Engineering/RAG/validation identities and untouched holdout data.

---

# Credential-Free Connection Diagnosis — 2026-11-17 (Asia/Hong_Kong)

Scope expressly excluded reading Key content, credential-bearing HTTP, paid calls, automatic GPT-4o retests or system network/security changes. `.env` was not opened; metadata only confirmed 0600. Existing tests were run with PYTHON_DOTENV_DISABLED=1 before dotenv file access, forced mock/false flags, and synthetic SDK transports.

Read old acceptance reports/audit, Client/controller, HTTPX and SDK error mapping. Historical APIConnectionError lacks the persisted lower cause, so exact DNS/TLS/socket exception cannot be recovered. Its 5.1957 seconds is close to connect=5, but the installed SDK maps explicit HTTPX timeouts to APITimeoutError; ConnectTimeout is not proven.

Actual no-auth diagnostics: authorized scope DNS resolved; verified TCP/TLSv1.3 completed in ~1.30s; HTTPX default, HTTPX trust_env=False and curl all returned 401 in ~0.56/1.72/1.11s respectively. Curl used -q/--no-netrc, no retries/redirects; every HTTP request was a fixed GET /v1/models with no Authorization/Cookie/API-Key. No SDK network request was made. TLS verification and hostname checking remained on.

Default restricted-scope DNS separately failed with gaierror errno 8. macOS HTTP/HTTPS system proxies are enabled, loopback, no URL userinfo. HTTPX's urllib fallback discovers system proxies even when proxy environment variables are absent. DNS supplied a 198.18/15 special-use address, compatible with virtual DNS/tunneling, not proof of a fault. The current authorized route nevertheless passed all free HTTPS checks. Official status reported operational when checked; historical regional/transient issues remain possible.

Final historical classification H: insufficient evidence. Current environment-dependent connectivity is confirmed, but cannot retroactively establish yesterday's exact cause. No persistent Client/CA/Proxy problem was demonstrated, so no runtime or system setting was changed. Added only the no-auth diagnostics script, 17 offline diagnostic test cases and report/evidence. No need for user VPN/Proxy/TLS changes is established.

Verification: 162 Python tests + 8 unittest subtests PASS; 8 frontend assertions PASS; A verifier 19 checks/25 regressions PASS. Runtime Client/controller, all A files, Baseline Prompt/config/hash and budget ledger hashes unchanged. US$0.00156 remains reserved; no new provider usage was generated by model calls. See NETWORK_DIAGNOSTIC_REPORT.md and reports/network_diagnostics_20261117/.

Network prerequisites are currently suitable for considering a new minimal test in a network-authorized execution context. It is not a real GPT-4o success, Key/billing validation or permission to restart. Old stop markers remain; a separately approved new attempt, current pricing and budget review are still required. Diagnosis ends here with no authenticated retest.

---

# OpenRouter Provider Development — 2026-11-18 (Asia/Hong_Kong)

Authorization: development/configuration/free Mock only. No real Key inspection, authenticated account request, inference or paid call. No .env content was read or changed by tools/tests; tests disable dotenv and force mock/false. Public documentation/model metadata was retrieved without credentials, which is not a model/account test.

Implemented an isolated OpenRouter SDK adapter plus provider factory/config, provider-bound conversation-store wrapper, Credits confirmation gate and provider cost breakdown. Kept original api_client.py/budget.py/baseline.py/chat.py/schema and frozen original experiments intact so prior evidence and tests stay reviewable. main.py/chat_routes.py now select the explicit factory; old Baseline/Chat prompt separation is unchanged. Frontend badge reports the selected provider; original Baseline page/JS/CSS are untouched. .env.example contains blank OpenRouter Key and safe default flags, never an actual secret. No dependency installation was needed.

Provider: openrouter; fixed URL https://openrouter.ai/api/v1; fixed snapshot openai/gpt-4o-2024-11-20. Official public endpoint metadata shows OpenAI upstream and max_tokens support. Requests pin only/order openai, disable fallback, require supported parameters and cap routing token prices; SDK retries=0, connect 5s/read-write-pool 20s, TLS on, redirects off. Unknown provider/model/upstream or cost anomaly is not retried/corrected/fallen back; raw evidence is retained and anomalies block future OpenRouter requests.

Baseline uses the identical existing Prompt/hash/profile/temperature/2000 output cap/JSON format. Adapter mapping max_completion_tokens -> max_tokens is explicit and logged. Store=false remains a request, not a guarantee about Gateway retention. Original alias vs explicit snapshot and Gateway/upstream semantics require a separate experiment track; provider_configs/openrouter.json is a candidate config, not a replacement frozen experiment or generated official result. No RAG/Enhanced logic was added.

Credits handling follows official privilege restrictions: /credits requires management Key, so the application does not ask for one. A fresh, owner-confirmed Dashboard balance is required locally, followed by an authenticated normal-Key /key limit check only after future approval. The confirmation is not an API-verified account balance. No confirmation or account data was invented in the real project. Missing/expired/insufficient confirmation, Key limit failure or account API error stops before inference. Mock fixtures check these paths without credentials/network.

Logs distinguish provider/model/upstream/settings/response/Usage, actual provider-reported credit cost and token-rate estimate. Cost control uses one shared US$5 ledger; actual and estimated values for the same run are not counted twice. Original OpenAI unknown US$0.00156 reservation/ledger bytes remain unchanged. OpenRouter real calls=0, new real cost/reserve=0.

During Mock development, found and fixed the official SDK custom-GET parser requirement for typed dict[str, object] rather than bare dict. Tests then passed without changing or suppressing any prior test. Added 31 OpenRouter cases; final **193 Python tests PASS**, **8 unittest subtests PASS**, **8 frontend state assertions PASS**, **19 A acceptance checks + 25 A regressions PASS**. Only existing deprecation warnings remain. app.js syntax and pip check PASS. No new browser test or actual OpenRouter account/model test was executed.

Files: new backend/providers.py, openrouter_client.py, provider_client.py, provider_sessions.py, provider_credits.py, provider_costs.py; new provider_configs/openrouter.json, tests/test_openrouter.py and OPENROUTER_INTEGRATION_REPORT.md. Modified main.py, chat_routes.py, cost_report.py, frontend/app.js, .env.example, README_B.md and this log. Evidence in reports/openrouter_integration_20261118/.

Status: software and Mock integration ready; real Key configuration, available Credits, actual upstream/parameter handling and live connectivity are unverified. A 128-input/16-output estimate is ~$0.00048; a 368-conservative-input/64-output zero-retry probe reserves $0.00156 at today's model rates. No paid request authorized by this change. Stop and await a separate first-call approval; do not run formal P1/P2/P3, real four-turn chat, or RAG.

## 2026-11-18 — Poe Provider: free integration and regression

Read-only inspection covered three relevant COMP4431 GarmentChatbot source files without opening its .env or changing its code. Reused the OpenAI SDK/Poe URL connection pattern while retaining DSAI4207's Chat Completions, fixed Baseline, conversation/portfolio and sanitized-error architecture.

Added the Poe Client, independent Points/shared USD guards, candidate poe-gpt4o-v1 conditions and51 compatibility/security tests. Extended the factory, provider metadata, cost report and UI badge. Only safe Poe Mock and false paid/Usage flags were configured locally; no credentials were migrated.

Free checks:244 tests,8 subtests,8 frontend assertions and A19 checks/25 tests. Original freeze, Prompt SHA, database, profiles, OpenAI US$0.00156 unknown reserve and inspected COMP4431 hashes remained unchanged. Public Poe catalog pricing=null; Points rates were unverified. No Key/account/model validation, formal Baseline, real chat or RAG. Other providers' live attempts were paused. See POE_INTEGRATION_REPORT.md and reports/poe_integration_20261118/.

## 2026-11-18 — Read-only Poe balance preparation awaiting separate approval

Checked the official current_balance endpoint/fields and added backend/poe_balance.py without a model endpoint. Preparation is offline; querying requires explicit approval for one fixed GET, no retries/redirects, permanent replay-prevention intent and sanitized account/error fields. No query was executed at this stage.

The local .env was0600 but POE_API_KEY had no configured value; no COMP4431 credential was reused.258 tests/8 subtests passed, including14 new free fixtures. Frozen file and ledger hashes remained unchanged. Available Points and minimum-model Points remained unknown. See experiments/acceptance/poe_balance_preparation_20261118/report.md. The next step was secure Key configuration and one read-only approval; models still needed separate authorization.

## 2026-11-18 — Authorized full Poe acceptance stopped after one real response

Complete-round approval removed stage-by-stage confirmation. One balance GET returnedHTTP200/960,969 Points, giving a96,096 round cap. The catalog listed gpt-4o with pricing=null. Read-only browser-skill Rates UI supplied Poe's own input75/output300 Points per1k tokens and USD2.25/9 per million. A twofold margin reserved at most38,400 Points/USD1.152 for eight calls.

Added a one-shot controller and3 synthetic end-to-end tests. Only one model request and one billing GET were sent. Returned gpt-4o, Response ID chatcmpl-7a4cefeb35ee586e420643d7,19/10 tokens. A Markdown fence and absence of an exact history query_id match stopped the round. No retry, fallback, real chat, formal Baseline or RAG. Actual billing remained unknown; nominal estimates were not charges. New4800-Point/US$0.144 liability was retained alongside the unchanged OpenAI0.00156 entry.

261 tests,8 subtests,8 frontend assertions and A19/25 passed. Historic ledger tests compared the complete original-entry projection, permitting authorized new spending without changing old hashes, Prompt or freeze. Safe defaults and the halt marker were retained. See POE_BASELINE_ACCEPTANCE_REPORT.md and run poe_full_20261117T180458Z_74c0754a. B could not close at that stage.

## 2026-11-18 — Poe v2 fixes and all seven remaining real calls completed

Under new approval, added a single-JSON-fence parser and PoeBaseline/PoeChatService while preserving the original core/Prompt. Raw-format, unwrap and schema statuses are separate; Raw Format Violation does not alter numbers or trigger generation. PoeClientV2 checks pre/post balance/history and corroborates unique new API row, model, time, key name, tokens and account delta. Unknown charges retain reserves and can continue within the total conservative limit. Factory/routes/model-info now use v2; the old adapter remains for historical reproduction.

Run poe_continuation_v2_20261117T182126Z_9c4e5cda: all seven model calls succeeded, with14 balance and14 history GETs, zero retries/fallbacks. All four P1 checks passed; the first portfolio already held40% cash, and turn3 confirmed that target with a complete portfolio. All three Baselines passed schema/constraints while recording fence violations. Immutable raw/formal artifacts and an eight-response hash index were created.

Confirmed799 Points/US$0.024; last balance960165. Old Poe4800 Points/US$0.144 and OpenAI US$0.00156 entries remained unchanged. Poe confirmed+reserved5599<96096; USD charged+reserved0.16956<5.278 tests,8 subtests,8 frontend assertions and A19/25 passed. Mock/paidfalse/Usagefalse/0600 were restored, with no RAG. The final report concludes B's functionality/experiments can close; earlier cost reconciliation remains pending.
