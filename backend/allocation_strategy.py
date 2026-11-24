"""Compare long-only sizing rules on the frozen, pre-holdout price history."""
from decimal import Decimal
from functools import lru_cache

import numpy as np

from backend.settings import ROOT, load_parameters
from rag import CUTOFF
from scripts.validation import read_prices_csv, validate_prices

METHODS = (
    'Capped equal weight', 'RAG downside weighting', 'Inverse volatility',
    'Correlation-aware defensive weighting', 'Risk-adjusted momentum',
)
# Drawdown penalties in the walk-forward score. Low risk also gives the worst year more weight.
PENALTIES = {'low': (2.0, .50), 'medium': (1.0, .35), 'high': (.50, .25)}


@lru_cache(maxsize=1)
def closing_history():
    config, _ = load_parameters()
    prices, _ = validate_prices(read_prices_csv(ROOT / 'historical_prices.csv'), config)
    closes = prices.pivot(index='date', columns='ticker', values='close').sort_index()
    if closes.index[-1] != CUTOFF:
        raise ValueError('Sizing history does not match the retrieval cutoff.')
    return closes


def sizing_rules(closes, risk_power):
    recent = closes.tail(253)
    returns = recent.pct_change().dropna()
    volatility = returns.std() * np.sqrt(252)
    drawdown = (closes / closes.cummax() - 1).min()
    downside = ((closes.pct_change().std() * np.sqrt(252) - drawdown) / 2).clip(lower=.01)
    rag_style = (1 + .15 * (closes.iloc[-1] / closes.iloc[0] - 1).clip(-1, 1)) / downside ** risk_power

    # Shrink pairwise correlations halfway toward zero to reduce sensitivity to noisy estimates.
    correlation = returns.corr().fillna(0).clip(lower=0)
    overlap = .5 * (correlation.to_numpy() - np.diag(correlation.to_numpy().diagonal())).sum(axis=1)
    inverse_vol = volatility.clip(lower=.01) ** -risk_power
    momentum = .5 * (recent.iloc[-1] / recent.iloc[0] + recent.iloc[-1] / recent.iloc[-127]) - 1
    strength = 1 + .25 * (momentum / volatility.clip(lower=.01)).clip(-1, 1)
    return (volatility * 0 + 1, rag_style, inverse_vol, inverse_vol / (1 + overlap), inverse_vol * strength)


def portfolio_stats(closes, amounts, budget):
    """Price-only buy-and-hold path with residual cash at zero interest."""
    weights = np.array([float(amounts.get(ticker, 0) / budget) for ticker in closes.columns])
    path = (closes / closes.iloc[0]).to_numpy() @ weights + (1 - weights.sum())
    return float(path[-1] - 1), float(np.min(path / np.maximum.accumulate(path) - 1))


def rank_strategies(allowed, risk, risk_power, rag_weights, simulate, budget):
    """Score three calendar-year windows, sizing with only data known at each window's start."""
    closes = closing_history().loc[:, allowed]
    end_year = int(CUTOFF[:4])
    folds = [[] for _ in METHODS]
    for year in range(end_year - 2, end_year + 1):
        train = closes.loc[closes.index < str(year)]
        test = closes.loc[(closes.index >= str(year)) & (closes.index < str(year + 1))]
        annual_path = closes.loc[train.index[-1]:test.index[-1]]
        train_returns = train.pct_change()
        volatility = train_returns.std() * np.sqrt(252)
        drawdown = (train / train.cummax() - 1).min()
        risky = set(volatility.index[(volatility >= .50) | (drawdown <= -.60)])
        for values, results in zip(sizing_rules(train, risk_power), folds):
            weights = {ticker: Decimal(str(value)) for ticker, value in values.items()}
            results.append(portfolio_stats(annual_path, simulate(weights, risky), budget))

    final_rules = [dict((ticker, Decimal(str(value))) for ticker, value in values.items())
                   for values in sizing_rules(closes, risk_power)]
    final_rules[1] = rag_weights
    penalty, worst_share = PENALTIES[risk]
    candidates = []
    for method, weights, results in zip(METHODS, final_rules, folds):
        returns, drawdowns = zip(*results)
        scores = [gain + penalty * drawdown for gain, drawdown in results]
        score = (1 - worst_share) * float(np.mean(scores)) + worst_share * min(scores)
        candidates.append((weights, {
            'method': method, 'score': round(score, 6),
            'average_price_return': round(float(np.mean(returns)), 6),
            'worst_drawdown': round(min(drawdowns), 6),
        }))
    return sorted(candidates, key=lambda candidate: candidate[1]['score'], reverse=True)
