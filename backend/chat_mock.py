"""Deterministic scripted conversational fixture; no market data or network."""
from decimal import Decimal, ROUND_DOWN
import json
import re

EXPLANATIONS = {
    'MSFT': ('Microsoft', 'Enterprise software and cloud businesses give this hypothetical position a different business mix from vehicle manufacturing.', ['Technology concentration', 'Competition and valuation risk']),
    'AMZN': ('Amazon', 'Commerce and cloud operations illustrate different business drivers within the allowed universe.', ['Margin pressure', 'Competition and consumer demand']),
    'JPM': ('JPMorgan Chase', 'Banking introduces a financial-business exposure alongside technology and consumer businesses.', ['Credit losses', 'Interest-rate and economic-cycle risk']),
    'TSLA': ('Tesla', 'Vehicle manufacturing and energy businesses offer a different hypothetical growth exposure.', ['Demand and pricing competition', 'Execution and valuation volatility']),
    'AAPL': ('Apple', 'Devices and services illustrate consumer technology exposure.', ['Product and supply-chain risk', 'Technology concentration']),
}


def make_portfolio(conditions: dict, cash_percentage: float) -> dict:
    budget = Decimal(str(conditions['budget_usd']))
    weight = min(Decimal(str(conditions['max_single_stock_weight'])),
                 (Decimal(100) - Decimal(str(cash_percentage))) / 500)
    amount = (budget * weight).quantize(Decimal('0.01'), rounding=ROUND_DOWN)
    stocks = [{'ticker': ticker, 'amount_usd': float(amount),
               'allocation_percentage': float(amount / budget * 100),
               'investment_reason': 'Simulated example: ' + EXPLANATIONS[ticker][1],
               'key_risks': EXPLANATIONS[ticker][2]}
              for ticker in conditions['allowed_tickers']] if amount > 0 else []
    return {'stocks': stocks, 'remaining_cash': float(budget - amount * len(stocks))}


