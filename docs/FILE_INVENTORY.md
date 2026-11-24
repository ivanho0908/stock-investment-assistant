# File inventory

Paths are relative to the project root. **Runtime** identifies application dependencies. **Frozen** identifies files retained for byte-level reproducibility. **Evidence** identifies historical records that stay at their recorded paths. Generated evidence may still be essential to reproducing an experiment.

| Current path | Purpose and owner | Status and final location |
|---|---|---|
| `README.md` | Shared project homepage and startup instructions | Current documentation at root |
| `README_A_W8W9.md`, `HANDOFF.md`, `STOCK_SELECTION.md` | Person A original README, delivery notes and stock rationale | Historical documentation at root. Original README moved byte-for-byte from `README.md` so its relative links still resolve |
| `README_B.md`, `DEVELOPMENT_LOG.md` | Person B setup history and chronological decisions | Evidence at root, indexed under development history |
| `BASELINE_ACCEPTANCE_REPORT.md`, `POE_BASELINE_ACCEPTANCE_REPORT.md` | Earlier OpenAI and final Poe acceptance | Evidence at root. The final Poe report matches its run copy exactly |
| `NETWORK_DIAGNOSTIC_REPORT.md`, `OPENROUTER_INTEGRATION_REPORT.md`, `POE_INTEGRATION_REPORT.md` | Person B connectivity and provider history | Evidence at root |
| `historical_prices.csv`, `stocks.db` | Person A original OHLCV snapshot and read-only analysis source | Frozen at root. Referenced by data checks, paths and RAG hashes |
| `experiment_config.json`, `experiment_lock.json`, `profiles.json` | Person A universe, dates and fictional investors, shared with B | Frozen runtime inputs at root |
| `scripts/data_pipeline.py`, `scripts/database.py`, `scripts/validation.py` | Historical data download/rebuild, read-only queries and validation | Run commands with `python -m scripts.<module>` from the root |
| `scripts/verify_delivery.py`, `tests/test_project.py` | Historical data acceptance checks and regression tests | Archived originals for all five moved files are in `localization/original_root_scripts.zip` |
| `data_quality_report.json`, `self_check_report.json`, `SHA256SUMS.txt` | Person A provenance, acceptance and original checksum receipt | Evidence at root |
| `baseline_manifest.json`, `provider_configs/` | Person B original Baseline settings and provider variants | Frozen settings at existing paths. Poe v2 is the formal run condition |
| `requirements.txt`, `requirements-lock.txt` | Person A dependencies | Runtime/test setup at root |
| `requirements_B.txt`, `requirements_B-lock.txt` | Shared app and test dependencies | Runtime/test setup at root. Use the B lock for the app |
| `.env.example`, `.gitignore` | Shared configuration template and exclusions | Runtime setup at root. Real environment files stay local |
| `backend/main.py`, `chat_routes.py`, `settings.py`, `schemas.py`, `chat_schemas.py` | Person B FastAPI entry, routes, settings and data contracts | Runtime in backend |
| `backend/baseline.py`, `poe_services.py`, `poe_parsing.py` | Fixed Baseline, Poe-aware services and parser | Runtime with frozen experimental behavior |
| `backend/chat.py`, `chat_mock.py`, `conversations.py`, `provider_sessions.py` | Person B chat, Mock replies and isolated session storage | Runtime in backend |
| `backend/provider_client.py`, `providers.py`, `api_client.py`, `openrouter_client.py`, `poe_client_v2.py` | Active provider factory, catalog and adapters | Runtime in backend |
| `backend/poe_client.py`, `poe_acceptance.py`, `poe_continue.py`, `poe_balance.py`, `final_acceptance.py`, `approved_acceptance.py` | Person B legacy client, verification and one-shot acceptance controllers | Preserve current paths for traceability and reproducibility |
| `backend/budget.py`, `poe_budget.py`, `poe_accounting.py`, `cost_report.py`, `provider_costs.py`, `provider_credits.py` | Person B budget, attribution and reporting | Runtime and audit support in backend |
| `frontend/index.html`, `app.js`, `style.css`, `portfolio.js` | Person B chat and portfolio preview | Runtime in frontend |
| `frontend/baseline.html`, `baseline.js`, `baseline.css` | Person B independent Baseline UI | Runtime and historical UI evidence in frontend |
| `rag/historical_stats.py`, `prepare_records.py`, `stock_records.json`, `stock_records_manifest.json` | Person A statistics, generation and provenance | Frozen RAG methods and generated research inputs |
| `rag/retriever.py`, `evidence_formatter.py`, `verify_delivery.py`, `README_RAG.md`, `PERSON_A_HANDOFF.md` | Person A lexical retrieval, evidence, offline verification and B interface | Public RAG interface and handoff at existing paths |
| `experiments/baseline/` | Fixed Prompt, SHA and configuration | Frozen at existing paths |
| `experiments/acceptance/` | Intents, staged records, raw responses, official P1–P3 JSON, pricing and manifests | Evidence at existing paths. Different run directories are distinct records |
| `tests/` | Shared API, provider, chat, budget, integrity, RAG and frontend regression suites | Keep existing test paths. `test_rag_*.py` belongs to A. `test_portfolio_state.cjs` checks frontend state |
| `scripts/diagnose_network.py` | Person B unauthenticated diagnostics | Historical operational tool in scripts |
| `logs/` | Generated sessions and audits, original USD and Poe Points ledgers, provider-account approvals | Local evidence. Preserve existing names, bytes and access restrictions |
| `reports/` | Generated A/B acceptance, screenshots, localization, RAG and cleanup evidence | Keep original locations. Repeated filenames describe different runs |
| `localization/` | Archived original documents, English manifest and provenance check | Keep original hashes and archives |
| `.venv/`, `.python/`, `__pycache__/`, `.pytest_cache/`, `.DS_Store` | Local installation, caches and Finder metadata | Generated local files. Runtime can reuse the installed environment. Caches and Finder metadata are outside the handoff |

The [history index](development/HISTORY.md) gives each legacy guide its place. The [experiment index](experiments/EXPERIMENT_INDEX.md) identifies the formal artifact set. The [pre-cleanup inventory](../reports/project_cleanup/before.json) enumerates 342 files with hashes. The local checkpoint omits environment files, installed dependencies and generated caches, and includes historical logs. Keep it local.
