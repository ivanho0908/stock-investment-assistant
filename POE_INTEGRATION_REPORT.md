# Poe Provider Integration Report — 2026-11-18

## Completed scope

Added LLM_PROVIDER=poe using the existing OpenAI Python SDK, fixed https://api.poe.com/v1 and gpt-4o. Preserved OpenAI, OpenRouter, Mock, FastAPI, /recommend, /baseline.html, multi-turn chat and portfolio functionality. No dependencies, FashionCLIP, Qdrant, image search or RAG were added.

This historical development stage used only offline Mock tests and unauthenticated public documentation/catalog reads. No real Poe credential, balance/history request, model call, four-turn real chat or formal P1/P2/P3 was executed. Actual credits, permissions and connectivity were unverified. Mock success was not represented as real access.

## COMP4431 source inspection and reuse

Original project: `/Users/xrobe/Documents/ChatGPT/comp4431 chatbot/GarmentChatbot`.

- chatbot.py:47–51 initializes OpenAI(api_key=...,base_url=...) from POE_API/POE_URL and reads OPENAI_MODEL. It uses Responses API, response.output and response.output_text.
- src/query_attribute_extractor.py:28–32 uses the same connection pattern, defaulting to gpt-5-mini. It catches ValueError/TypeError/IndexError/OpenAI APIError, logging only exception types and preserving the semantic query.
- A main-path exception printer and SDK default retries were not copied.
- These inspected Clients did not implement token/USD/Points ledgers; no cost values or rates could be reused.

Only SDK/environment/text-response concepts were reused. DSAI4207 retained its own Chat Completions contract rather than importing garment tools, Prompts or data. COMP4431's .env was not opened/copied and its code was not run/modified. Three inspected source hashes were unchanged; see reports/poe_integration_20261118/comp4431_source_hashes.json.

## Model, parameters and research conditions

The [Poe GPT-4o page](https://poe.com/gpt-4o/api) documents gpt-4o-2024-11-20 as the backing model. This is a provider statement, not this stage's returned snapshot attestation. The gpt-4o bot can change upstream; no route pin or hardware/region/output equivalence with direct OpenAI/OpenRouter is assumed.

Candidate poe-gpt4o-v1 is defined in provider_configs/poe.json and poe.sha256. It was Mock-verified, not a replacement for the original formal freeze.

- Original Prompt/SHA retained: `97673b42cce089e8e364a925711a245f44d54e0620d8baff036b230be39d41f5`.
- temperature0, max_completion_tokens2000; a separate minimum probe can use64. stream=false, zero SDK retries and no fallback.
- [Poe compatibility documentation](https://creator.poe.com/docs/external-applications/openai-compatible-api) says response_format/store are ignored. They are omitted and disclosed in audits; JSON mode and store=false retention guarantees are not claimed.
- The original Prompt already requests JSON. Original validators retain invalid raw answers/issues without repair, resampling or additional Baseline instructions.
- Audits include provider/track/requested and returned model, documented backing model, returned backing/upstream if supplied, settings, time, response ID, usage, messages/raw response and Points/USD provenance/limitations.
- Sessions bind provider/model/mode; switching requires a new conversation. Baseline has two independent messages without chat history.
- Future formal Baseline/Enhanced comparisons must freeze the same Poe provider/model/generation conditions and separate Prompt hashes. Changed conditions need a new track; different providers cannot silently become the same control condition.

## Budget, credits and errors

- The shared US$5 guard and old OpenAI US$0.00156 unknown reserve remained, without treating a reserve as a charge. The original ledger bytes were unchanged during this stage.
- PoeBudget maintains independent logs/poe_points/ledger.json alongside the USD ledger. Points are not converted into dollars.
- Live mode requires separate paid/Usage approval and a current-day owner-reviewed logs/poe_account/authorization.json with input/output scope, conservative per-request Points/USD ceilings, project Points limit, source and access confirmation. The application does not invent it. A short-probe ceiling cannot authorize a larger Baseline/chat request.
- USD reservations are reviewed liability ceilings, not token prices or provider-enforced server caps. Missing reliable pricing/ceilings refuses generation; reported overages halt.
- Initial live order: one balance GET, one generation POST, one history GET, each with zero retries. None was executed here; future approval had to cover all three.
- [Usage API](https://creator.poe.com/docs/resources/usage-api) provides balance/history and cost_points/cost_usd. Balance must cover the reserve. Usage authentication alone does not prove model permission.
- The initial v1 policy accepted only a unique exact query_id/API-type/target-bot match. No documentation guaranteed completion/history ID equality. Missing/delayed/off-page matches preserved output/reserves and halted without guessing from time/account delta or polling. This historical policy was later replaced by v2.
- Confirmed independent cost_usd settles USD; cost_points settles Points. Missing costs/interruption retain unknown liability. Reports separate three providers and do not add actual and estimate twice.
- Connect timeout5 seconds; read/write/pool20; TLS verification enabled, redirectsfalse, max_retries0. Errors retain type/status/phase/errno/cause types, not exception text, headers, account names or complete account responses.

## Safe configuration

Only safe provider/flags were changed locally:

```dotenv
LLM_PROVIDER=poe
LLM_MODE=mock
ALLOW_PAID_API_CALLS=false
ALLOW_POE_USAGE_API_CALLS=false
```

Enter the independent POE_API_KEY in a local editor; do not copy COMP4431's POE_API or put credentials in commands/reports. The .env remains0600/gitignored, other provider credentials retained. The example has blank fields only. Restart and New conversation enable Poe Mock.

Do not enable live flags or run old OpenAI/OpenRouter controllers during this development stage. Future live testing needs new approval, verified pricing/credits/input-output ceilings and a separate Acceptance Run without overwriting old records.

## Minimum-test Points estimate at that stage

Public [model catalog](https://api.poe.com/v1/models) returned pricing=null for gpt-4o and no reliably extracted rate card was available. No numeric Points estimate could be established. OpenAI's US$0.00156 was not converted to Points, and no other Poe model's rate was substituted.

The proposed JSON probe had conservative input bound368/outputcap64. Given a verified fixed fee B and per-thousand input/output Points I/O, a bound would be ceil(B+0.368*I+0.064*O), with actual history reconciliation afterward. Rates/possible fixed fees were unverified, so the configuration remained null and live mode failed closed.

## Tests and integrity

Tests used PYTHON_DOTENV_DISABLED=1 and Mock/paidfalse, with temporary MockTransport account/model fixtures and no real credentials. See reports/poe_integration_20261118/summary.json and raw outputs.

- 244 Python tests and8 subtests passed, retaining193 existing cases and adding51 Poe compatibility/security/budget cases.
- 8 frontend portfolio assertions and app.js syntax passed; no new real-browser acceptance was claimed.
- A19 checks/25 regressions passed;6290 source price rows unchanged.
- Data, SQLite, profiles, configuration, Prompt/SHA, frozen B core, old ledger and inspected COMP4431 hashes were unchanged.
- Five existing dependency warnings, clean pip check and no new package.

## Files

Added: backend/poe_client.py, poe_budget.py, tests/test_poe.py, provider_configs/poe.json/poe.sha256, this report and reports/poe_integration_20261118/.

Updated: backend/providers.py, provider_client.py, provider_costs.py, cost_report.py, frontend/app.js, .env.example, four safe local flags, README_B.md and DEVELOPMENT_LOG.md.

Conclusion at this historical stage: software/Mock integration complete; actual model/account/Points/formal Baseline unverified. Real spend/Points consumption0; stopped before paid calls.
