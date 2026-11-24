# Person A to Person B: Handoff and Acceptance Notes

**Status: Person A's configuration, historical data, and database are complete. Local self-checks passed, and the project is ready for B's acceptance.**

Date: 2026-11-13 (Asia/Shanghai). Experiment version: `DSAI4207-W8W9-A-v1`. Edition: English.

## Delivered artifacts and actual results

| Acceptance item | Actual result |
|---|---|
| Five stocks | MSFT, AMZN, JPM, TSLA, AAPL |
| Configuration and three profiles | JSON delivered; original hashes recorded before downloading; display-name translation recorded separately |
| Actual historical data source | Python + yfinance, downloaded from Yahoo Finance; no synthetic price substitution |
| Historical calendar window | 2020-01-01 through 2024-12-31 |
| Actual first / last session | 2020-01-02 / 2024-12-31 |
| Dataset size | 1,258 rows per stock; 6,290 rows total |
| Fields | date, ticker, open, high, low, close, volume |
| Missing values / duplicate records | 0 / 0 |
| Missing or extra sessions | 0 per stock; weekends and holidays are excluded |
| Price / volume validation | Positive prices, valid OHLC relationships, and nonnegative integer volumes all passed |
| CSV and SQLite | Exact row/column agreement; SQLite `integrity_check = ok` |
| SQLite queries | All five stocks passed full-window and inclusive date-range queries |
| Test prices | Test window: 2025-01-01 through 2025-03-31; zero price rows in the package; interface rejects test-period requests |
| Repeatable execution | Supplied CSV rebuilds SQLite offline; repeated imports do not create duplicate records |
| Automated acceptance / regression | 19 acceptance checks passed / 25 tests passed |
| Dependencies | Installed in an isolated Python 3.12 environment; `pip check` found no broken requirements |

Machine-readable evidence is in `data_quality_report.json` and `self_check_report.json`. The latter also records core source-file hashes to identify the verified version.

The English edition translates documentation and profile display names. The original parameter freeze and original hashes remain recorded in `experiment_lock.json`, together with the translation time and current hashes. Experiment values and historical price files are preserved.

## B's acceptance steps

1. Extract the project, enter its directory, create a Python 3.12 virtual environment, and run `pip install -r requirements.txt`.
2. Run `python verify_delivery.py`. Expect `ALL PASS: 19 acceptance checks; 25 regression tests; 6290 price rows`.
3. Run `python database.py --ticker AAPL --start 2024-12-23 --end 2024-12-31`. Expect 6 rows.
4. Run `python data_pipeline.py --from-csv historical_prices.csv --output-dir rebuilt` to confirm that the pipeline creates a new CSV, SQLite database, and quality report.
5. Read the `query_prices()` example and date boundaries in README before integrating the backend and model.

On Windows, use `.\.venv\Scripts\python.exe` in place of `python` to avoid activating the environment. Full installation commands are in README. Initial dependency installation needs network access; local acceptance and reconstruction from the supplied CSV do not download prices.

## Notes to retain during handoff

- Selection reasons are in `STOCK_SELECTION.md` and `stock_metadata` in the configuration. The final universe spans Information Technology, Consumer Discretionary, and Financials, with technology and growth concentration.
- Profiles are fictional inputs. Stock caps use the initial budget as the denominator, and cash is allowed. A low-risk preference is not a guarantee that the stock universe is low risk.
- Parameters were frozen on 2026-11-13 (Asia/Shanghai), making this a retrospective holdout experiment. Do not describe it as a prospective experiment conducted before 2025.
- Yahoo historical prices may reflect split normalization and later revisions. The package is neither a point-in-time data vintage nor a dividend-reinvestment total-return series.
- B should fix prompts, rules, and recommendations before obtaining test prices separately. Do not mix them into model information or overwrite `stocks.db` with them.
- Person A provides the data foundation. GPT-4o, baseline prompting, backend, frontend, RAG, model-output validation, and investment evaluation belong to B or later phases.

## Ready-to-forward handoff message

> Person A's data foundation is complete. The universe is MSFT, AMZN, JPM, TSLA, and AAPL. Historical information ends on 2024-12-31; the test period is 2025-01-01 through 2025-03-31, and the package contains no test-period prices. It includes configuration, three fictional profiles, Python scripts, CSV, SQLite, query functions, and English documentation. There are 6,290 actual price rows, with all 19 acceptance checks and 25 regression tests passing. Please install dependencies using README and run `verify_delivery.py`. After acceptance passes on your computer, you can begin GPT-4o, backend, and frontend development.

This message is provided for the project owner to forward. It has not been sent to B, and B's actual computer has not yet been verified.
