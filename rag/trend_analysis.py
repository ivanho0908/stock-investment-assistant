"""Calculate and chart a stock's calendar-year trend using verified daily closes."""
from base64 import b64encode
from io import BytesIO
import os
import re

from rag import CUTOFF, HISTORY_START
from rag.mongo_store import database, logger, stock_mentions
from rag.price_lookup import SOURCE

TREND = re.compile(r'\b(?:analy[sz]\w*|trend\w*|performance)\b', re.I)
VISUAL = re.compile(r'\b(?:vis(?:ua|u)li[sz]\w*|visually|chart\w*|plot\w*|graph\w*)\b', re.I)
YEAR = re.compile(r'\b(?:19|20)\d{2}\b')


def trend_chart(frame, ticker: str, year: str, drawdown: dict) -> dict:
    import pandas as pd
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.dates import DateFormatter, MonthLocator
    from matplotlib.figure import Figure
    from matplotlib.ticker import PercentFormatter, StrMethodFormatter

    title = f'{ticker} daily close and drawdown · {year}'
    dates = pd.to_datetime(frame['date'])
    closes = frame['close']
    declines = closes / closes.cummax() - 1
    figure = Figure(figsize=(9.0, 4.7), dpi=115, layout='constrained', facecolor='#ffffff')
    FigureCanvasAgg(figure)
    price, risk = figure.subplots(2, 1, sharex=True, height_ratios=(3, 1))
    figure.suptitle(title, x=0.07, ha='left', color='#173b48', weight='bold')
    price.plot(dates, closes, color='#087c83', linewidth=1.8)
    price.scatter(pd.to_datetime([drawdown['peak_date'], drawdown['trough_date']]),
                  [drawdown['peak_close'], drawdown['trough_close']], zorder=3, color='#a75038', s=22)
    price.set_ylabel('Close (USD)')
    price.yaxis.set_major_formatter(StrMethodFormatter('${x:,.0f}'))
    risk.fill_between(dates, declines, 0, color='#a75038', alpha=0.28)
    risk.set_ylabel('Drawdown')
    risk.yaxis.set_major_formatter(PercentFormatter(xmax=1, decimals=0))
    risk.xaxis.set_major_locator(MonthLocator(interval=2))
    risk.xaxis.set_major_formatter(DateFormatter('%b'))
    price.set_xlim(dates.iloc[0], dates.iloc[-1])
    for axis in (price, risk):
        axis.spines[['top', 'right']].set_visible(False)
        axis.grid(axis='y', color='#e2ebef', linewidth=0.65)
    with BytesIO() as image:
        figure.savefig(image, format='png')
        encoded = b64encode(image.getvalue()).decode('ascii')
    return {'alt': title + '; closing prices above and decline from the running peak below.',
            'png_base64': encoded}


