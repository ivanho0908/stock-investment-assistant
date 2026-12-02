"""Load historical report prices from Atlas, with a verified offline fallback."""
import os

import pandas as pd

from rag.mongo_store import database, logger
from scripts.validation import ROOT, load_experiment, read_prices_csv, validate_prices

SNAPSHOT_SOURCE = 'Verified local historical_prices.csv (Yahoo Finance daily OHLCV, USD)'


def report_prices(ticker, start, end, columns, atlas_source, *, minimum_rows=1):
    uri = os.getenv('MONGODB_URI')
    if uri:
        try:
            rows = list(database(uri)['historical_prices'].find(
                {'ticker': ticker, 'date': {'$gte': start, '$lte': end}},
                {'_id': 0, **dict.fromkeys(columns, 1)},
            ).sort('date', 1))
            frame = pd.DataFrame.from_records(rows)
            if len(frame) < minimum_rows or not frame['date'].between(start, end).all():
                raise ValueError('Incomplete or out-of-range Atlas prices.')
            return frame.loc[:, columns], atlas_source
        except Exception as error:
            logger.warning('Atlas historical prices unavailable (%s); using local snapshot.',
                           type(error).__name__)

    from rag.retriever import load_stock_records

    load_stock_records()  # Checks the historical CSV hash against the evidence manifest.
    config, _, _ = load_experiment()
    prices, _ = validate_prices(read_prices_csv(ROOT / 'historical_prices.csv'), config)
    selected = prices.loc[prices['ticker'].eq(ticker) & prices['date'].between(start, end), columns]
    return selected.reset_index(drop=True), SNAPSHOT_SOURCE
