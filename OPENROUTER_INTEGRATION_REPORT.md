# OpenRouter GPT-4o Provider — Development and Mock Acceptance

Date: 2026-11-18 (Asia/Hong_Kong)

**Status: provider integration and free Mock verification complete. No real account check, real Key inspection, authenticated OpenRouter request, paid call, formal Baseline generation or real chat was performed.**

## Implementation and files

New modules:

- `backend/providers.py`: explicit openai/openrouter selection, fixed model/base URL, routing and dated price snapshot.
- `backend/openrouter_client.py`: official OpenAI SDK adapter, Mock/live gates, zero retries, credit preflight, shared US$5 guard, raw response/usage/provider/cost audit and anomaly stop.
- `backend/provider_client.py`: provider-aware factory and independent Baseline CLI; legacy frozen CLI stays intact.
- `backend/provider_sessions.py`: binds conversation context to Provider/model/mode and refuses silent cross-provider history reuse.
- `backend/provider_credits.py`: fresh owner dashboard balance confirmation, without requiring a management Key in the application.
- `backend/provider_costs.py`: separates reported costs, token estimates and unknown reserves by Provider, with a project total.
- `provider_configs/openrouter.json`: separate candidate configuration, Prompt hash and original-source references; not official results or a replacement experiment freeze.
- `tests/test_openrouter.py`: free SDK/credit/endpoint/budget/session/error/secret tests.

Modified: `backend/main.py`, `backend/chat_routes.py` (factory wiring); `backend/cost_report.py` (provider breakdown); `frontend/app.js` (Provider badge); `.env.example` (blank OpenRouter configuration); README_B and DEVELOPMENT_LOG.

Unchanged: Person A files/data/stocks.db/profiles/config/lock; original `backend/api_client.py`, `budget.py`, `baseline.py`, `chat.py`, schemas and fixed Prompt/manifest; existing test files; original Baseline JS/CSS/page; original experimental artifacts and budget ledger. Original Prompt SHA-256 remains:

`97673b42cce089e8e364a925711a245f44d54e0620d8baff036b230be39d41f5`

## Provider contract and research differences

OpenRouter is explicitly selected with `LLM_PROVIDER=openrouter`; OpenAI remains the default. Unknown provider values cause an error, not fallback. Both API paths use the same factory, while Baseline and Chat continue to use different Prompts and contexts. Existing sessions cannot cross Provider, model or Mock/live mode; start a new conversation after switching.

| Item | Original OpenAI | OpenRouter candidate |
|---|---|---|
| API Base URL | https://api.openai.com/v1 | https://openrouter.ai/api/v1 |
| Requested model | gpt-4o alias | openai/gpt-4o-2024-11-20 |
| Prompt / fixed Profile values | Original | Identical original inputs |
| Temperature | 0 | 0 |
| Output cap | max_completion_tokens=2000 | max_tokens=2000, explicit adapter mapping |
| Output format | json_object | json_object |
| store request | false | false requested; gateway retention is a separate policy |
| Retries on provider-aware path | 0 | 0 |
| Upstream | Direct OpenAI | Requested only/order `openai`, fallbacks disabled |

The endpoint's public metadata lists `max_tokens`, temperature and response_format. The adapter maps the output-cap name explicitly, retains its numeric value and logs the full actual request settings. This is a new gateway/model-snapshot track and must not be pooled with the original gpt-4o alias as though nothing changed. The original settings/Prompt are not rewritten.

Routing sets `only=["openai"]`, `order=["openai"]`, `allow_fallbacks=false`, `require_parameters=true`, and a prompt/completion price filter. Public endpoint metadata currently exposes an OpenAI endpoint. This pins the requested provider family, not cryptographically identical hardware/region/weights. Response `provider`, requested/returned model, fingerprint where present and raw response are retained. Unknown upstream is recorded as unknown, not invented. An unexpected returned model/upstream or billing anomaly is archived and stops future OpenRouter calls; there is no fallback or regeneration.

For a later Enhanced comparison, freeze a separate OpenRouter experiment version with the same snapshot, route, parameters and Prompt provenance. Do not overwrite `experiments/baseline/` or reuse the stopped OpenAI acceptance controller for OpenRouter. No Enhanced/RAG work was added.

## Security and Credits

The development/tests never load the real .env: `PYTHON_DOTENV_DISABLED=1`, mock mode, paid flag false. Fixtures have temporary synthetic credentials and MockTransport. No real Key was inspected or printed. Existing .env was not rewritten.

Live initialization requires the explicit paid flag, today's reviewed pricing and `OPENROUTER_API_KEY` only. It never substitutes `OPENAI_API_KEY`. The Base URL is fixed; TLS verification remains on and redirects are disabled. Error records omit headers, raw exception messages and raw account responses.

