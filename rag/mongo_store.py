"""Atlas retrieval for the frozen course dataset."""
import logging
import os
import re
from collections.abc import Sequence
from functools import lru_cache

from backend.settings import load_parameters
from rag import CUTOFF

DATABASE = 'stock_investment_assistant'
COLLECTION = 'historical_stock_evidence'
INDEX = 'stock_evidence_vector_v1'
MODEL = 'voyage-4'
PORTFOLIO_QUERY = re.compile(r'\b(portfolio|allocat\w*|recommend\w*|invest\w*|cash)\b', re.I)
FOLLOW_UP = re.compile(
    r'\b(that stock|that company|that figure|that number|its|their|drawdown|volatility|'
    r'what about|how about|which one|when did|why did|what was the|how long)\b', re.I
)
logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def mongo_client(uri: str):
    import certifi
    from pymongo import MongoClient

    return MongoClient(uri, tlsCAFile=certifi.where(), serverSelectionTimeoutMS=5_000, timeoutMS=12_000)


def database(uri: str):
    return mongo_client(uri)[DATABASE]


def search_records(collection, query: str, tickers: list[str]) -> list[dict]:
    pipeline = [
        {'$vectorSearch': {
            'index': INDEX, 'path': 'content', 'model': MODEL,
            'query': {'text': query}, 'exact': True, 'limit': len(tickers),
            'filter': {'ticker': {'$in': tickers}, 'as_of_date': CUTOFF},
        }},
        {'$project': {'_id': 0}},
    ]
    return list(collection.aggregate(pipeline))


def stock_mentions(query: str) -> list[str]:
    config, _ = load_parameters()
    found = []
    for ticker in config['tickers']:
        name = config['stock_metadata'][ticker]['company'].split()[0].rstrip(',.')
        if re.search(r'\b(?:' + re.escape(ticker) + '|' + re.escape(name) + r')\b', query, re.I):
            found.append(ticker)
    return found


def evidence_context(records: list[dict], tickers: list[str], source: str,
                     *, include_metrics: bool) -> dict:
    from rag.evidence_formatter import format_retrieved_evidence

    found = {row['ticker'] for row in records}
    if not found.issubset(tickers) or len(found) != len(records):
        raise ValueError('Retrieval returned an unexpected stock record.')
    evidence = format_retrieved_evidence(records)
    status = 'available' if len(records) == len(tickers) else 'partial' if records else 'no_match'
    context = {'status': status, 'source': source, 'cutoff': CUTOFF,
               'record_ids': [row['record_id'] for row in records], 'evidence': evidence}
    if include_metrics and records:
        from rag.retriever import load_stock_records

        approved = {row['record_id']: row for row in load_stock_records()}
        metrics = {}
        for record_id in context['record_ids']:
            item = approved[record_id]
            stats = item['historical_statistics']
            metrics[item['ticker']] = {
                'record_id': record_id,
                'volatility': stats['annualized_volatility']['value'],
                'drawdown': stats['maximum_drawdown']['value'],
                'price_return': stats['price_returns']['full_window']['value'],
            }
        context['metrics'] = metrics
    return context


def allocation_context(tickers: list[str]) -> dict:
    """Fetch the entire fixed universe, using the validated local replica on an Atlas failure."""
    uri = os.getenv('MONGODB_URI')
    atlas_status = 'not_configured'
    if uri:
        try:
            collection = database(uri)[COLLECTION]
            rows = list(collection.find({'ticker': {'$in': tickers}, 'as_of_date': CUTOFF}, {'_id': 0}))
            context = evidence_context(rows, tickers, 'MongoDB Atlas exact lookup', include_metrics=True)
            if context['status'] == 'available':
                return context
            atlas_status = context['status']
        except Exception as error:
            logger.warning('Atlas allocation lookup unavailable (%s)', type(error).__name__)
            atlas_status = 'unavailable'

    try:
        from rag.retriever import load_stock_records

        rows = [row for row in load_stock_records() if row['ticker'] in tickers]
        context = evidence_context(rows, tickers, 'Verified local historical snapshot', include_metrics=True)
        return {**context, 'atlas_status': atlas_status}
    except (OSError, ValueError, KeyError, TypeError) as error:
        logger.warning('Local allocation snapshot failed validation (%s)', type(error).__name__)
        return {'status': 'unavailable', 'cutoff': CUTOFF, 'atlas_status': atlas_status}


def historical_context(query: str, *, full_universe: bool = False,
                       history: Sequence[dict] = (), include_metrics: bool = False) -> dict | None:
    uri = os.getenv('MONGODB_URI')
    if not uri:
        return None
    config, _ = load_parameters()
    tickers = config['tickers']
    named = stock_mentions(query)
    if not full_universe and not named and FOLLOW_UP.search(query):
        for message in reversed(history):
            named = stock_mentions(message['content'])
            if named:
                query = f"{', '.join(named)}: {query}"
                break
    if not (full_universe or named or PORTFOLIO_QUERY.search(query)):
        return None
    selected = tickers if full_universe or not named else named
    try:
        records = search_records(database(uri)[COLLECTION], query, selected)
        return evidence_context(records, selected, 'MongoDB Atlas Vector Search', include_metrics=include_metrics)
    except ImportError:
        logger.warning('Atlas retrieval unavailable: PyMongo is missing')
        return {'status': 'unavailable', 'cutoff': CUTOFF}
    except Exception as error:
        # MongoDB errors can contain connection details. Keep them out of logs and model inputs.
        logger.warning('Atlas retrieval unavailable (%s)', type(error).__name__)
        return {'status': 'unavailable', 'cutoff': CUTOFF}
