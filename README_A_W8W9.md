# DSAI4207 Weeks 8-9: Person A Handoff

This project provides the experiment configuration, daily historical prices for five stocks, CSV quality checks, and SQLite storage for the Stock Investment Assistant. Person B can read the supplied data, rebuild the database offline, or download the fixed historical window again.

## 1. Quick start

Installation and verification have been completed in an isolated **Windows / Python 3.12** environment. Python 3.12 is recommended for B. No Yahoo API key, GPT API key, or SQLite server is needed.

Extract the handoff archive and open a terminal in the directory containing this README.

Windows PowerShell (call the environment's Python directly; no script execution policy changes are needed):

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe verify_delivery.py
.\.venv\Scripts\python.exe database.py --ticker AAPL --start 2024-12-23 --end 2024-12-31
```

macOS / Linux (provided for portability; these systems have not been tested directly):

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python verify_delivery.py
.venv/bin/python database.py --ticker AAPL --start 2024-12-23 --end 2024-12-31
```

Expected result: `ALL PASS`, **1,258 rows per stock**, and **6,290 rows in total**. The final example query returns 6 rows. In the commands below, `python` means the virtual environment's Python executable.

### Rerun the data pipeline

First, rebuild offline into a new directory to preserve the supplied snapshot:

```bash
python data_pipeline.py --from-csv historical_prices.csv --output-dir rebuilt
python database.py --db rebuilt/stocks.db --ticker TSLA --start 2024-12-23 --end 2024-12-31
```

To download the fixed historical window again into a separate directory:

```bash
python data_pipeline.py --output-dir refreshed
python database.py --db refreshed/stocks.db --ticker MSFT --start 2024-12-23 --end 2024-12-31
```

Omitting `--output-dir` replaces the CSV, database, and quality report in the project directory. `--from-csv historical_prices.csv` does not access Yahoo; initial dependency installation still requires network access. Yahoo may impose rate limits or revise historical prices, so a new download may have different file hashes. Use each run's quality report when comparing snapshots. Failed downloads, missing stocks, or failed quality checks cause an error; partial results must not be delivered.

## 2. Experiment boundaries and fixed parameters

| Setting | Fixed value |
|---|---|
| Stocks | MSFT, AMZN, JPM, TSLA, AAPL |
| Market / currency | US equities / USD |
| Historical window | 2020-01-01 through 2024-12-31, inclusive calendar-date boundaries |
| Actual first / last session | 2020-01-02 / 2024-12-31 |
| Test period | 2025-01-01 through 2025-03-31; boundaries only, with no test prices in this package |
| Yahoo download bounds | `start=2020-01-01, end=2025-01-01`; yfinance's end date is **exclusive** |
| Frequency | Daily, regular trading hours only |
| Session validation | XNYS from `exchange-calendars`, used for the shared ordinary US equity sessions of NYSE and Nasdaq in this window |

2025-01-01 is a market holiday. B should use actual sessions within the test window rather than generate artificial prices. Weekends and market holidays are not missing observations.

`experiment_lock.json` recorded the original configuration and profile SHA-256 hashes and UTC freeze time before the first data download. Parameters were frozen on **2026-11-13 (Asia/Shanghai)**, after the selected test period had ended. This is a **retrospective holdout experiment**, not a prospective experiment conducted before 2025. A's pipeline did not download or inspect test-period returns or tune parameters against them. Hashes detect file changes; they are not external proof of what was known historically.

The English edition translates documentation and profile display names only. Its localization record preserves the original freeze time and hashes, and records when the translated profile file received its new hash. Stock selections, dates, budgets, risk preferences, horizons, allocation limits, and price files retain their original values.

To change stocks, windows, or profile constraints, create a new experiment version, freeze its parameters, download its data, and verify it. Do not edit this version's parameters and continue using an old report.

### Three fictional user profiles

| Profile | Budget USD | Risk preference | Investment horizon | Maximum per stock | Maximum amount per stock |
|---|---:|---|---:|---:|---:|
| P1 Conservative User | 10,000 | low | 12 months | 20% | 2,000 |
| P2 Balanced User | 25,000 | medium | 36 months | 30% | 7,500 |
| P3 Aggressive User | 50,000 | high | 60 months | 40% | 20,000 |

All weights use the **initial budget** as the denominator. A maximum is a ceiling, not a target. All profiles allow cash, smaller positions, or no position in a stock. Low risk describes the user's preference, not the risk of this stock universe. A common three-month test window cannot establish suitability over one to five years. These files supply input constraints; B implements recommendations and output validation.

## 3. Why these five stocks

See [Stock Selection and Experiment Design](STOCK_SELECTION.md) for the full rationale. The companies provide different business exposures, were listed before the historical window began, and have USD daily OHLCV data. All passed complete-session validation.

The final universe follows the requested replacement of JNJ and XOM with TSLA and AAPL. **It covers three GICS sectors**: Information Technology (MSFT, AAPL), Consumer Discretionary (AMZN, TSLA), and Financials (JPM). Business differences do not imply sufficient diversification; the universe is concentrated in technology and growth exposures.

## 4. Data format and B's query interface

Each CSV row represents one stock on one trading day, sorted by ticker and date:

| Field | Type / unit | Meaning |
|---|---|---|
| date | `YYYY-MM-DD` | Exchange-local trading date, without intraday time |
| ticker | String | One of the five selected symbols |
| open / high / low / close | Float / USD | Yahoo-reported daily OHLC prices |
| volume | 64-bit integer / shares | Daily trading volume |

Download settings explicitly use `auto_adjust=False, back_adjust=False, repair=False, actions=False, prepost=False, keepna=True`. The pipeline does not impute missing values, remove duplicates, compute technical indicators, or use test prices. `Adj Close` is not delivered as a model price column.

**Price basis:** disabling yfinance's additional automatic adjustment does not recover an original historical data vintage. Yahoo's OHLC may still reflect split normalization or subsequent corrections; splits affecting TSLA, AAPL, and AMZN are particularly relevant. This is not a point-in-time vintage or a dividend-reinvestment total-return series. B must define consistent adjustment, dividend, and execution conventions for evaluation and keep evaluation data separately.

SQLite contains `prices` and `metadata`. The composite primary key of `prices` is `(ticker, date)`, supporting symbol and date-range queries. `metadata` stores the universe, historical cutoff, test boundaries, and price basis.

```python
from database import query_prices, get_metadata

# Both bounds are inclusive; the DataFrame columns match the CSV.
prices = query_prices("AAPL", "2024-12-23", "2024-12-31")
all_msft = query_prices("MSFT")
print(prices)
print(get_metadata()["historical_cutoff"])

# To query a rebuilt database:
# prices = query_prices("JPM", "2024-01-02", "2024-01-31", db_path="rebuilt/stocks.db")
```

Queries use parameterized SQL and read-only connections. Lowercase symbols are normalized to uppercase. Unknown symbols, invalid dates, reversed ranges, and requests outside the historical window raise `DataValidationError`, a `ValueError` subclass. A range containing only weekends or holidays within the historical window returns an empty DataFrame. A missing database raises `FileNotFoundError` rather than creating an empty file.

## 5. Self-checks and handoff to B

```bash
python verify_delivery.py
python verify_delivery.py --report self_check_report.json
python -m unittest test_project -v
```

`verify_delivery.py` does not download prices. It checks configuration hashes, complete sessions, missing values, duplicates, OHLC relationships, volume, CSV/SQLite equality, database integrity, five-stock range queries, test-period rejection, temporary offline reconstruction, and repeat imports, then runs 25 regression tests. Expect **19 acceptance checks and 25 regression tests to pass**. See `self_check_report.json` for results and [Handoff and Acceptance Notes](HANDOFF.md) for the handoff summary.

Verification covers this Windows / Python 3.12 environment and an independently extracted copy of the package. B should rerun acceptance after installing dependencies on their own computer.

Package contents:

| Files | Purpose |
|---|---|
| experiment_config.json / profiles.json | Fixed experiment parameters and three fictional profiles |
| experiment_lock.json | Original freeze time, file hashes, and English localization record |
| data_pipeline.py / database.py / validation.py | Online download, offline rebuild, SQLite interface, and shared validation |
| historical_prices.csv / stocks.db | Actual historical price snapshot |
| requirements.txt / requirements-lock.txt | Three direct dependencies / full tested dependency snapshot |
| data_quality_report.json / self_check_report.json | Data quality and self-check evidence |
| verify_delivery.py / test_project.py | Repeatable acceptance and regression tests |
| README.md / STOCK_SELECTION.md / HANDOFF.md | Run instructions, selection rationale, and handoff notes |

Use `requirements.txt` by default. To reproduce the full tested dependency snapshot, use `python -m pip install -r requirements-lock.txt`. Keep local environments, caches, and API keys out of Git. The project archive is ready to hand to B.

B's next steps are GPT-4o, baseline prompting, backend, and frontend development after local acceptance passes. Model context may use only this package's historical data. Obtain test prices separately after prompts, rules, and recommendations are fixed, and also control the publication dates of news and financial statements. Those later-stage features are outside Person A's deliverable.