def scripted_reply(messages: list[dict]) -> dict:
    context = json.loads(messages[1]['content'])
    text = messages[-1]['content'].lower()
    conditions = context['conditions']
    portfolio = context['current_portfolio']
    result = {'assistant_message': '', 'portfolio': None}
    def say(message):
        result['assistant_message'] = 'Simulated response · ' + message
        return result
    symbols = [
        ticker for ticker, (name, _, _) in EXPLANATIONS.items()
        if re.search(r'\b' + re.escape(ticker.lower()) + r'\b', text) or name.lower() in text
    ]
    if not symbols and not re.search(
        r'\b(?:stocks?|shares?|invest\w*|portfolios?|allocat\w*|cash|risk\w*|diversif\w*|'
        r'dividends?|volatility|drawdown|budgets?|horizon|caps?|etfs?|bonds?|returns?|'
        r'nvda|nvidia|googl|bitcoin|crypto)\b|\$\s*\d|first two recommendations', text
    ):
        return say('I can help with stocks and investing. Please ask an investment-related question.')
    if 'diversif' in text and 'recommend' not in text:
        return say('Diversification means spreading exposure across investments with different sources of risk. Holding several stocks in the same industry may still leave a portfolio concentrated.')
    if 'drawdown' in text or 'volatility' in text:
        return say('Volatility measures how much prices fluctuate. Drawdown measures a decline from an earlier peak. Neither tells you the size of a future loss.')
    if len(symbols) == 1 and not re.search(r'\b(?:recommend\w*|portfolio|allocat\w*|reduce|cash|compare|why)\b', text):
        ticker = symbols[0]
        name, explanation, risks = EXPLANATIONS[ticker]
        return say(f'{name} ({ticker}): {explanation} Key risks include {", ".join(risks)}.')
    if not conditions:
        missing = [label for field, label in (
            ('budget_usd','budget in USD'), ('risk_preference','risk preference (low, medium or high)'),
            ('investment_horizon_months','investment horizon in months or years'),
            ('max_single_stock_weight','maximum single-stock allocation percentage'))
            if field not in context['custom_preferences']]
        return say('To build your separate custom scenario, please tell me your ' + ', '.join(missing) + '. I will not assume these preferences.')
    if re.search(r'\b(nvda|nvidia|googl|bitcoin|crypto)\b', text):
        return say('Our hypothetical universe is limited to MSFT, AMZN, JPM, TSLA and AAPL. I cannot add that asset to this portfolio.')
    if context['profile_id'] and re.search(r'(different budget|change my budget|increase my budget)', text):
        return say('This conversation keeps the frozen profile budget and caps. Choose Custom scenario in the profile selector to explore different investor conditions separately.')
    if any(word in text for word in ('live price','current price','today','2025 return','holdout')):
        return say('I have no live market or holdout-price feed. This is a retrospective educational demo, not a forecast or an executed trade.')
    if 'risk' in text:
        tickers = (', '.join(stock['ticker'] for stock in portfolio['stocks']) or 'cash only') if portfolio else 'the restricted five-stock universe'
        return say(f'Your current hypothetical portfolio ({tickers}) can lose value. Individual stocks face business and valuation risks; several share technology and growth exposure. Cash reduces stock exposure but has inflation and opportunity costs. A position cap does not guarantee safety.')
    if any(word in text for word in ('compare','instead of','versus',' vs ')):
        symbols = [ticker for ticker, (name, _, _) in EXPLANATIONS.items()
                   if ticker.lower() in text or name.lower() in text]
        if len(symbols) < 2 and portfolio:
            symbols = [s['ticker'] for s in portfolio['stocks'][:2]]
        if len(symbols) < 2:
            return say('Which two stocks would you like to compare? There are fewer than two positions in the current portfolio.')
        a,b=symbols[:2]
        return say(f'{a}: {EXPLANATIONS[a][1]} {b}: {EXPLANATIONS[b][1]} Neither is guaranteed safer or better. Your {conditions["risk_preference"]}-risk preference and {conditions["max_single_stock_weight"]*100:g}% per-stock cap still apply. This explanation does not change your allocation.')
    if 'reduce' in text and portfolio:
        symbols = [ticker for ticker,(name,_,_) in EXPLANATIONS.items() if ticker.lower() in text or name.lower() in text]
        percentage = re.search(r'(?:to|at)\s*(\d+(?:\.\d+)?)\s*%',text)
        if len(symbols)!=1 or not percentage:
            return say('What allocation percentage would you like, and for which ticker? Please name both so I do not change the wrong position. The current portfolio stays unchanged.')
        ticker=symbols[0]
        revised=json.loads(json.dumps(portfolio))
        stock=next((s for s in revised['stocks'] if s['ticker']==ticker),None)
        weight=Decimal(percentage.group(1))/100
        if stock is None or weight > Decimal(str(stock['allocation_percentage']))/100:
            return say('That is not a reduction of a current position. Please name an existing ticker and a smaller percentage.')
        budget=Decimal(str(conditions['budget_usd']))
        amount=(budget*weight).quantize(Decimal('0.01'),rounding=ROUND_DOWN)
        previous=Decimal(str(stock['amount_usd']))
        stock['amount_usd']=float(amount)
        stock['allocation_percentage']=float(amount/budget*100)
        revised['remaining_cash']=float(Decimal(str(revised['remaining_cash']))+previous-amount)
        result['portfolio']=revised
        return say(f'This hypothetical revision reduces {ticker} to {stock["allocation_percentage"]:g}% and leaves the difference in cash. Other positions and your active constraints are unchanged.')
    if any(word in text for word in ('why','explain','that stock')) and portfolio:
        ticker = next((t for t,(name,_,_) in EXPLANATIONS.items() if t.lower() in text or name.lower() in text),None)
        if not ticker and len(portfolio['stocks']) == 1:
            ticker = portfolio['stocks'][0]['ticker']
        if not ticker and 'first' in text and portfolio['stocks']:
            ticker = portfolio['stocks'][0]['ticker']
        if not ticker:
            return say('Which position do you mean? Please name the stock or say “the first recommendation”; your current portfolio is unchanged.')
        return say(f'{ticker}: {EXPLANATIONS[ticker][1]} Key risks include {", ".join(EXPLANATIONS[ticker][2])}. Its allocation remains subject to your active profile cap. No allocation has changed.')
    if 'cash' in text and context['cash_target_percentage'] is None:
        return say('What percentage of the initial budget would you like to keep in cash? For example, “Keep 40% in cash.”')
    if not any(word in text for word in ('recommend','portfolio','allocat','invest','cash','suggest')):
        return say('I can explain the current positions, compare the first two recommendations, discuss risks, or explore a cash percentage. What would you like to explore next?')
    target = context['cash_target_percentage']
    if target is None:
        advanced = 'DECISION PROCESS' in messages[0]['content']
        target = {'low': 50.0, 'medium': 30.0, 'high': 10.0}[conditions['risk_preference']] if advanced else 20.0
    result['portfolio'] = make_portfolio(conditions,target)
    actual = result['portfolio']['remaining_cash'] / conditions['budget_usd'] * 100
    return say(f'Here is a hypothetical allocation for your {conditions["budget_usd"]:,.0f} USD budget, {conditions["risk_preference"]} risk preference and {conditions["investment_horizon_months"]}-month horizon. Each stock stays within the {conditions["max_single_stock_weight"]*100:g}% cap. Cash is {actual:g}% of the initial budget. These scripted amounts illustrate the interface; they are not GPT-4o recommendations or trades.')
