"""Read accepted chat portfolios and prepare a reproducible simulation setup."""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_DOWN
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import Field

from backend.schemas import StrictSchema
from backend.evaluation_results import RESULT_FILE, evaluation_row, save_evaluation
from backend.settings import ROOT, load_parameters
from scripts.simulation_data import END, PRICE_FILE, START, load_simulation_prices

router = APIRouter(prefix='/api', tags=['Portfolio Simulation'])
HKT = ZoneInfo('Asia/Hong_Kong')
CENT = Decimal('.01')


class SimulationSetup(StrictSchema):
    portfolio_id: str
    amount_usd: float = Field(ge=.01, le=1_000_000_000)
    months: int = Field(ge=1, le=1200)


def portfolio_snapshot(response: dict, timestamp: str, model: str | None = None) -> dict:
    generated = datetime.fromisoformat(timestamp)
    if generated.tzinfo is None:
        raise ValueError('A portfolio timestamp must include a timezone.')
    return {
        'portfolio_id': str(UUID(response['run_id'])),
        'generated_at_hkt': generated.astimezone(HKT).isoformat(),
        'variant': response.get('variant') or 'baseline',
        'mode': response['mode'],
        'model': model,
        'profile_id': response.get('profile_id'),
        'conditions': response['conditions'],
        'portfolio': response['portfolio'],
    }


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding='utf-8'))


def saved_portfolios(directory: Path) -> list[dict]:
    """Read new snapshots and recover older accepted allocations with known timestamps."""
    message_times = {}
    for path in (directory / 'conversations').glob('*.json'):
        try:
            messages = read_json(path).get('messages', [])
            message_times.update({message['run_id']: message['timestamp_utc'] for message in messages
                                  if message.get('role') == 'assistant'
                                  and message.get('run_id') and message.get('timestamp_utc')})
        except (OSError, ValueError, AttributeError):
            continue

    results = []
    for path in directory.glob('*.json'):
        try:
            record = read_json(path)
            saved = record.get('portfolio_snapshot')
            if saved is not None:
                results.append(saved)
                continue
            response = record.get('assessment') or {}
            if (response.get('workflow') != 'conversational_demo' or response.get('portfolio') is None
                    or not response.get('conditions') or response.get('issues')):
                continue
            if response['run_id'] != path.stem:
                continue
            timestamp = message_times.get(path.stem) or record.get('timestamp_utc')
            if not timestamp:
                created = (record.get('response') or {}).get('created_at')
                if not created:
                    continue
                timestamp = datetime.fromtimestamp(created, timezone.utc).isoformat()
            variant = response.get('variant') or record.get('prompt_variant') or 'baseline'
            results.append(portfolio_snapshot({**response, 'variant': variant}, timestamp, record.get('model_returned')))
        except (OSError, ValueError, KeyError, AttributeError, TypeError, OverflowError):
            continue
    return sorted(results, key=lambda row: (row['generated_at_hkt'], row['portfolio_id']), reverse=True)


def log_directory() -> Path:
    return ROOT / 'logs'


@router.get('/portfolios')
def list_portfolios(response: Response, directory: Path = Depends(log_directory)) -> dict:
    response.headers['Cache-Control'] = 'no-store'
    return {'portfolios': saved_portfolios(directory)}


def scale_portfolio(saved: dict, amount: Decimal) -> list[dict]:
    """Scale invested positions down to cents and put any residual cents in cash."""
    original = Decimal(str(saved['conditions']['budget_usd']))
    rows = []
    for stock in saved['portfolio']['stocks']:
        weight = Decimal(str(stock['amount_usd'])) / original
        dollars = (amount * weight).quantize(CENT, rounding=ROUND_DOWN)
        rows.append({'ticker': stock['ticker'], 'amount_usd': float(dollars),
                     'weight_percentage': float(dollars / amount * 100)})
    cash = amount - sum(Decimal(str(row['amount_usd'])) for row in rows)
    rows.append({'ticker': 'Cash', 'amount_usd': float(cash), 'weight_percentage': float(cash / amount * 100)})
    return rows


@router.post('/portfolio-simulation/setup')
def prepare_simulation(request: SimulationSetup, directory: Path = Depends(log_directory)) -> dict:
    return simulation_setup(request, find_portfolio(request.portfolio_id, directory))


