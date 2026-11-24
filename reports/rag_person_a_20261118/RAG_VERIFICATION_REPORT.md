# Week 10–11 Person A RAG Verification Report

**Scheme B complete; Person B Enhanced integration has not started.** This historical stage added only RAG modules, four test files and handoff/evidence documents. It changed no pre-existing file, accessed no real .env/Key and sent no authenticated/model request; Points consumption0. Later English localization is separately recorded; original document bytes are archived without changing scientific evidence.

## Initial and final tests

| Check | Before implementation | Final |
|---|---:|---:|
| All Python tests | 278 passed | 390 passed |
| unittest subtests | 8 passed | 8 passed |
| New RAG tests | Not yet implemented | 112 passed |
| A acceptance/regression | 19/25 passed | 19/25 passed |
| Frontend state/JS syntax | Not separately rerun initially | 8 passed/PASS |
| pip check | No package installed | PASS, no new dependency |

Failures0. Final output contained7 occurrences of existing dependency deprecation types. Old tests were not deleted/modified. Raw evidence: initial_python_tests.txt, initial_person_A.txt, rag_tests.txt, final_python_tests.txt, final_person_A.txt, frontend_tests.txt and pip_check.txt.

## Calculated historical statistics, not forecasts

Source: unchanged historical_prices.csv, Yahoo Finance via yfinance,6290 rows/1258 per stock, actual2020-01-02 through2024-12-31. CSV SHA: e7ee71c316ff860a3035a097e27023ee89ffea2237a115385d1f219afee02c93.

One-year/three-year/full-window starts:2024-01-02/2021-12-31/2020-01-02, all ending2024-12-31. Return=P_end/P_start-1; first trading session on/after calendar boundary, no holiday imputation. Full-window volatility uses1257 daily simple returns, sample ddof1 times sqrt(252); drawdown uses full-window closes.

| Stock | 1-year price return | 3-year price return | Full-window return | Annualized volatility | Max drawdown | Latest Close USD |
|---|---:|---:|---:|---:|---:|---:|
| MSFT | 13.6517% | 25.3271% | 162.4206% | 30.5060% | -37.5565% | 421.5000 |
| AMZN | 46.3283% | 31.5943% | 131.1790% | 35.9639% | -56.1453% | 219.3900 |
| JPM | 39.3015% | 51.3799% | 69.8987% | 32.5763% | -43.9861% | 239.7100 |
| TSLA | 62.5634% | 14.6426% | 1307.8929% | 67.1815% | -73.6322% | 403.8400 |
| AAPL | 34.8955% | 41.0261% | 233.5042% | 31.6809% | -31.4273% | 250.4200 |

The daily Low/High range is separate from close returns, using2020-01-02 through2024-12-31:

| Stock | Lowest daily Low USD (date) | Highest daily High USD (date) |
|---|---:|---:|
| MSFT | 132.5200 (2020-03-23) | 468.3500 (2024-07-05) |
| AMZN | 81.3015 (2020-03-16) | 233.0000 (2024-12-16) |
| JPM | 76.9100 (2020-03-19) | 254.3100 (2024-11-25) |
| TSLA | 23.3673 (2020-03-18) | 488.5400 (2024-12-18) |
| AAPL | 53.1525 (2020-03-23) | 260.1000 (2024-12-26) |

JSON stores finite unrounded values; these tables display four decimals. Yahoo-reported OHLC/auto_adjust=False is not dividend-inclusive total return or an original point-in-time vintage free of corporate-action normalization/later corrections.

## Actual retrieval demonstrations

- Microsoft -> MSFT, score300, matched_keywords=[Microsoft].
- Compare Apple and Tesla -> TSLA/AAPL, score300 each, frozen-order tie.
- Banking stocks -> JPM, score10, matched_keywords=[banking].
- unicorn origami -> [].
- Empty query+explicit five-stock filter+top_k5 -> MSFT/AMZN/JPM/TSLA/AAPL, score0, explicit_filter_only.

Full evidence uses6178 characters under12000, retaining source/ID/cutoff/statistics/dates. See retrieval_examples.json and five_stock_evidence.txt. Tickers/names outweigh generic business terms. Invalid filter/top_k raises; irrelevant text does not return everything. Hard filters never search outside their set; explicit ticker conflicts intersect. Full-universe selection is explicit. Brand ambiguity such as Apple remains lexical, not semantic interpretation.

## Integrity and temporal boundary

- 169 existing files had identical SHA at the RAG delivery stage: CSV/database/config/profiles, A core, all backend/frontend, fixed Prompt/hash, three formal Poe Baselines, eight real answers and ledgers.
- Existing lock, price-quality hashes, Baseline manifest and raw-response index all passed.
- Five records had correct source/config hashes and byte-identical regeneration with stable IDs/no volatile timestamp.
- Load validates hash/source/universe/dates/rendered content. Future-row and falsified-source/post-cutoff evidence tests reject bad input.
- Real credential files/external sockets were blocked; forbidden_access_events=[]. Synthetic fixture credentials were not local secrets. No authenticated/API activity; ledgers unchanged.

Company/sector/business words are explicitly selection/index metadata, not independently verified pre-cutoff investment facts. STOCK_SELECTION narrative, news, financial statements and new prices were not imported.

## Deliverables and responsibilities

Delivered historical_stats.py, prepare_records.py, stock_records.json/manifest, retriever.py, evidence_formatter.py, verify_delivery.py, README_RAG.md, PERSON_A_HANDOFF.md and tests/test_rag_*.py.

B can import retrieve_stock_records and format_retrieved_evidence for ready-to-cite text without rebuilding prices. Fields, ranking/filter/truncation rules, runnable examples and acceptance checklist are documented. Nothing automatically mixes evidence into the fixed Baseline.

**Remaining A work: none. Future B work:** Enhanced Prompt/model integration, separate workflow/evidence logging, separately approved real acceptance, validation/correction policy and later holdout evaluation. None was started/completed here.

Limits remain: Yahoo revisions/split normalization; sector/survivorship concentration; retrospective holdout; GPT-4o pretraining may contain later events. Cutoff checks exclude future retrieved evidence but cannot remove model knowledge or guarantee future risk/performance.
