# DSAI4207 Stock Investment Assistant

This project asks whether historical retrieval (RAG), a more detailed prompt, a skill document, analytical tools, and a self-review loop improve GPT-4o’s portfolio recommendations and simulated performance. The application generates hypothetical allocations for **AAPL, AMZN, JPM, MSFT, and TSLA**. The evaluation compares the deployed Baseline and Advanced workflows and runs a separate controlled test of supplying retrieved evidence.

- **Baseline chat** uses its own instructions and can receive MongoDB Atlas retrieval results. It returns a portfolio and a brief rationale.
- **Advanced chat** adds the [Advanced prompt](prompts/advanced_prompt.txt), [RAG skill](prompts/advanced_rag/SKILL.md), historical analysis and charting, and an allocation engine. The backend checks the proposed allocation and GPT-4o audits it. Flagged issues trigger a recheck. An unresolved discrepancy prevents a portfolio update.
- **Portfolio Simulation** values a saved allocation against local 2025 prices using buy-and-hold arithmetic.

The browser sends requests to FastAPI. FastAPI manages conversation state, retrieves evidence from Atlas, and calls Poe. Accepted chat portfolios have a unique ID and a Hong Kong timestamp. Local sessions and run records live under `logs/`. The simulator saves completed results to `evaluation_results/simulation_results.csv`, with duplicate runs identified by portfolio ID, budget, duration, and price-file hash.

## 1. Install dependencies

Run these commands from the repository root with Python 3.13. The app serves the HTML, CSS, and JavaScript directly. Node.js is only needed for the optional JavaScript tests.

```bash
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements_B.txt -r requirements-rag.txt notebook
```

`requirements_B.txt` includes the app and core data dependencies from `requirements.txt`. `requirements-rag.txt` adds MongoDB and plotting dependencies. On Windows PowerShell, activate the environment with `.venv\Scripts\Activate.ps1`.

### Models and services

| Dependency | Used for | Access |
| --- | --- | --- |
| GPT-4o via Poe | Both live chat variants, Advanced review, and optional controlled generation | Poe API key and access to `gpt-4o` |
| OpenAI Python SDK | Sends requests to Poe’s `https://api.poe.com/v1` Responses API | Use the Poe key. An OpenAI API key is unnecessary |
| MongoDB Atlas and Voyage `voyage-4` | Historical document storage and automated embeddings for Atlas Vector Search | Atlas deployment supporting automated embeddings, database user, and network access |
| Yahoo Finance via yfinance | Downloading daily historical and holdout quotes | Internet access for downloads. The included CSVs work offline |
| Jupyter | Recomputing notebook tables and figures | Local Python environment |

The project uses pretrained services and requires no model training, GPU, or separate local embedding model. Poe requests can incur charges. Replaying the saved results in Jupyter requires no account credentials.

## 2. Obtain the data and configure retrieval

### Use the included snapshots for reproduction

| File | Coverage and purpose |
| --- | --- |
| [historical_prices.csv](historical_prices.csv) | 2020–2024 daily OHLCV used to prepare evidence and size Advanced portfolios |
| [stock_records.json](rag/stock_records.json) and [manifest](rag/stock_records_manifest.json) | Five verified summaries with record IDs, cutoff, and source hashes |
| [simulation_prices_2025.csv](data/simulation_prices_2025.csv) | Full-year 2025 adjusted prices for the website simulation |
| [holdout_2025_unadjusted.csv](evaluation_results/holdout_2025_unadjusted.csv) | Full-year 2025 unadjusted closes for controlled price-only returns |

Keep the included snapshots when reproducing the reported figures. Yahoo can revise historical data, and the notebook matches website runs to the hash of the simulation price file. Both 2025 files are reserved for evaluation and stay outside the chatbot’s knowledge base.

### Rebuild or download data

Rebuild the historical artifacts offline from the supplied CSV, or fetch a fresh copy using the frozen experiment configuration. These commands write to separate directories so the supplied snapshots are available for comparison.

