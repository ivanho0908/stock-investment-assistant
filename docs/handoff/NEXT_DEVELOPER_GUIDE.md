# Next developer guide

Start with the [homepage](../../README.md) and run the app in Mock mode. Then read the [architecture](../architecture/SYSTEM_ARCHITECTURE.md) and [experiment index](../experiments/EXPERIMENT_INDEX.md) to understand the distinction between the live historical Baseline, the interactive demo and the offline evidence layer.

## Completed work

| Phase | Delivered |
|---|---|
| Weeks 8–9 Person A | Frozen stock universe, profiles and dates, Yahoo OHLCV snapshot, SQLite, validation and original acceptance. [Original handoff](../../HANDOFF.md) |
| Weeks 8–9 Person B | Independent Baseline, FastAPI, multi-turn chat, portfolio preview, Mock and provider adapters, usage accounting and three formal Poe outputs. [Acceptance](../../POE_BASELINE_ACCEPTANCE_REPORT.md) |
| Weeks 10–11 Person A | Historical statistics, five records, keyword retriever, evidence formatter and offline tests. [Retrieval handoff](../../rag/PERSON_A_HANDOFF.md) |

## Existing interfaces

Run from the project root.

```python
from scripts.database import query_prices
from rag import ALLOWED_TICKERS
from rag.retriever import retrieve_stock_records
from rag.evidence_formatter import format_retrieved_evidence

prices = query_prices("AAPL", "2024-12-23", "2024-12-31")
apple = retrieve_stock_records("Apple")
all_five = retrieve_stock_records("", tickers=list(ALLOWED_TICKERS), top_k=5)
evidence = format_retrieved_evidence(all_five, max_chars=12000)
```

With the Mock server active on port 8001, the existing APIs can be exercised without a credential:

```python
import uuid
import httpx

with httpx.Client(base_url="http://127.0.0.1:8001") as client:
    baseline = client.post("/recommend", json={"profile_id": "P1"})
    baseline.raise_for_status()

    created = client.post("/api/sessions", json={"profile_id": "P1"})
    created.raise_for_status()
    session = created.json()
    answer = client.post("/api/chat", json={
        "session_id": session["session_id"],
        "request_id": str(uuid.uuid4()),
        "message": "Recommend a hypothetical portfolio.",
    })
    answer.raise_for_status()
    print(answer.json()["current_portfolio"])
```

History and deletion use GET and DELETE `/api/sessions/{session_id}`. The Baseline request is independent of those sessions.

## Person B work still pending

1. Define and version the Enhanced Prompt.
2. Call the existing retrieval and formatting functions from a new Enhanced service in `backend/`. Log record IDs, cutoff, evidence and its hash, retrieval policy and provider settings.
3. Add an independent request route and frontend entry point for Enhanced.
4. Build a result validation script that records format, schema, allowed tickers, percentages, budget and stock caps.
5. Specify a bounded self-loop with separate attempt records. Retain the first raw answer and every correction attempt.
6. Generate and preserve three Enhanced responses only after settings, evidence selection, validation and paid-run authorization are settled.

Keep Week 12 holdout evaluation separate. Match the formal Poe v2 model and generation settings when designing the comparison. Document any unverified model snapshot or new condition. Provider billing units differ. Poe Points and USD are separately accounted for, and reservations can remain open when charges cannot be attributed.

## Research safeguards and common mistakes

- Preserve the fixed Baseline outputs and their manifest. Never regenerate a formal result as a routine check.
- Keep the 2024-12-31 cutoff and the same five-stock universe. Never pass prices or events from the 2025-01-01 through 2025-03-31 holdout into retrieval or prompts.
- Keep chat context out of the fixed Baseline. Use Mock for functional verification and formal recorded responses for research.
- Historical data validation checks OHLCV quality. LLM output validation checks the returned portfolio and must run separately.
- Preserve raw text. Record JSON-fence unwrapping, parsing and any later correction independently.
- Treat returns and volatility as descriptive. Yahoo's series can be revised, and a later model can already know holdout events. See the [experiment limitations](../experiments/EXPERIMENT_INDEX.md).

## Offline acceptance checklist

- Run the guarded verifier using a fresh report path as shown on the [homepage](../../README.md). Check results for Python, A acceptance, RAG integrity, frontend assertions and JavaScript syntax.
- Start Mock, open the chat and Baseline pages and run the two API examples with fresh session IDs.
- Confirm that the three official Baseline files and the formal response hashes are intact.
- Confirm full-universe retrieval returns five records and the evidence block retains each citation and cutoff.
- Stop the local server after testing. Use the [cleanup validation record](../../reports/project_cleanup/REPORT.md) to compare the observed results.
