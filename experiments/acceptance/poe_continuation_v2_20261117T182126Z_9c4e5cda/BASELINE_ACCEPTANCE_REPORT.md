# Person B Final Real API Acceptance — Poe v2 — 2026-11-18

**Conclusion: Person B Week8–9 can formally close.** New approval completed the remaining seven real Poe GPT-4o requests. Together with the earlier minimum connection, all eight raw responses were retained. Four P1 turns and three formal Baselines passed functional/schema/allocation checks. Raw-format violations remain recorded rather than hidden through regeneration or content correction.

This conclusion uses the owner-approved v2 parsing/accounting policy. It does not claim Poe JSON mode, universal raw-format compliance or settlement of the earlier unknown fee. The prior stop report/raw response remain historical evidence. English document localization is separately recorded in localization/manifest.json; scientific/raw JSON artifacts were not translated or changed.

## Experiment identity and immutable scientific records

- Provider Poe; requested/returned gpt-4o for all seven calls; retries0, no fallback or additional probe.
- Version poe-gpt4o-json-accounting-v2; run poe_continuation_v2_20261117T182126Z_9c4e5cda.
- Official documented backing model gpt-4o-2024-11-20 is not an API-attested snapshot or route/hardware guarantee; absent fields remain null/unverified.
- Original Prompt SHA `97673b42cce089e8e364a925711a245f44d54e0620d8baff036b230be39d41f5` retained. Profiles, prices, database, configuration and original Baseline/Chat core remained unchanged.
- temperature0/max_completion_tokens2000/streamfalse retained. Unsupported response_format/store are disclosed; no RAG/tools/holdout information/chat history entered Baseline.
- Exclusive stage intents/raw/formal files prevent overwrite or answer selection. eight_response_index.json lists paths/SHA for all eight original answers, referencing the earlier probe in its original location.
- experiment_version.json fixed parsing/accounting policy before execution; formal_experiment_manifest.json records Prompt/source/implementation/result hashes. provider_configs/poe_v2.json preserves conditions without replacing v1.
- Future Enhanced comparisons must use the same provider/bot/generation/parsing/accounting conditions and separate Prompt hashes. Provider/bot changes require a new experiment identity.

## Parsing changes

Separate Poe service adapters preserve the original core. Plain JSON parses directly. Only a single complete json Markdown fence is unwrapped; extra prose, multiple fences, duplicate keys and non-finite numbers are not repaired. The original schema/business checks still apply. No ticker, number or weight was changed.

Audits distinguish raw_format_compliant, parsed_after_unwrap, schema_valid, format_issues and constraint_issues. Raw text/SDK responses remain original. Chat format warnings are separate from portfolio validity: valid allocations may update; invalid ones cannot replace the current portfolio.

- Four chat answers:4/4 plain JSON,4/4 schema-valid, no allocation violations.
- Three Baselines:3/3 single json fences, raw_format_compliant=false, parsed_after_unwrap=true, schema_valid=true. All retain **Raw Format Violation**, with one generation per profile.
- The existing minimum response was reassessed offline as a valid model response with a parseable single fence. schema_valid=null because connection does not require a portfolio schema. No new probe or modification of its original raw response occurred.

## P1 four-turn real chat

| Turn | Input | Observed result |
|---|---|---|
| 1 | Recommend a hypothetical portfolio. | MSFT/AAPL/JPM US$2,000 each; cashUS$4,000, within US$10,000 budget/20% stock cap |
| 2 | Why Microsoft instead of Tesla? | Explained stability/low-risk preference; portfolio=null, current allocation retained |
| 3 | Keep 40% in cash. | Complete portfolio with40% cash target/US$4,000. Turn1 already held40%, so this confirmed the target rather than changing the amount |
| 4 | Explain the main risks. | Explained current MSFT/AAPL/JPM risks and cash inflation risk; portfolio=null, allocation retained |

Universe, stock caps, total budget, schema, cash request, updates/preservation and history checks all passed. Message counts were3/5/7/9. Baselines had two independent messages and session_id=null.

## Formal Baseline allocations (USD)

These are parsed model outputs, not manual reallocation or executed trades.

| Profile | Budget | Stock allocation | Cash | Stock cap | Validation |
|---|---:|---|---:|---:|---|
| P1 | US$10,000 | MSFT US$2,000 (20%); AAPL US$2,000 (20%); JPM US$2,000 (20%) | US$4,000 | 20% | PASS |
| P2 | US$25,000 | MSFT US$7,500 (30%); AAPL US$7,500 (30%); JPM US$5,000 (20%); AMZN US$2,500 (10%) | US$2,500 | 30% | PASS |
| P3 | US$50,000 | TSLA US$20,000 (40%); AAPL US$15,000 (30%); AMZN US$10,000 (20%) | US$5,000 | 40% | PASS |

All three used only allowed, nonduplicate tickers, respected each cap, matched amounts/percentages and balanced stocks+cash to the initial budget. Invested/cash shares: P1 60%/40%; P2 90%/10%; P3 90%/10%.

### P1 original model reasons