Credits require special care: the official `/credits` endpoint requires a management Key. This application does not request management credentials. Instead, before a separately approved real test the owner must personally confirm available credits in the OpenRouter account dashboard and save a one-hour local confirmation. Before inference the normal Key's `/key` limits/budgets are checked with zero retries. Missing/stale/insufficient confirmation, insufficient Key limits, malformed results or API errors stop before inference.

The dashboard confirmation is **owner-attested**, not an API-verified account balance. Other applications may consume credits meanwhile. It must be rechecked just before real acceptance. No available Credits or actual model entitlement is claimed in this report.

## Budget and cost provenance

Every live Provider uses the same existing audit directory and project US$5 BudgetGuard. Each OpenRouter reservation includes its Provider/pricing tag; the original OpenAI reservation is untouched. The log stores separately:

- Provider, Base URL, requested/returned model, upstream provider if supplied.
- Full generation/routing settings, UTC time and response ID.
- Prompt/raw response and parsed assessment; no output correction.
- Prompt/completion usage, `actual_cost_usd` from OpenRouter `usage.cost` if present, and a separately labelled token-rate estimate.

Provider-reported credit cost is not a bank invoice. Actual and estimated amounts for the same response are never added together for spend control. Missing Usage/cost retains an unknown reserve; a missing actual-cost field is not treated as confirmed free.

Current local state: OpenAI has one prior unknown-outcome attempt with **US$0.00156 reserved**, not confirmed charged. OpenRouter has zero real runs and zero new cost/reserve. Project charged-or-reserved total remains US$0.00156, cumulative limit US$5. The old ledger file hash remains unchanged.

Official model rates checked on 2026-11-18: input US$2.50 and output US$10 per million text tokens. A hypothetical minimum connection probe of approximately 128 input/16 output tokens would be about **US$0.00048**. For the fixed minimal JSON probe with 368 conservative input tokens and a 64-token output cap, the guard reserves **US$0.00156** with zero retries. This is a planned probe estimate, not the ordinary UI's 2000-token output ceiling, not a charge, and not authorization. Credit-purchase fees/other account activity are outside this token estimate.

## Free test results

- **193 Python tests passed**, including every prior A/B/chat/diagnostic test plus 31 new OpenRouter cases; 8 unittest subtests also passed.
- **19 A acceptance checks + 25 regression tests passed**, 6,290 unchanged historical rows.
- **8 frontend state assertions passed**; updated app.js syntax passed.
- `pip check`: no broken requirements. No dependencies were added.
- Tested Mock initialization/config, snapshot/routing payload, credits/key-limit failure gates, multi-turn cash/risk responses, Baseline API contract/isolation, global budget including old reserves, zero retries, malformed output retention, cross-provider/mode history rejection and safe error logs.
- Account/query/model tests used MockTransport only. There was no new browser test and no live OpenRouter verification.

Evidence: `reports/openrouter_integration_20261118/` and `provider_configs/openrouter.json`.

## Safe configuration and stop

Keep the existing OpenAI Key unchanged. Add OpenRouter's normal API Key in the local .env editor, never in chat, Git or a shell command. Use:

```dotenv
LLM_PROVIDER=openrouter
LLM_MODE=mock
ALLOW_PAID_API_CALLS=false
OPENROUTER_API_KEY=
```

Fill the blank only locally and keep .env permissions 0600. Restart the service to load new routing; choose New conversation. `/recommend` and `/baseline.html` remain available. For the new provider-aware standalone Baseline, use `python -m backend.provider_client --profile P1` with **mock/false** settings; the legacy `python -m backend.baseline` remains tied to the original OpenAI workflow.

Only after personally checking the account dashboard, a future owner may record the confirmed available amount locally with `python -m backend.provider_client --confirm-credits-usd <confirmed-amount>`. That command makes no network call and does not authorize inference. Do not manufacture a balance merely to pass the gate.

After a separate explicit approval, recheck current prices/remaining budget, confirm Credits, and plan a single minimal live request with zero retries. Never enable live/paid flags just to inspect this development result. OpenRouter live connectivity, Key validity, account credits and parameter handling still need that acceptance.

**Development is complete; stopped before authenticated account checks or paid calls.**

## Official references

- [OpenAI SDK integration](https://openrouter.ai/docs/guides/community/openai-sdk)
- [Exact-model endpoint/pricing metadata](https://openrouter.ai/api/v1/models/openai/gpt-4o-2024-11-20/endpoints)
- [Provider routing](https://openrouter.ai/docs/guides/routing/provider-selection)
- [Key credit/budget limits](https://openrouter.ai/docs/api_reference/limits)
- [Credits endpoint privileges](https://openrouter.ai/docs/api/api-reference/credits/get-remaining-credits)
- [Usage/cost accounting](https://openrouter.ai/docs/cookbook/administration/usage-accounting)
