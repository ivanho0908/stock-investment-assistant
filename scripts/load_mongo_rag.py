"""Import the frozen stock records and OHLCV rows and provision Atlas Vector Search."""
import argparse
import os
from time import monotonic, sleep

from dotenv import load_dotenv
from pymongo import ReplaceOne
from pymongo.operations import SearchIndexModel

from rag.mongo_store import COLLECTION, INDEX, MODEL, database, search_records
from rag.retriever import load_stock_records
from scripts.validation import ROOT, load_experiment, read_prices_csv, validate_prices


def load(wait_seconds: int):
    load_dotenv(ROOT / '.env')
    uri = os.getenv('MONGODB_URI')
    if not uri:
        raise SystemExit('MONGODB_URI is missing from the local server environment.')
    db = database(uri)
    db.client.admin.command('ping')
    print('Atlas authentication succeeded.', flush=True)
    evidence = db[COLLECTION]
    records = load_stock_records()
    config, _, _ = load_experiment()
    prices, _ = validate_prices(read_prices_csv(ROOT / 'historical_prices.csv'), config)
    evidence.bulk_write([ReplaceOne({'_id': row['record_id']}, row, upsert=True) for row in records])
    rows = prices.to_dict('records')
    for start in range(0, len(rows), 1_000):
        db['historical_prices'].bulk_write([
            ReplaceOne({'_id': f"{row['ticker']}:{row['date']}"}, row, upsert=True)
            for row in rows[start:start + 1_000]
        ])
    print(f'Upserted {len(records)} evidence records and {len(rows)} OHLCV rows.', flush=True)
    if not list(evidence.list_search_indexes(INDEX)):
        index = SearchIndexModel(name=INDEX, type='vectorSearch', definition={'fields': [
            {'type': 'autoEmbed', 'path': 'content', 'modality': 'text', 'model': MODEL, 'similarity': 'dotProduct'},
            {'type': 'filter', 'path': 'ticker'},
            {'type': 'filter', 'path': 'as_of_date'},
        ]})
        evidence.create_search_index(index)
        print('Submitted Atlas vector index build.', flush=True)
    deadline = monotonic() + wait_seconds
    while True:
        indexes = list(evidence.list_search_indexes(INDEX))
        if indexes and indexes[0].get('queryable'):
            found = search_records(evidence, 'Tesla historical risk and maximum drawdown', ['TSLA'])
            if [row.get('ticker') for row in found] == ['TSLA']:
                print('Verified vector lookup for TSLA.', flush=True)
                return
        if monotonic() >= deadline:
            raise SystemExit('Data uploaded. The Atlas vector index is not queryable yet.')
        sleep(5)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--wait-seconds', type=int, default=90)
    args = parser.parse_args()
    try:
        load(args.wait_seconds)
    except Exception as exc:
        code = getattr(exc, 'code', None)
        raise SystemExit(f'Atlas setup stopped: {type(exc).__name__}, code={code}.') from None