def find_portfolio(portfolio_id: str, directory: Path) -> dict:
    try:
        portfolio_id = str(UUID(portfolio_id))
    except ValueError as exc:
        raise HTTPException(422, 'Invalid portfolio ID.') from exc
    saved = next((row for row in saved_portfolios(directory) if row['portfolio_id'] == portfolio_id), None)
    if saved is None:
        raise HTTPException(404, 'Portfolio not found.')
    return saved


def simulation_setup(request: SimulationSetup, saved: dict) -> dict:
    amount = Decimal(str(request.amount_usd))
    if amount != amount.quantize(CENT):
        raise HTTPException(422, 'Use at most two decimal places for the starting amount.')
    config, _ = load_parameters()
    start = date.fromisoformat(config['test_period']['start_date'])
    month_offset = start.month - 1 + request.months
    end_exclusive = date(start.year + month_offset // 12, month_offset % 12 + 1, 1)
    return {
        'portfolio_id': saved['portfolio_id'], 'amount_usd': float(amount), 'months': request.months,
        'start_date': start.isoformat(), 'end_date': (end_exclusive - timedelta(days=1)).isoformat(),
        'allocations': scale_portfolio(saved, amount),
        'status': 'setup_ready',
    }


def simulation_price_file() -> Path:
    return PRICE_FILE


def evaluation_file() -> Path:
    return RESULT_FILE


def simulate_buy_and_hold(setup: dict, prices) -> dict:
    window = prices.loc[prices['date'].between(setup['start_date'], setup['end_date'])]
    closes = window.pivot(index='date', columns='ticker', values='close').sort_index()
    if closes.empty:
        raise ValueError('No trading sessions available for the selected window.')
    investment = {row['ticker']: row['amount_usd'] for row in setup['allocations']}
    cash = investment.pop('Cash')
    holdings = closes[list(investment)]
    values = holdings.div(holdings.iloc[0]).mul(investment, axis='columns')
    equity = values.sum(axis='columns') + cash
    drawdown = (equity / equity.cummax() - 1) * 100
    end_value = float(equity.iloc[-1])
    starting_amount = setup['amount_usd']
    allocations = []
    for row in setup['allocations']:
        ticker = row['ticker']
        ending_value = cash if ticker == 'Cash' else float(values[ticker].iloc[-1])
        allocations.append({**row, 'ending_value_usd': round(ending_value, 2),
                            'gain_usd': round(ending_value - row['amount_usd'], 2)})
    return {
        **setup, 'status': 'completed', 'entry_date': str(equity.index[0]),
        'exit_date': str(equity.index[-1]), 'trading_sessions': len(equity),
        'ending_value_usd': round(end_value, 2),
        'gain_usd': round(end_value - starting_amount, 2),
        'return_percentage': (end_value / starting_amount - 1) * 100,
        'max_drawdown_percentage': float(drawdown.min()),
        'allocations': allocations,
        'daily_values': [{'date': str(day), 'value_usd': round(float(value), 2),
                          'drawdown_percentage': float(drawdown.loc[day])}
                         for day, value in equity.items()],
        'source': 'Yahoo Finance via yfinance, daily adjusted closes',
    }


@router.post('/portfolio-simulation/run')
def run_simulation(request: SimulationSetup, directory: Path = Depends(log_directory),
                   price_file: Path = Depends(simulation_price_file),
                   results_file: Path = Depends(evaluation_file)) -> dict:
    saved = find_portfolio(request.portfolio_id, directory)
    setup = simulation_setup(request, saved)
    if not START <= setup['start_date'] <= setup['end_date'] <= END:
        raise HTTPException(422, 'Choose a duration within the local 2025 dataset (1–12 months).')
    try:
        snapshot = price_file.read_bytes()
        prices = load_simulation_prices(BytesIO(snapshot))
        result = simulate_buy_and_hold(setup, prices)
    except (OSError, ValueError, KeyError) as exc:
        raise HTTPException(503, 'The validated local 2025 simulation prices are unavailable or incomplete.') from exc
    try:
        audit = read_json(directory / (saved['portfolio_id'] + '.json'))
        row = evaluation_row(result, saved, audit, sha256(snapshot).hexdigest())
        save_evaluation(results_file, row)
    except (OSError, ValueError, KeyError) as exc:
        raise HTTPException(503, 'The simulation ran, but the evaluation CSV could not be saved.') from exc
    return {**result, 'simulation_id': row['simulation_id']}
