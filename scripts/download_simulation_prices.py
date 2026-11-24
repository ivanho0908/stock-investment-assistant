"""Download the five simulation tickers individually and publish one validated local CSV."""
from pathlib import Path
from tempfile import TemporaryDirectory, gettempdir

import pandas as pd
import yfinance as yf

from scripts.data_pipeline import normalize_yfinance
from scripts.simulation_data import END_EXCLUSIVE, PRICE_FILE, START, load_simulation_prices, validate_simulation_prices
from scripts.validation import load_experiment


def main():
    config, _, _ = load_experiment()
    yf.set_tz_cache_location(str(Path(gettempdir()) / 'stock-simulation-yfinance'))
    quotes = []
    for ticker in config['tickers']:
        print(f'Downloading {ticker} from Yahoo Finance', flush=True)
        raw = yf.Ticker(ticker).history(
            start=START, end=END_EXCLUSIVE, interval='1d', auto_adjust=True,
            actions=False, keepna=True, timeout=20, raise_errors=True,
        )
        quotes.append(normalize_yfinance(raw, ticker))
    prices, report = validate_simulation_prices(pd.concat(quotes, ignore_index=True))
    PRICE_FILE.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=PRICE_FILE.parent) as temporary:
        staging = Path(temporary) / PRICE_FILE.name
        prices.to_csv(staging, index=False)
        pd.testing.assert_frame_equal(prices, load_simulation_prices(staging))
        staging.replace(PRICE_FILE)
    print(f"Saved {report['total_rows']} rows, {report['expected_sessions_per_ticker']} sessions per ticker "
          f"({report['first_date']} through {report['last_date']}).")


if __name__ == '__main__':
    main()
