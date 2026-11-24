"""Compute period returns and grouped OHLCV statistics from daily Atlas records."""
from base64 import b64encode
from calendar import monthrange
from datetime import date, datetime
from difflib import get_close_matches
from io import BytesIO
import os
import re

from backend.settings import load_parameters
from rag import ALLOWED_TICKERS, CUTOFF, HISTORY_START
from rag.mongo_store import database, logger, stock_mentions
from rag.price_lookup import DATE, SOURCE, dates

INTERVAL = re.compile(r'\b(daily|weekly|monthly|quarterly|yearly|annual)\b', re.I)
ANALYSIS = re.compile(r'\b(analy[sz]\w*|avg|average|movement|returns?|volatility|'
                      r'drawdown|volume|summary|report|trend|performance|chart|plot|visuali[sz]\w*|indicators?|RSI|SMA)\b', re.I)
MONTH = re.compile(r'\b(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|'
                   r'Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|'
                   r'Nov(?:ember)?|Dec(?:ember)?)\b', re.I)
YEAR = re.compile(r'\b(?:19|20)\d{2}\b')
YEAR_SPAN = re.compile(r'\b((?:19|20)\d{2})\s*(?:[-–—/]|to|through|and)\s*((?:19|20)\d{2})\b', re.I)
RECENT_YEARS = re.compile(r'\b(?:recent|last|past)(?:\s+(?:(\d{1,2})|few|several|two|three))?\s+years\b', re.I)
VISUAL = re.compile(r'\b(?:chart|plot|vis(?:ua|u)li[sz]\w*)\b', re.I)
QUARTER = re.compile(r'\bQ([1-4])\b', re.I)
CONFIRM = re.compile(r'\s*(?:yes(?: please)?|please do|go ahead|sure|do it)[.!?\s]*', re.I)
FREQUENCIES = {'daily': 'D', 'weekly': 'W-FRI', 'monthly': 'M', 'quarterly': 'Q', 'yearly': 'Y'}


def period_request(question: str, history: list[dict]):
    prior_request = next((message['content'] for message in reversed(history[-12:])
                          if message['role'] == 'user' and ANALYSIS.search(message['content'])
                          and not VISUAL.search(message['content'])), '')
    ticker_override = []
    if prior_request and re.fullmatch(r'[A-Za-z]{3,14}[.!?]?', question.strip()):
        word = question.strip().rstrip('.!?').lower()
        ticker_override = stock_mentions(word)
        if not ticker_override:
            config, _ = load_parameters()
            names = {config['stock_metadata'][ticker]['company'].split()[0].lower(): ticker
                     for ticker in config['tickers']}
            matches = get_close_matches(word, names, n=1, cutoff=.84)
            if matches:
                ticker_override = [names[matches[0]]]
        if ticker_override:
            question = prior_request
    if CONFIRM.fullmatch(question):
        prior = next((message['content'] for message in reversed(history) if message['role'] == 'user'
                      and not CONFIRM.fullmatch(message['content'])), '')
        question = prior
    elif prior_request and (YEAR.fullmatch(question.strip()) or YEAR_SPAN.fullmatch(question.strip())):
        # A bare range supplies the timeframe for the pending analysis.
        question = f'{question} {YEAR_SPAN.sub("", YEAR.sub("", prior_request))}'
    elif prior_request and VISUAL.search(question) and not YEAR.search(question) and not stock_mentions(question):
        if not any(message.get('chart') for message in history[-3:]):
            question = f'{prior_request} {question}'
    interval = INTERVAL.search(question)
    month = MONTH.search(DATE.sub('', question))
    year_match = YEAR.search(question)
    quarter = QUARTER.search(question)
    explicit = dates(question)
    years_span = YEAR_SPAN.search(question)
    recent = RECENT_YEARS.search(question)
    indicators = re.search(r'\b(?:indicators?|RSI|SMA|moving average)\b', question, re.I)
    if not ANALYSIS.search(question) or not (interval or month or quarter or years_span or recent
                                            or indicators or len(explicit) == 2 or
                                            (year_match and prior_request and not explicit)):
        return None
    tickers = ticker_override or stock_mentions(question)
    year = year_match[0] if year_match else None
    if recent and year is None:
        year = CUTOFF[:4]
    if not tickers or not year:
        for message in reversed(history[-8:]):
            prior_text = message['content']
            if not tickers:
                tickers = stock_mentions(prior_text)
            if not year:
                found_year = YEAR.search(prior_text)
                year = found_year[0] if found_year else None
            if tickers and year:
                break
    if len(tickers) != 1 or not year:
        return None
    if len(explicit) == 2:
        start, end = explicit
    elif len(explicit) == 1:
        return None
    elif years_span:
        start, end = f'{years_span[1]}-01-01', f'{years_span[2]}-12-31'
    elif recent:
        relative = {'two': 2, 'three': 3, 'few': 3, 'several': 3}
        match = recent[0].lower().split()
        count = int(recent[1]) if recent[1] else relative.get(match[-2], 2)
        start, end = f'{int(year) - max(count, 1) + 1}-01-01', f'{year}-12-31'
    else:
        first_month, last_month = 1, 12
        if month:
            first_month = last_month = datetime.strptime(month[0][:3], '%b').month
        elif quarter:
            last_month = int(quarter[1]) * 3
            first_month = last_month - 2
        last_day = monthrange(int(year), last_month)[1]
        start, end = f'{year}-{first_month:02d}-01', f'{year}-{last_month:02d}-{last_day}'
    frequency = interval[0].lower() if interval else ('yearly' if start[:4] != end[:4]
                                                      else 'weekly' if month else 'monthly')
    if frequency == 'annual':
        frequency = 'yearly'
    return tickers[0], start, end, frequency