```bash
python -m scripts.data_pipeline --from-csv historical_prices.csv --output-dir local-offline-rebuild
python -m scripts.data_pipeline --output-dir local-yahoo-download
```

When intentionally replacing the source historical CSV for a fresh run, regenerate the stock summaries and manifest with `python -m rag.prepare_records`. To refresh the website’s adjusted 2025 data, run the command below. It downloads and validates each ticker separately and replaces `data/simulation_prices_2025.csv`.

```bash
python -m scripts.download_simulation_prices
```

To download a fresh price-only holdout, run this from the project root. This writes a separate file. The notebook uses the supplied unadjusted snapshot unless you explicitly replace it.

```bash
python - <<'PY'
import pandas as pd
import yfinance as yf
from scripts.data_pipeline import normalize_yfinance
from scripts.validation import load_experiment, validate_prices

config, _, _ = load_experiment()
start, end = '2025-01-01', '2025-12-31'
frames = []
for ticker in config['tickers']:
    quotes = yf.Ticker(ticker).history(
        start=start, end='2026-01-01', interval='1d',
        auto_adjust=False, actions=False, keepna=True, raise_errors=True,
    )
    frames.append(normalize_yfinance(quotes, ticker))
holdout = {**config, 'history': {'start_date': start, 'cutoff_date': end}}
prices, _ = validate_prices(pd.concat(frames, ignore_index=True), holdout)
prices.to_csv('holdout_2025_unadjusted_redownload.csv', index=False)
PY
```

### Configure the live app and Atlas

Create a local `.env` in the project root or set the same values in your shell. Keep credentials out of version control and shared results.

```dotenv
LLM_PROVIDER=poe
LLM_MODE=live
POE_API_KEY=replace_with_your_poe_key
MONGODB_URI=mongodb+srv://USERNAME:PASSWORD@YOUR_CLUSTER.mongodb.net/
```

In Atlas, allow the app host under Network Access. Use a database user that can write the collections and manage the search index for provisioning. Run the loader to create or update the evidence summaries and the daily-price collection in `stock_investment_assistant`. It provisions the vector index and verifies a Tesla query once the index is ready.

```bash
python -m scripts.load_mongo_rag --wait-seconds 180
```

The live chat normally retrieves relevant summaries through Atlas Vector Search. Advanced portfolio generation retrieves every eligible summary by exact ticker and cutoff. If Atlas cannot supply that complete set, Advanced can use the verified local summaries. Configure Atlas for a comparison in which Baseline and Advanced both have access to RAG.

## 3. Reproduce the main experiment

Start the live app from the project root after setting up Poe and Atlas.

```bash
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8001
```