def historical_trend_reply(question: str, history: list[dict]) -> tuple[str, dict, dict | None] | None:
    visual = bool(VISUAL.search(question))
    analysis = bool(TREND.search(question))
    if not (visual or analysis):
        return None
    tickers = stock_mentions(question)
    years = list(dict.fromkeys(YEAR.findall(question)))
    chart_follow_up = visual and not (tickers or years)
    if chart_follow_up:
        for message in reversed(history[-8:]):
            prior = message.get('historical_evidence', {})
            chart = message.get('chart')
            if prior.get('trend_year') and prior.get('ticker') and chart:
                return (f"{prior['ticker']} price and drawdown chart for {prior['trend_year']}.",
                        prior, chart)
            if prior.get('interval') and prior.get('ticker') and chart:
                return (f"{prior['ticker']} {prior['interval']} movement chart for the preceding report.",
                        prior, chart)
    if not tickers or not years:
        for message in reversed(history[-8:]):
            prior = message.get('historical_evidence', {})
            if not tickers:
                tickers = stock_mentions(message['content']) or ([prior['ticker']] if prior.get('ticker') else [])
            if not years:
                years = ([prior['trend_year']] if prior.get('trend_year') else
                         list(dict.fromkeys(YEAR.findall(message['content']))) if TREND.search(message['content']) else [])
            if tickers and years:
                break
    if (not years or not tickers) and not visual:
        return None
    evidence = {'source': SOURCE, 'cutoff': CUTOFF}
    if len(tickers) != 1 or len(years) != 1:
        return 'Please give one stock and one calendar year for the price trend and chart.', {
            **evidence, 'status': 'needs_clarification',
        }, None

    ticker, year = tickers[0], years[0]
    start, end = f'{year}-01-01', f'{year}-12-31'
    evidence.update(ticker=ticker, trend_year=year)
    if start < HISTORY_START or end > CUTOFF:
        return f'The historical dataset covers {HISTORY_START} through {CUTOFF}. It has no full-year series for {year}.', {
            **evidence, 'status': 'no_match',
        }, None
    uri = os.getenv('MONGODB_URI')
    if not uri:
        return 'The historical price database is unavailable, so I can’t verify the trend or make a chart.', {
            **evidence, 'status': 'unavailable',
        }, None

    import pandas as pd
    from rag.historical_stats import annualized_volatility, maximum_drawdown, price_return

    try:
        rows = list(database(uri)['historical_prices'].find(
            {'ticker': ticker, 'date': {'$gte': start, '$lte': end}},
            {'_id': 0, 'date': 1, 'close': 1},
        ).sort('date', 1))
        if len(rows) < 3:
            return f'The database has too few daily closes for {ticker} in {year} to calculate the trend.', {
                **evidence, 'status': 'insufficient',
            }, None
        daily = pd.DataFrame.from_records(rows)
        if not daily['date'].between(start, end).all():
            raise ValueError('Atlas returned an out-of-period close.')
        returns = price_return(daily, start, end)
        volatility = annualized_volatility(daily, start, end)
        drawdown = maximum_drawdown(daily, start, end)
    except Exception as error:
        logger.warning('Atlas trend lookup unavailable (%s)', type(error).__name__)
        return 'I couldn’t verify the historical price series from the database. A trend and chart are unavailable right now.', {
            **evidence, 'status': 'unavailable',
        }, None

    low = daily.loc[daily['close'].idxmin()]
    high = daily.loc[daily['close'].idxmax()]
    periods = pd.to_datetime(daily['date']).dt.quarter
    previous = returns['start_close']
    quarters = []
    for quarter, rows in daily.groupby(periods, sort=True):
        final = float(rows['close'].iloc[-1])
        quarters.append({'quarter': int(quarter), 'price_return': final / previous - 1,
                         'end_close': final, 'end_date': rows['date'].iloc[-1]})
        previous = final
    strongest = max(quarters, key=lambda quarter: quarter['price_return'])
    weakest = min(quarters, key=lambda quarter: quarter['price_return'])
    direction = 'rose' if returns['value'] > 0 else 'fell' if returns['value'] < 0 else 'was flat'
    quarter_lines = '\n'.join(
        f"• Q{q['quarter']}: {q['price_return']:+.2%} · ${q['end_close']:,.2f} close on {q['end_date']}"
        for q in quarters
    )
    answer = (
        f"{ticker} stock trend · {year}\n\n"
        f"The stock {direction} {abs(returns['value']):.2%} from the first to the last trading close, "
        f"moving from ${returns['start_close']:,.2f} on {returns['actual_start_date']} "
        f"to ${returns['end_close']:,.2f} on {returns['actual_end_date']}. "
        f"The strongest quarter by price return was Q{strongest['quarter']} and the weakest was Q{weakest['quarter']}.\n\n"
        f"Quarter-by-quarter\n{quarter_lines}\n\n"
        f"Risk and price range\n"
        f"• Lowest close: ${low['close']:,.2f} on {low['date']}. Highest close: ${high['close']:,.2f} on {high['date']}.\n"
        f"• Maximum drawdown: {drawdown['value']:.2%}, from the {drawdown['peak_date']} peak "
        f"to the {drawdown['trough_date']} trough. The drawdown is measured within {year}.\n"
        f"• Annualized daily volatility: {volatility['value']:.2%}. "
        f"This measures price variability over {returns['price_observations']} trading sessions.\n\n"
        f"Source: {SOURCE}. Q1 starts at the first {year} close. Later quarters start at the previous "
        f"quarter’s last close. Returns exclude dividends and describe this historical period."
    )
    evidence.update(status='available', observations=returns['price_observations'],
                    start_date=returns['actual_start_date'], last_date=returns['actual_end_date'],
                    price_return=returns['value'], annualized_volatility=volatility['value'],
                    maximum_drawdown=drawdown, quarters=quarters)
    try:
        chart = trend_chart(daily, ticker, year, drawdown)
    except (ImportError, OSError, RuntimeError, ValueError) as error:
        logger.warning('Historical chart rendering unavailable (%s)', type(error).__name__)
        chart = None
        answer += '\n\nThe chart could not be rendered. The figures above are from the database.'
    if chart_follow_up and chart:
        answer = f'{ticker} price and drawdown chart for {year}.'
    return answer, evidence, chart