def add_indicators(frame):
    import pandas as pd

    closes = frame['close']
    for window in (50, 200):
        frame[f'sma_{window}'] = closes.rolling(window).mean()
    frame['rsi_14'] = float('nan')
    changes = closes.diff().dropna()
    if len(changes) < 14:
        return
    gains = changes.clip(lower=0)
    losses = -changes.clip(upper=0)
    gain, loss = gains.iloc[:14].mean(), losses.iloc[:14].mean()
    values = []
    for offset in range(13, len(changes)):
        if offset >= 14:
            gain = (gain * 13 + gains.iloc[offset]) / 14
            loss = (loss * 13 + losses.iloc[offset]) / 14
        values.append(100 - 100 / (1 + gain / loss) if loss else 100 if gain else 50)
    frame['rsi_14'] = pd.Series(values, index=changes.index[13:])


def movement_chart(frame, groups, ticker, start, end, interval):
    import pandas as pd
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.dates import AutoDateLocator, ConciseDateFormatter
    from matplotlib.figure import Figure
    from matplotlib.ticker import PercentFormatter

    title = f'{ticker} historical performance and indicators'
    has_rsi = frame['rsi_14'].notna().any()
    fig = Figure(figsize=(8.6, 6.4 if has_rsi else 5.0), dpi=115, layout='constrained')
    FigureCanvasAgg(fig)
    axes = fig.subplots(3 if has_rsi else 2, 1, height_ratios=(3, 1.3, 1.8) if has_rsi else (3, 1.8))
    price, axis = axes[0], axes[-1]
    sessions = pd.to_datetime(frame['date'])
    price.plot(sessions, frame['close'], color='#087c83', linewidth=1.5, label='Daily close')
    for window, color in ((50, '#9a592e'), (200, '#675389')):
        values = frame[f'sma_{window}']
        if values.notna().any():
            price.plot(sessions, values, color=color, linewidth=1.1, label=f'{window}-session SMA')
    price.legend(loc='best', frameon=False, fontsize=8)
    price.set_ylabel('Close (USD)')
    date_locator = AutoDateLocator(minticks=3, maxticks=8)
    price.xaxis.set_major_locator(date_locator)
    price.xaxis.set_major_formatter(ConciseDateFormatter(date_locator))
    if has_rsi:
        momentum = axes[1]
        momentum.plot(sessions, frame['rsi_14'], color='#675389', linewidth=1)
        momentum.set_ylim(0, 100)
        momentum.set_yticks([30, 70])
        momentum.set_ylabel('14-session RSI')
        momentum.set_xlim(price.get_xlim())
        momentum.tick_params(labelbottom=False)
    x = list(range(len(groups)))
    axis.bar(x, groups['return'], color=['#087c83' if change >= 0 else '#aa5944' for change in groups['return']])
    axis.axhline(0, color='#b8c5c9', linewidth=0.8)
    step = max(1, (len(groups) + 9) // 10)
    positions = x[::step]
    axis.set_xticks(positions, [groups['end_date'].iloc[i] for i in positions], rotation=30, ha='right')
    axis.yaxis.set_major_formatter(PercentFormatter(xmax=1))
    axis.set_ylabel('Return')
    axis.set_title(f'{interval.capitalize()} open-to-close returns', loc='left', fontsize=9)
    fig.suptitle(f'{title}\n{start} through {end}', x=.08, ha='left', color='#173b48')
    for subplot in axes:
        subplot.spines[['top', 'right']].set_visible(False)
        subplot.set_axisbelow(True)
        subplot.grid(axis='y', color='#e2ebef', linewidth=0.65)
    with BytesIO() as image:
        fig.savefig(image, format='png')
        return {'alt': f'{title} between {start} and {end}, including price, available indicators and {interval} returns.',
                'png_base64': b64encode(image.getvalue()).decode()}


def period_report(ticker, start, end, interval):
    evidence = {'source': SOURCE, 'cutoff': CUTOFF, 'ticker': ticker,
                'start_date': start, 'end_date': end, 'interval': interval}
    try:
        valid = (ticker in ALLOWED_TICKERS and interval in FREQUENCIES
                 and date.fromisoformat(start).isoformat() == start
                 and date.fromisoformat(end).isoformat() == end
                 and HISTORY_START <= start <= end <= CUTOFF)
    except ValueError:
        valid = False
    if not valid:
        return f'Choose an allowed ticker and a date range from {HISTORY_START} through {CUTOFF}.', {
            **evidence, 'status': 'no_match',
        }, None

    import pandas as pd
    import numpy as np
    from rag.historical_stats import historical_window, maximum_drawdown, annualized_volatility

    uri = os.getenv('MONGODB_URI')
    if not uri:
        return 'The historical database is unavailable, so I can’t calculate this report.', {
            **evidence, 'status': 'unavailable',
        }, None
    try:
        rows = list(database(uri)['historical_prices'].find(
            {'ticker': ticker, 'date': {'$gte': start, '$lte': end}},
            {'_id': 0, 'date': 1, 'open': 1, 'high': 1, 'low': 1, 'close': 1, 'volume': 1},
        ).sort('date', 1))
        if not rows:
            return 'No trading sessions were found for that stock and date range.', {**evidence, 'status': 'no_match'}, None
        frame = historical_window(pd.DataFrame(rows), start, end)
        ohlv = frame[['open', 'high', 'low', 'volume']]
        if (len(frame) != len(rows) or not np.isfinite(ohlv.to_numpy(dtype=float)).all()
                or (ohlv[['open', 'high', 'low']] <= 0).any().any()
                or (ohlv['volume'] < 0).any()):
            raise ValueError('Invalid historical OHLCV record.')
        periods = pd.to_datetime(frame['date']).dt.to_period(FREQUENCIES[interval])
        groups = frame.groupby(periods, sort=True).agg(
            start_date=('date', 'first'), end_date=('date', 'last'), opening=('open', 'first'),
            closing=('close', 'last'), high=('high', 'max'), low=('low', 'min'),
            volume=('volume', 'sum'), sessions=('close', 'size'),
        )
        groups['move'] = groups['closing'] - groups['opening']
        groups['return'] = groups['move'] / groups['opening']
        absolute_move = float(groups['move'].abs().mean())
        absolute_return = float(groups['return'].abs().mean())
        average_return = float(groups['return'].mean())
        period_return = float(frame['close'].iloc[-1] / frame['open'].iloc[0] - 1)
        drawdown = maximum_drawdown(frame, start, end) if len(frame) >= 2 else None
        volatility = annualized_volatility(frame, start, end) if len(frame) >= 3 else None
        add_indicators(frame)
    except Exception as error:
        logger.warning('Atlas period report unavailable (%s)', type(error).__name__)
        return 'I couldn’t verify the historical OHLCV rows to calculate this report.', {
            **evidence, 'status': 'unavailable',
        }, None

    lines = [
        f'{ticker} {interval} movement · {start} to {end}', '',
        f'Average absolute move: ${absolute_move:,.2f} ({absolute_return:.2%}) across {len(groups)} periods. '
        f'Average signed return: {average_return:+.2%}. First open to final close: {period_return:+.2%}.', '',
        'Trading dates · first open → final close · move · return · volume',
    ]
    if len(groups) > 15:
        lines.append('Showing the last 15 periods. Summary and chart cover the entire range.')
    for row in groups.tail(15).to_dict('records'):
        lines.append(f"• {row['start_date']}–{row['end_date']} · ${row['opening']:,.2f} → ${row['closing']:,.2f}"
                     f" · {row['move']:+.2f} USD · {row['return']:+.2%} · {row['volume']:,.0f} shares")
    lines.extend(['', f"Period range: ${frame['low'].min():,.2f}–${frame['high'].max():,.2f}. "
                  f"Average daily volume: {frame['volume'].mean():,.0f} shares across {len(frame)} sessions. "
                  f"Average {interval} volume: {groups['volume'].mean():,.0f} shares."])
    if drawdown:
        lines.append(f"Maximum daily-close drawdown: {drawdown['value']:.2%} "
                     f"({drawdown['peak_date']} to {drawdown['trough_date']}).")
    if volatility:
        lines.append(f"Annualized daily-close volatility: {volatility['value']:.2%}.")
    latest = frame.iloc[-1]
    close_return = float(latest['close'] / frame['close'].iloc[0] - 1)
    lines.extend(['', 'Closing-price trend and technical indicators',
                  f"• First to final close: {close_return:+.2%}. Final close: "
                  f"${latest['close']:,.2f} on {latest['date']}."])
    indicators = {}
    for window in (50, 200):
        level = latest[f'sma_{window}']
        if pd.notna(level):
            difference = float(latest['close'] / level - 1)
            lines.append(f'• {window}-session SMA: ${level:,.2f}. The final close was '
                         f'{abs(difference):.2%} {"above" if difference >= 0 else "below"} that average.')
            indicators[f'sma_{window}'] = float(level)
    if pd.notna(latest['rsi_14']):
        rsi = float(latest['rsi_14'])
        momentum = 'above 70' if rsi > 70 else 'below 30' if rsi < 30 else 'between the 30 and 70 reference levels'
        lines.append(f'• 14-session Wilder RSI: {rsi:.1f}, {momentum}. This describes momentum as of the final close.')
        indicators['rsi_14'] = rsi
    lines.extend(['', 'Movement is the last close minus the first open in each period. '
                  'Average absolute movement measures magnitude and average signed return measures direction. '
                  'Periods at the edges include only trading sessions inside the selected range. Returns exclude dividends.',
                  'Source: MongoDB historical_prices (Yahoo Finance daily OHLCV, USD).'])
    evidence.update(status='available', observations=len(frame), periods=len(groups),
                    average_absolute_move=absolute_move, average_absolute_return=absolute_return,
                    average_signed_return=average_return, first_open_to_last_close_return=period_return,
                    first_to_last_close_return=close_return, indicators=indicators)
    try:
        chart = movement_chart(frame, groups, ticker, start, end, interval)
    except (ImportError, OSError, RuntimeError, ValueError) as error:
        logger.warning('Historical movement chart unavailable (%s)', type(error).__name__)
        chart = None
        lines.append('The figures are available, but the chart could not be rendered.')
    return '\n'.join(lines), evidence, chart
