"""Answer dated closing-price questions directly from the Atlas OHLCV collection."""
from datetime import date, datetime
import math
import os
import re

from rag import CUTOFF, HISTORY_START
from rag.mongo_store import database, logger, stock_mentions

DATE = re.compile(
    r'\b(?:\d{4}-\d{2}-\d{2}|'
    r'(?:Jan\w*|Feb\w*|Mar\w*|Apr\w*|May|Jun\w*|Jul\w*|Aug\w*|Sep\w*|Oct\w*|Nov\w*|Dec\w*) '
    r'\d{1,2},? \d{4})\b', re.I
)
PRICE = re.compile(r'\b(?:prices?|closes?|closing|closed)\b', re.I)
AFTER = re.compile(r'\b(?:after|next|following|subsequent|later)\b', re.I)
FOLLOW_UP = re.compile(r'^\s*(?:the |and the |what about the )?(?:next|following)\b', re.I)
SOURCE = 'MongoDB historical_prices (Yahoo Finance, USD daily close)'


def dates(text: str) -> list[str]:
    found = []
    for match in DATE.findall(text):
        for pattern in ('%Y-%m-%d', '%B %d %Y', '%b %d %Y'):
            try:
                found.append(datetime.strptime(match.replace(',', ''), pattern).date().isoformat())
                break
            except ValueError:
                continue
    return found


def historical_price_reply(question: str, history: list[dict]) -> tuple[str, dict] | None:
    uri = os.getenv('MONGODB_URI')
    if not uri or re.search(r'\b(recommend\w*|allocat\w*|forecast|predict\w*|tomorrow|live price)\b', question, re.I):
        return None
    explicit_dates = dates(question)
    prices_requested = bool(PRICE.search(question))
    after = bool(AFTER.search(question))
    contextual = bool(FOLLOW_UP.search(question)) and any(
        message.get('historical_evidence', {}).get('source') == SOURCE
        or PRICE.search(message['content']) for message in history[-4:]
    )
    if not (prices_requested or contextual):
        return None
    tickers = stock_mentions(question)
    anchor = explicit_dates[0] if len(explicit_dates) == 1 else None
    if not explicit_dates:
        for message in reversed(history[-8:]):
            prior = message.get('historical_evidence', {})
            prior_dates = dates(message['content'])
            if anchor is None:
                anchor = (prior.get('last_date') if contextual else None) or (prior_dates[0] if prior_dates else None)
            if not tickers:
                tickers = stock_mentions(message['content']) or ([prior['ticker']] if prior.get('ticker') else [])
            if anchor and tickers:
                break
    if not tickers and anchor:
        for message in reversed(history[-8:]):
            tickers = stock_mentions(message['content'])
            if tickers:
                break
    if not anchor and not explicit_dates:
        return None
    evidence = {'source': SOURCE, 'cutoff': CUTOFF}
    if len(tickers) != 1 or not anchor:
        return 'Which stock and historical date should I look up? Please give one ticker and one date.', {
            **evidence, 'status': 'needs_clarification',
        }
    ticker = tickers[0]
    evidence.update(ticker=ticker, anchor_date=anchor)
    if anchor > CUTOFF or (anchor < HISTORY_START and not after):
        return f'The historical dataset covers {HISTORY_START} through {CUTOFF}. It has no closing price for {anchor}.', {
            **evidence, 'status': 'no_match',
        }
    try:
        date_filter = {'$gt': anchor, '$lte': CUTOFF} if after else anchor
        requested_count = re.search(r'\b(?:next|following)\s+(\d{1,2})\b', question, re.I)
        count = 5
        if requested_count:
            count = min(max(int(requested_count[1]), 1), 20)
        elif re.search(r'\b(?:next|following) (?:trading )?(?:day|session)\b', question, re.I):
            count = 1
        rows = list(database(uri)['historical_prices'].find(
            {'ticker': ticker, 'date': date_filter}, {'_id': 0, 'date': 1, 'close': 1},
        ).sort('date', 1).limit(count if after else 1))
        for row in rows:
            day = date.fromisoformat(row['date']).isoformat()
            close = row['close']
            if not (HISTORY_START <= day <= CUTOFF and (day > anchor if after else day == anchor)
                    and type(close) in (int, float) and math.isfinite(close) and close > 0):
                raise ValueError('Invalid historical price record.')
    except Exception as error:
        logger.warning('Atlas price lookup unavailable (%s)', type(error).__name__)
        return 'I couldn’t retrieve the historical close from the database. No verified price is available right now.', {
            **evidence, 'status': 'unavailable',
        }
    if not rows:
        when = f'after {anchor}' if after else f'on {anchor}'
        return f'The dataset has no trading-session close for {ticker} {when} through the {CUTOFF} cutoff.', {
            **evidence, 'status': 'no_match',
        }
    if after:
        lines = '\n'.join(f"• {row['date']} — ${row['close']:,.2f}" for row in rows)
        answer = f"{ticker} closing prices for the next {len(rows)} trading sessions after {anchor} (USD)\n\n{lines}"
    else:
        answer = f"{ticker} closed at ${rows[0]['close']:,.2f} USD on {anchor}."
    answer += f'\n\nSource: {SOURCE}.'
    evidence.update(status='available', last_date=rows[-1]['date'], rows=rows)
    return answer, evidence
