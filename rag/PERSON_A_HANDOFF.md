# Person A → Person B: Week 10–11 Handoff

**Status: Person A Scheme B complete; B Enhanced integration has not begun.**

The deliverable adds offline data preparation, five stock records, descriptive statistics, keyword retrieval, evidence formatting and tests. It changes no backend/frontend, fixed Prompt, investor profile, original dataset, official Baseline result or cost ledger. It requires no Key or paid resources.

## Exact integration steps

1. Run from the existing repository root in its Python 3.12 virtual environment.
2. Verify the delivery: `.venv/bin/python -m rag.verify_delivery --run-tests`.
3. Import only the RAG public functions; keep the frozen Baseline independent.
4. For a structured experiment using all five stocks, pass the explicit frozen ticker list with an empty query and top_k=5. This avoids depending on incidental generic keywords.
5. Format the returned records as bounded evidence. Pass that string as data in a **new** Enhanced workflow; this handoff does not supply or execute an Enhanced Prompt.
6. Log the selected record IDs/order/scores, matched keywords, cutoff, source hash, RAG version, evidence text/hash and truncation behavior. Preserve the original raw model response and generation/provider metadata separately.
7. Keep Poe `gpt-4o` and the existing formal v2 generation/parsing/accounting conditions consistent for comparisons. New prompts, retrieval rules, evidence budgets or model changes must receive explicit experiment identities. Existing Baseline raw outputs must never be regenerated or overwritten.

Runnable examples:

```python
from rag import ALLOWED_TICKERS
from rag.retriever import retrieve_stock_records
from rag.evidence_formatter import format_retrieved_evidence

one = retrieve_stock_records("Microsoft")
two = retrieve_stock_records("Compare Apple and Tesla")
banking = retrieve_stock_records("Banking stocks")
unknown = retrieve_stock_records("unicorn origami")  # []
all_five = retrieve_stock_records("", tickers=list(ALLOWED_TICKERS), top_k=5)
evidence = format_retrieved_evidence(all_five, max_chars=12000)

assert [r["ticker"] for r in one] == ["MSFT"]
assert [r["ticker"] for r in two] == ["TSLA", "AAPL"]
assert [r["ticker"] for r in banking] == ["JPM"]
assert unknown == []
assert [r["ticker"] for r in all_five] == list(ALLOWED_TICKERS)
assert len(evidence) <= 12000
```

No API invocation belongs in this script. Do not import acceptance controllers or enable live mode to test retrieval.

## Data you receive

- Five records: MSFT/Microsoft, AMZN/Amazon, JPM/JPMorgan Chase, TSLA/Tesla, AAPL/Apple.
- Calendar history 2020-01-01–2024-12-31; actual sessions 2020-01-02–2024-12-31, 1,258 prices per stock; source CSV contains 6,290 rows, USD.
- Frozen Yahoo-reported daily OHLCV: auto_adjust=False; may include split normalization/later corrections, not total return or an original point-in-time vintage.
- One-/three-year/full price returns use starts 2024-01-02 / 2021-12-31 / 2020-01-02 and end 2024-12-31. Volatility, drawdown and Low/High range use the full historical window.
- Daily simple returns; sample std ddof=1; 252-session annualization. Return and volatility values are fractions in JSON; multiply by 100 for percentage display. Max drawdown is negative/zero.
- Source CSV/config hashes, actual start/end/extrema dates, counts and methodology are supplied. Company/business labels are selection/index metadata, not dated investment evidence. No external facts were fetched.

For every output field and detailed ranking/error behavior, see `README_RAG.md` sections “Every field” and “Ranking, filters and edge cases”. Scores are lexical, not investment confidence. Unknown queries return `[]`; invalid filters/top_k raise explicitly. A conflict between explicit query tickers and a filter uses their intersection, never searches outside the filter. Empty query plus explicit filter is the documented full-universe mode.

`content` is ready to read; `historical_statistics` is ready for structured inspection. The formatter already provides citation IDs, cutoff, source/provider/file/SHA and complete summaries. B does not need to reconstruct prices or returns. For this snapshot all five formatted records use **6,178 characters**. Characters are not tokens; B must retain its own Token Usage bounds. Do not silently proceed with a truncated evidence set in a controlled five-stock comparison.

## Acceptance checklist

- [ ] `.venv/bin/python -m rag.prepare_records` regenerates the same record bytes/hash from the unchanged snapshot.
- [ ] `.venv/bin/python -m rag.verify_delivery --run-tests` passes: 390 tests + 8 subtests; A 19 checks + 25 regressions; 8 frontend assertions; JS syntax and pip check.
- [ ] `reports/rag_person_a_20261118/verification_report.json` reports PASS, 5 records, unchanged protected hashes and no forbidden access events.
- [ ] The five runnable examples above produce exactly the documented ticker lists.
- [ ] Every result has a stable record_id, cutoff, source hash and matched keywords; no unsupported ticker or future date is present.
- [ ] Full-universe evidence includes five complete source/date-attributed blocks, with no truncation at max_chars=12000.
- [ ] Original A snapshots, profiles/config, three official Baseline responses, Prompt/SHA and cost/usage ledgers remain byte-identical to `protected_before.json`.
- [ ] B integration gets a new workflow/version and logs evidence; original `/recommend`, Baseline and session behavior remain unchanged until separately authorized integration work.

All checklist implementation-side items were verified by Person A; the final item is **B's future integration requirement**, not a claim that integration is complete. Re-running at a later project stage after legitimately changing protected artifacts may fail the fixed handoff snapshot comparison; retain this report and create a separate reviewed integrity baseline rather than overwriting its historical hashes.

## Actual test evidence

| Stage | Result |
|---|---|
| Initial existing Python suite | 278 passed, 8 subtests passed |
| Initial A verification | 19 acceptance checks, 25 regressions passed |
| New RAG suite | 112 passed |
| Final all Python suite | 390 passed, 8 subtests passed, 0 failures |
| Final A verification | 19 acceptance checks, 25 regressions passed |
| Frontend | 8 state assertions and JS syntax passed; no frontend change |
| Integrity | 169 existing files unchanged, original freeze/hash checks passed |
| Networking/credentials | Zero external/model/authenticated requests; real credential file blocked and untouched |

Raw execution outputs are preserved in `reports/rag_person_a_20261118/`. The final pytest log has 7 dependency deprecation warnings; existing tests were not deleted/edited and dependencies were not changed.

## Remaining work and qualifications

**Person A:** none within the approved Scheme B scope.

**Person B / later stages:** Enhanced Prompt design, controlled evidence placement, FastAPI/chat integration if authorized, new workflow/logging, model/paid acceptance under separate approval, optional answer validation/correction policy, comparison rubric and later holdout evaluation. This delivery performs none of those actions.

Do not treat the descriptive statistics as predictions, historical labels as independently dated facts, or this five-stock universe as a representative diversified market. The frozen Yahoo snapshot may be retrospectively normalized; model pretraining may include later events. No retrieved holdout price/return/news enters the knowledge base, but those broader research limitations remain.