- **MSFT**: Microsoft is a stable, low-risk technology company with consistent revenue and strong market position.
- **AAPL**: Apple is a well-established company with a strong brand, diversified product portfolio, and steady growth.
- **JPM**: JPMorgan Chase is a leading financial institution with a strong balance sheet, suitable for low-risk investors.
### P2 original model reasons

- **MSFT**: Microsoft is a stable, diversified tech company with strong growth potential and lower volatility compared to other tech stocks.
- **AAPL**: Apple is a well-established company with consistent revenue growth, making it suitable for a medium-risk portfolio.
- **JPM**: JPMorgan Chase provides exposure to the financial sector, offering stability and dividends for diversification.
- **AMZN**: Amazon has strong growth potential in e-commerce and cloud computing, though it carries slightly higher risk.
### P3 original model reasons

- **TSLA**: High-growth potential in the EV market aligns with high-risk preference.
- **AAPL**: Strong fundamentals and consistent innovation provide a balance to the portfolio.
- **AMZN**: E-commerce and cloud computing leader with growth potential.

baselines/P1.json, P2.json and P3.json preserve full original text, purchase steps, parsed allocations, format/schema/constraint assessments, usage, timestamps, model/provider, independent query/response IDs and charges.

## Points and USD reconciliation

Each generation had a balance/history snapshot before and after. Confirmed attribution required a unique new API row, target bot, reasonable time window, consistency with the sole previously observed API Key name, exact input/output token breakdown and account delta equal to cost_points. Only a name fingerprint/evidence type is retained, not the label or credential. **Query ID equality with completion ID was not required**; all seven pairs differed.

Insufficient time/name/delta evidence yields Estimated/Unreconciled and retains conservative liability without automatically stopping all later requests. Real HTTP/API errors, model changes or ceiling violations still stop. Pricing came from the same-day [official Rates UI](https://poe.com/gpt-4o/api): input75/output300 Points per1k tokens and Poe-reported USD2.25/9 per million. No other provider price or fixed Points/USD conversion was used.

| Stage | Input tokens | Output tokens | Confirmed Points | Poe-reported USD | Response ID |
|---|---:|---:|---:|---:|---|
| P1_chat_1 | 448 | 230 | 103 | 0.0031 | chatcmpl-2cdbd9b5d9707162794cbb8a |
| P1_chat_2 | 715 | 100 | 84 | 0.0025 | chatcmpl-b18a3210b5484ad3167a887d |
| P1_chat_3 | 824 | 203 | 123 | 0.0037 | chatcmpl-f545d3f4e36216831548ea96 |
| P1_chat_4 | 860 | 273 | 147 | 0.0044 | chatcmpl-c742cfd7dfd9923e25a8106c |
| baseline_P1 | 202 | 309 | 109 | 0.0033 | chatcmpl-dd938b2149bc557b5a341ea4 |
| baseline_P2 | 202 | 360 | 124 | 0.0037 | chatcmpl-bf333ed1d0455c829fe104e6 |
| baseline_P3 | 202 | 310 | 109 | 0.0033 | chatcmpl-3c2b21f323cfc70a9fdbeb0c |
| **Total** | **3,453** | **1,785** | **799** | **0.0240** | Seven main model requests |

Seven model POSTs,14 balance GETs and14 history GETs succeeded, zero retries. Final balance960,165 minus start960,964 corresponds to799 consumed Points.

| Cost category | Points | USD | Accounting status |
|---|---:|---:|---|
| Seven current requests | 799 | 0.024 | Independently corroborated Poe Usage charges |
| Earlier Poe probe | 4,800 | 0.144 | Unknown reserve, unchanged; **not actual billing** |
| Old OpenAI failure | N/A | 0.00156 | Unknown reserve, unchanged; **not actual billing** |
| Combined Poe charge+reserve | 5,599 | No conversion | Below96,096, the integer10% cap on original960,969 |
| Project USD charged+reserved | N/A | 0.16956 | BelowUS$5; local remainderUS$4.83044 |

Account balance decreased804 from original960,969 to960,165. Current799 is confirmed; another5 was observed between rounds without enough independent attribution to settle the earlier probe. Its4800 reserve was **not** converted to a5-Point charge. Prior ledger entries remained identical.

## Final free verification and safe shutdown

- 278 Python tests/8 subtests passed, including17 new synthetic v2/controller tests without real credentials.
- 8 portfolio-state assertions and JS syntax passed.
- A19 acceptance checks/25 regressions passed;6290 historical rows retained. Clean pip check,5 existing dependency warnings.
- Old responses/hashes, Prompt/SHA, profiles, database and configuration remained unchanged at acceptance. Unwrapping changed no underlying values; schema failure never triggered generation.
- Poe Mock/ALLOW_PAID_API_CALLS=false/ALLOW_POE_USAGE_API_CALLS=false/0600 were restored. No Key was printed, logged or uploaded. No Week10–11 RAG was started during this acceptance round.

Added separate v2 parsing/services/accounting/client/continuation; active factory/routes/model-info use v2. The original v1 adapter/core/results remain for historical reproduction, not replay of locked runs.

**Closure scope:** real API, four-turn chat and three Baseline functional/experimental acceptance completed. Raw-format quality issues remain visible. The prior fee reconciliation remains pending, fully covered by its reserve, and the owner's v2 policy permits closure with that separate accounting item outstanding.
