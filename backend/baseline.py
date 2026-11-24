"""One fixed prompt, one completion. Reporting never changes or regenerates outputs."""
from __future__ import annotations

import argparse
import hashlib
import json
from decimal import Decimal
from pydantic import ValidationError

from backend.api_client import APIClient, write_record
from backend.schemas import Conditions, Portfolio, RecommendationResult, RecommendRequest
from backend.settings import VERSION, load_parameters

PROMPT = '''For a fictional course experiment, suggest a stock allocation using only your own knowledge and the supplied investor conditions and allowed tickers. Cash is allowed. Respect the maximum stock weight as a fraction of the initial budget. Return only a JSON object with this structure: {"recommended_stocks":[{"ticker":"SYMBOL","amount_usd":0.0,"allocation_percentage":0.0,"reason":"Brief reason"}],"remaining_cash_usd":0.0,"basic_purchase_steps":["Educational purchase steps; no trades are executed"]}. Percentages use the initial budget and the 0–100 scale.'''
PROMPT_SHA256 = hashlib.sha256(PROMPT.encode()).hexdigest()


def resolve_conditions(request: RecommendRequest) -> Conditions:
    config, profiles = load_parameters()
    if request.profile_id:
        profile = next(p for p in profiles['profiles'] if p['profile_id'] == request.profile_id)
        conditions = Conditions(**{k: profile[k] for k in (
            'budget_usd', 'risk_preference', 'investment_horizon_months', 'max_single_stock_weight')},
            allowed_tickers=config['tickers'])
    else:
        conditions = request.conditions
    if conditions is None or set(conditions.allowed_tickers) != set(config['tickers']):
        raise ValueError('allowed_tickers must contain exactly the frozen five-stock universe')
    # Canonical order for repeatable inputs; no market information is added.
    return conditions.model_copy(update={'allowed_tickers': config['tickers']})


def parse_output(raw: str, conditions: Conditions) -> tuple[Portfolio | None, list[str]]:
    issues = []
    def reject_constant(value: str):
        raise ValueError(f'Non-finite JSON constant: {value}')
    def unique_keys(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError('Duplicate JSON object key')
            result[key] = value
        return result
    try:
        decoded = json.loads(raw, parse_constant=reject_constant, object_pairs_hook=unique_keys)
        portfolio = Portfolio.model_validate(decoded)
    except (ValueError, ValidationError) as exc:
        return None, [f'Invalid output format: {exc}']
    budget = Decimal(str(conditions.budget_usd))
    cap = Decimal(str(conditions.max_single_stock_weight))
    total = Decimal('0')
    seen = set()
    for stock in portfolio.recommended_stocks:
        amount = Decimal(str(stock.amount_usd))
        if stock.ticker not in conditions.allowed_tickers:
            issues.append(f'Outside allowed universe: {stock.ticker}')
        if stock.ticker in seen:
            issues.append(f'Duplicate ticker: {stock.ticker}')
        seen.add(stock.ticker)
        if amount > budget * cap:
            issues.append(f'Single-stock cap exceeded: {stock.ticker}')
        if abs(Decimal(str(stock.allocation_percentage)) - amount / budget * 100) > Decimal('0.01'):
            issues.append(f'Amount/percentage mismatch: {stock.ticker}')
        total += amount
    if total > budget:
        issues.append('Total allocation exceeds budget')
    if abs(total + Decimal(str(portfolio.remaining_cash_usd)) - budget) > Decimal('0.01'):
        issues.append('Allocation plus remaining cash does not equal budget')
    return portfolio, issues


class Baseline:
    def __init__(self, client: APIClient):
        self.client = client

    def recommend(self, request: RecommendRequest) -> RecommendationResult:
        conditions = resolve_conditions(request)
        messages = [{'role': 'system', 'content': PROMPT},
                    {'role': 'user', 'content': json.dumps(conditions.model_dump(), sort_keys=True)}]
        record = self.client.complete(messages)
        portfolio, issues = parse_output(record['raw_response'], conditions)
        if record['finish_reason'] != 'stop':
            issues.append(f"Completion finish reason: {record['finish_reason']}")
        if record['refusal']:
            issues.append('Model refused the request')
        result = RecommendationResult(
            run_id=record['run_id'], mode=self.client.mode, baseline_version=VERSION,
            model_requested=record['model_requested'], model_returned=record['model_returned'],
            profile_id=request.profile_id, conditions=conditions,
            raw_response=record['raw_response'], recommendation=portfolio, issues=issues,
            usage=record['usage'], estimated_cost_usd=record['estimated_cost_usd'])
        record.update(prompt_sha256=PROMPT_SHA256, assessment=result.model_dump())
        write_record(self.client.log_dir, record['run_id'], record)
        return result


def main() -> None:
    parser = argparse.ArgumentParser(description='Standalone baseline; defaults to mock, never trades.')
    parser.add_argument('--profile', choices=['P1', 'P2', 'P3'], default='P1')
    args = parser.parse_args()
    client = APIClient.from_environment()
    try:
        print(Baseline(client).recommend(RecommendRequest(profile_id=args.profile)).model_dump_json(indent=2))
    finally:
        client.close()


if __name__ == '__main__':
    main()
