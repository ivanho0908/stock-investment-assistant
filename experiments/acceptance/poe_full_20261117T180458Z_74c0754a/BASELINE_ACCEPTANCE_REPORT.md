# Person B Real Poe API Acceptance Report — 2026-11-18

**Historical conclusion: the real Poe model responded successfully, but acceptance stopped and Person B Week8–9 could not yet close.**

The owner authorized one balance query and up to eight generations without per-stage confirmation. Actual requests were one balance GET, one public catalog GET, one minimum-model POST and one billing-history GET. No retry, fallback, provider change or subsequent model request occurred. Missing staged approval was not the reason for stopping.

## Balance and official pricing evidence

- current_balance HTTP200:960,969 Points;10% integer cap96,096.
- Public models HTTP200 listed gpt-4o/Chat Completions with pricing=null, not evidence of free use.
- Read-only browser-skill opened the [official Rates UI](https://poe.com/gpt-4o/api), showing subscription and the same balance. Input75/output300 Points per1k tokens; Poe's own USD prices2.25/9 per million. No other provider's prices or Points/USD conversion were used.
- The page documented backing gpt-4o-2024-11-20; a returned alias did not attest an immutable snapshot.
- Planned conservative bound:24,000 input/2,000 output plus twofold margin,4800 Points/US$0.144 per request; eight requests at most38,400 Points/US$1.152, within available limits. The actual minimum probe still used outputcap64; formal cap2000 was unchanged.

## First real response

| Field | Actual result |
|---|---|
| Provider | Poe |
| Requested/returned model | gpt-4o / gpt-4o |
| Response ID | chatcmpl-7a4cefeb35ee586e420643d7 |
| Input/output/total tokens | 19 / 10 / 29 |
| Model response latency including local preflight | 4.1396 seconds |
| Total including billing check | 4.5915 seconds |
| Finish reason | stop |
| Upstream/backing snapshot | Not supplied/not verified |
| SDK retries/fallback | 0 / 0 |

The original answer was retained without removing its fence or rewriting content:

````text
```json
{"status":"ok"}
```
````

The probe required plain JSON, but the answer wrapped it in Markdown. This was a format-contract violation, not a connection failure, and could not be silently repaired and claimed as original acceptance success.

The direct budget blocker was the [Usage API](https://creator.poe.com/docs/resources/usage-api) history's lack of an exact query_id match for the completion ID. Different ID namespaces, reporting delay or an off-page item were possible but not established. The nearest time/same model/account delta alone was not treated as confirmed cost. No additional polling, retries or second generation occurred.

Actual Points/USD remained **unknown**. At Poe's official rates, the nominal19/10-token estimate was4.425 Points/US$0.00013275, excluding unverified rounding/handling. It was not a charge record.

execution_result.json verified totals0 mean no exactly matched confirmed cost, **not free inference**. final_summary.json actual=null and unknown ledger reserves are authoritative.

## Chat and formal Baselines

The first complete acceptance failed under the then-current policy, so all remaining seven generations were skipped.

| Stage | Status |
|---|---|
| P1 four-turn real chat | Not run/not accepted |
| P1 Conservative, US$10,000 | No generated recommendation/allocation |
| P2 Balanced, US$25,000 | No generated recommendation/allocation |
| P3 Aggressive, US$50,000 | No generated recommendation/allocation |

No missing answers were fabricated, selected, repaired or resent. The sole real raw result is raw/connection.json; canonical audit logs/dc08f618-afaa-4e58-be62-349e4d20e4ee.json.

Experiment version: poe-gpt4o-v1:poe_full_20261117T180458Z_74c0754a. Original OpenAI/OpenRouter records were not replaced. Unsupported response_format/store handling remained disclosed; original Prompt retained; no RAG/chat context entered Baseline.

## Budget and safe shutdown

- Original OpenAI US$0.00156 unknown entry was unchanged.
- New Poe4800 Points/US$0.144 remained unknown liability, not confirmed billing, pending reliable reconciliation.
- Project charged/reservedUS$0.14556; local remainderUS$4.85444; capUS$5.
- Points reserve4800 was below96,096. No second balance query confirmed the post-generation account balance.
- Poe Mock/paidfalse/Usagefalse and0600 were restored; no credential was logged or uploaded.
- A halt marker prohibited replay. Formatting/accounting required review under a new instruction; no further authenticated/model requests were made in this round.

## Final free verification

- 261 Python tests/8 subtests passed;3 new controller tests were synthetic.
- 8 frontend state assertions and JS syntax passed.
- A19 checks/25 regressions passed;6290 source rows retained.
- Clean pip check;5 existing dependency warnings.
- Data, database, profiles, configuration, Poe candidate and fixed Prompt/hash remained unchanged.
- Only the authorized new unknown entry was added. Two historic full-ledger byte checks were changed to protect the original entry's complete projected hash, allowing legitimate additions without weakening old-entry protection or changing original evidence hashes.

Added backend/poe_acceptance.py, tests/test_poe_acceptance.py, tests/budget_integrity.py and independent evidence; updated two integrity tests, README_B.md, DEVELOPMENT_LOG.md and this report. No original Baseline/Chat Prompt, A code or experiment parameter changed.

## Closure assessment at that stage

**Not ready to close.** Key, Usage API and actual GPT-4o response were confirmed, but exact cost, output-format acceptance, four-turn chat and three Baselines remained incomplete. Offline tests could not replace that missing real evidence. This historical assessment was later superseded by the separately authorized v2 continuation.
