"""Evidence-based, deterministic allocations for the Advanced chat experiment."""
from decimal import Decimal, ROUND_DOWN

from backend.allocation_strategy import rank_strategies
from backend.chat_intent import ALLOCATION, EXPLANATION, TILT
from rag.mongo_store import allocation_context, stock_mentions

POLICY = {
    'low': ('Safe', Decimal('.30'), Decimal('.08'), 2.0),
    'medium': ('Normal', Decimal('.20'), Decimal('.15'), 1.0),
    'high': ('Risky', Decimal('.10'), Decimal('.25'), 0.5),
}
CENT = Decimal('.01')


def split_weights(weights, ceilings, total):
    """Allocate the stock budget proportionally and redistribute at each ceiling."""
    amounts = {}
    pending = dict(weights)
    while pending and total > 0:
        weight_sum = sum(pending.values())
        proposals = {ticker: total * weight / weight_sum for ticker, weight in pending.items()}
        capped = [ticker for ticker, amount in proposals.items() if amount >= ceilings[ticker]]
        if not capped:
            amounts.update(proposals)
            break
        for ticker in capped:
            amount = ceilings[ticker]
            amounts[ticker] = amount
            total -= amount
            del pending[ticker]
    return amounts


def advanced_allocation(question, conditions, current_portfolio, cash_target, *, force=False):
    if EXPLANATION.search(question) and not force:
        return None
    named = stock_mentions(question) if TILT.search(question) else []
    if not (force or ALLOCATION.search(question) or named):
        return None
    if conditions is None:
        return ('To calculate an allocation, I need your budget, risk preference, investment horizon, '
                'and maximum percentage for any one stock. Tell me the missing details or select a fixed profile.', None, None)
    if len(named) > 1:
        return 'Which stock should receive the larger allocation? Please name one ticker.', None, None

    evidence = allocation_context(conditions['allowed_tickers'])
    if not evidence or evidence['status'] != 'available':
        return ('I couldn’t verify a complete historical comparison for the five allowed stocks. '
                'I’m holding back a new allocation until those records are available.', evidence, None)
    metrics = evidence['metrics']
    allowed = conditions['allowed_tickers']
    if set(metrics) != set(allowed):
        return 'The retrieved records did not cover the complete allowed stock list.', evidence, None
    style, cash_floor, high_risk_cap, risk_power = POLICY[conditions['risk_preference']]
    budget = Decimal(str(conditions['budget_usd']))
    cap = Decimal(str(conditions['max_single_stock_weight']))
    horizon = conditions['investment_horizon_months']
    if horizon < 12:
        cash_floor += Decimal('.10')
        high_risk_cap *= Decimal('.75')
    elif horizon >= 36 and conditions['risk_preference'] != 'low':
        cash_floor -= Decimal('.05')
    if cash_target is not None:
        cash_floor = max(cash_floor, Decimal(str(cash_target)) / 100)
    # Exact retrieval limits any stock with elevated full-history risk under every sizing rule.
    rag_weights = {}
    for ticker, data in metrics.items():
        downside = (data['volatility'] + abs(data['drawdown'])) / 2
        return_adjustment = 1 + .15 * max(-1, min(1, data['price_return']))
        rag_weights[ticker] = Decimal(str(return_adjustment / max(downside, .01) ** risk_power))

    def stock_ceilings(risky):
        return {
            ticker: (budget * min(cap, high_risk_cap if ticker in risky else cap))
            .quantize(CENT, rounding=ROUND_DOWN)
            for ticker in allowed
        }

    ceilings = stock_ceilings({
        ticker for ticker, data in metrics.items()
        if data['volatility'] >= .50 or data['drawdown'] <= -.60
    })
    equity = budget * (1 - cash_floor)
    try:
        ranked = rank_strategies(
            allowed, conditions['risk_preference'], risk_power, rag_weights,
            lambda weights, risky: split_weights(weights, stock_ceilings(risky), equity), budget,
        )
    except (OSError, ValueError):
        ranked = [(rag_weights, {'method': 'RAG downside weighting'})]
    weights, selected = ranked[0]
    evidence = {**evidence, 'allocation_selection': {
        'version': 'walk-forward-v1', 'selected': selected['method'],
        'validation_years': [2022, 2023, 2024] if 'score' in selected else [],
        'candidates': [results for _, results in ranked],
        'stock_ceilings_usd': {ticker: float(value) for ticker, value in ceilings.items()},
        'minimum_cash_usd': float(budget * cash_floor),
    }}
    reference = split_weights(weights, ceilings, equity)
    amounts = reference
    tilt_note = ''
    if len(named) == 1:
        ticker = named[0]
        old_positions = (current_portfolio or {}).get('stocks', [])
        old_amount = next((Decimal(str(row['amount_usd'])) for row in old_positions if row['ticker'] == ticker), Decimal(0))
        previous = old_amount if current_portfolio is not None else reference.get(ticker, Decimal(0))
        target = min(ceilings[ticker], equity, max(
            reference.get(ticker, Decimal(0)), previous + budget * Decimal('.03'),
        )).quantize(CENT, rounding=ROUND_DOWN)
        if current_portfolio is not None and target <= previous:
            return (f'I would keep the current portfolio. Increasing {ticker} would exceed the '
                    f'{style.lower()} profile’s risk-adjusted ceiling of ${ceilings[ticker]:,.2f} '
                    'or the available stock budget.', evidence, None)
        amounts = split_weights({name: weight for name, weight in weights.items() if name != ticker},
                                ceilings, equity - target)
        amounts[ticker] = target
        tilt_note = (f'{ticker} moves from ${previous:,.2f} to ${target:,.2f}. '
                     if current_portfolio is not None else f'With your preference, {ticker} is set to ${target:,.2f}. ')
        tilt_note += (f'Its historical volatility was {metrics[ticker]["volatility"]:.2%} and its maximum '
                      f'drawdown was {metrics[ticker]["drawdown"]:.2%}. The modelled ceiling for the stock is '
                      f'${ceilings[ticker]:,.2f}. The remaining stock budget is reallocated using the same risk rules. ')

    selection = evidence['allocation_selection']
    if named:
        selection['tilt_ticker'] = named[0]
        selection['tilt_applied'] = True
    stocks = []
    total = Decimal(0)
    for ticker in sorted(amounts, key=amounts.get, reverse=True):
        amount = amounts[ticker].quantize(CENT, rounding=ROUND_DOWN)
        if amount <= 0:
            continue
        data = metrics[ticker]
        total += amount
        stocks.append({
            'ticker': ticker, 'amount_usd': float(amount),
            'allocation_percentage': float(amount / budget * 100),
            'investment_reason': (
                f'Historical annualized volatility {data["volatility"]:.2%}, maximum drawdown '
                f'{data["drawdown"]:.2%}, and cumulative price return {data["price_return"]:.2%}. '
                f'Sized by {selected["method"].lower()} within the {style.lower()} risk policy. [{data["record_id"]}]'
            ),
            'key_risks': [f'Observed maximum drawdown {data["drawdown"]:.2%}; future losses can be larger.'],
        })
    cash = budget - total
    allocation_lines = '\n'.join(
        f'• {row["ticker"]}: ${row["amount_usd"]:,.2f} ({row["allocation_percentage"]:.2f}%)'
        for row in stocks
    )
    text = (
        f'Hypothetical {style.lower()} allocation for a ${budget:,.2f} budget and {horizon}-month horizon. '
        f'{tilt_note}\n\n{allocation_lines + chr(10) if allocation_lines else ""}'
        f'• Cash: ${cash:,.2f} ({cash / budget:.2%})\n\n'
        f'The calculation compares all five stocks through {evidence["cutoff"]}. '
        f'Sizing rule: {selected["method"]}. The {style.lower()} risk policy limits larger exposures '
        f'to historically volatile stocks and reserves at least {cash_floor:.0%} in cash.'
    )
    if 'score' in selected:
        text += (
            f'\n\nAcross the 2022–2024 walk-forward trials, this rule averaged '
            f'{selected["average_price_return"]:+.2%} in annual price return. Its deepest trial drawdown '
            f'was {selected["worst_drawdown"]:.2%}. These trials model the sizing rule before any '
            'stock preference, with idle cash earning zero and excluding dividends, fees, and taxes. '
            'The figures describe historical trials.'
        )
    else:
        text += ' The daily-price comparison was unavailable, so sizing uses the verified stock summaries.'
    if evidence.get('atlas_status'):
        text += '\n\nData source: verified local historical snapshot.'
    return text, evidence, {'stocks': stocks, 'remaining_cash': float(cash)}


def allocation_issues(portfolio, evidence):
    """Verify the risk-adjusted limits separately from the generic chat schema checks."""
    policy = evidence['allocation_selection']
    issues = []
    if Decimal(str(portfolio.remaining_cash)) < Decimal(str(policy['minimum_cash_usd'])):
        issues.append('The Advanced cash floor was not met.')
    for row in portfolio.stocks:
        limit = policy['stock_ceilings_usd'].get(row.ticker, 0)
        if not 0 < row.amount_usd <= limit:
            issues.append(f'Advanced position ceiling violated for {row.ticker}.')
    return issues