Open the [conversational chatbot](http://127.0.0.1:8001/). Verify the server is using live Poe GPT-4o at [Model info](http://127.0.0.1:8001/model-info). The [API documentation](http://127.0.0.1:8001/docs) lists the available routes.

1. Generate one **Baseline** and one **Advanced** portfolio at each risk setting: **P1 Low**, **P2 Medium**, and **P3 High**. Use a fresh conversation for every run. The interactive profiles share a starting budget of **$10,000** and a **12-month** horizon. The position cap is fixed within each matched pair.
2. Send the same first-turn message in all six conversations.

   > Using my selected investor profile, recommend a hypothetical stock portfolio. Give the dollar amount and percentage for each holding, show how much cash remains, and briefly explain why each holding fits my risk preference.

3. Open [Portfolio Simulation](http://127.0.0.1:8001/portfolio-simulation.html), select each saved ID, and simulate **$10,000 over 12 months**. The equity curve starts at the first trading close on January 2 and ends on December 31, 2025. Stock values follow adjusted-close ratios. The simulator holds the original positions, leaves cash unchanged, and excludes fees, taxes, and cash interest. It records final value, profit or loss, total return, maximum drawdown, and each holding’s contribution.
4. Run the evaluation notebook using the instructions below. It selects the latest matching portfolio for each variant and profile, using full-year runs from the same price snapshot. Review the prompt and prior-turn indicators to confirm the runs are comparable. One pair in the supplied website results differs in prior conversation context.

The separate [fixed research Baseline](http://127.0.0.1:8001/fixed-baseline.html) belongs to an earlier workflow. Use **Baseline on the conversational page** for the main comparison. Fresh live runs can differ from the saved ones even with the same prompt and model name.

## 4. Reproduce the published tables and charts

To reproduce the supplied results, keep [simulation_results.csv](evaluation_results/simulation_results.csv), both 2025 price snapshots, and the [controlled replies archive](evaluation_results/controlled_recommendations_0e009cdc818ddef5.jsonl). The website audit works from the simulation CSV, so original session logs are unnecessary for replaying these results.

```bash
python -m notebook evaluation_results/baseline_vs_advanced.ipynb
```

Open the notebook and run all cells with `RUN_CONTROLLED_GENERATION = False`. This recomputes the website allocation audit, daily-value and drawdown cross-checks, matched return comparisons, and the controlled price-only results from the saved inputs. The [two-page results PDF](evaluation_results/evaluation_results_2025.pdf) summarizes the reported run.

| Comparison | What the supplied run showed |
| --- | --- |
| Website Advanced vs Baseline | Advanced had higher returns in 2 of 3 profiles and shallower maximum drawdowns in 2 of 3. Mean paired return difference was **+3.91 percentage points**. All six allocations passed the portfolio checks. |
| Controlled RAG vs no-evidence control | Supplying historical evidence improved returns in 2 of 3 profiles. Mean paired difference was **−0.74 percentage points**. All six allocations passed. |

These are descriptive findings from one market year and three profile pairs. Portfolio checks measure rule compliance, and citations show recorded attribution. Independent response-quality scores are pending.

### Run the controlled RAG experiment separately

The notebook builds six cases with the same GPT-4o model, common prompt, schema, settings, and investor conditions within each pair. The control receives an empty evidence list. The treatment receives three verified pre-2025 summaries from the local frozen retriever. Neither arm uses the Advanced prompt, skill, analytics, or self-review loop. This isolates supplying records, while the website comparison evaluates the combined Advanced workflow.

To collect replies for a design without an archive, configure `POE_API_KEY` and set `RUN_CONTROLLED_GENERATION = True` in the notebook. It saves replies to a design-specific JSONL and skips IDs already recorded there. For a fresh repeat of the same design, copy the notebook and input artifacts into a separate project checkout without the existing controlled reply archive. Keep published replies available for exact replay. Atlas is unnecessary for this experiment.

## Project map and verification

| Path | Purpose |
| --- | --- |
| [frontend/](frontend/) | Chat, portfolio preview, and simulation pages |
| [backend/](backend/) | FastAPI routes, conversation state, Poe client, review, allocation, and simulation |
| [prompts/](prompts/) | Prompt files and Advanced RAG skill |
| [rag/](rag/) | Historical statistics, verified evidence records, Atlas retrieval, and analysis |
| [scripts/](scripts/) | Data download, validation, and Atlas provisioning |
| [data/](data/) and [evaluation_results/](evaluation_results/) | Holdout data, simulation CSV, controlled replies, notebook, and results PDF |
| [experiments/](experiments/) and [reports/](reports/) | Archived milestones and acceptance artifacts |
| [tests/](tests/) | Regression checks |

For a credential-free UI smoke test, stop the live server first and run:

```bash
PYTHON_DOTENV_DISABLED=1 LLM_PROVIDER=poe LLM_MODE=mock \
  python -m uvicorn backend.main:app --host 127.0.0.1 --port 8001
```

Mock responses are for checking the UI and session flow. Use live Poe for collecting experiment portfolios. Run the focused regression checks with:

```bash
PYTHON_DOTENV_DISABLED=1 LLM_PROVIDER=poe LLM_MODE=mock \
  python -m pytest -q tests/test_advanced_chat.py tests/test_portfolio_simulation.py
```

For the frozen inputs, see [experiment_config.json](experiment_config.json), [experiment_lock.json](experiment_lock.json), and [profiles.json](profiles.json). Older milestone reports can describe earlier provider or evaluation workflows.
