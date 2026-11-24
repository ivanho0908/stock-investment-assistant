"""Durable CSV records for completed portfolio backtests."""
import csv
from datetime import datetime
import fcntl
from hashlib import sha256
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from zoneinfo import ZoneInfo

from backend.settings import ROOT

RESULT_FILE = ROOT / 'evaluation_results' / 'simulation_results.csv'
COLUMNS = (
    'simulation_id', 'portfolio_id', 'simulated_at_hkt', 'generated_at_hkt',
    'model_type', 'model_name', 'mode', 'profile_id', 'risk_preference',
    'original_budget_usd', 'original_horizon_months', 'max_single_stock_weight',
    'months', 'entry_date', 'exit_date', 'trading_sessions', 'starting_value_usd',
    'ending_value_usd', 'profit_loss_usd', 'return_percentage', 'max_drawdown_percentage',
    'generation_method', 'evidence_records_count', 'stock_count', 'holdings_with_record_citations',
    'prompt_fingerprint', 'prior_turns',
    'holding_pnl_json', 'portfolio_json', 'daily_values_json', 'dataset_sha256',
)


def json_field(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'), allow_nan=False)


def evaluation_row(result: dict, saved: dict, audit: dict, dataset_sha256: str) -> dict:
    conditions = saved['conditions']
    stocks = saved['portfolio']['stocks']
    assessment = audit.get('assessment') or {}
    question = ' '.join((assessment.get('user_message') or '').split())
    evidence = assessment.get('historical_evidence')
    ids = evidence.get('record_ids', []) if evidence else []
    citations = sum(any(record_id in stock['investment_reason'] for record_id in ids)
                    for stock in stocks if stock.get('investment_reason'))
    key = json_field([saved['portfolio_id'], result['amount_usd'], result['months'], dataset_sha256])
    return {
        'simulation_id': sha256(key.encode()).hexdigest(),
        'portfolio_id': saved['portfolio_id'],
        'simulated_at_hkt': datetime.now(ZoneInfo('Asia/Hong_Kong')).isoformat(),
        'generated_at_hkt': saved['generated_at_hkt'],
        'model_type': saved['variant'], 'model_name': saved['model'] or '',
        'mode': saved['mode'], 'profile_id': saved['profile_id'] or '',
        'risk_preference': conditions.get('risk_preference', ''),
        'original_budget_usd': conditions['budget_usd'],
        'original_horizon_months': conditions.get('investment_horizon_months', ''),
        'max_single_stock_weight': conditions.get('max_single_stock_weight', ''),
        'months': result['months'], 'entry_date': result['entry_date'], 'exit_date': result['exit_date'],
        'trading_sessions': result['trading_sessions'], 'starting_value_usd': result['amount_usd'],
        'ending_value_usd': result['ending_value_usd'], 'profit_loss_usd': result['gain_usd'],
        'return_percentage': result['return_percentage'], 'max_drawdown_percentage': result['max_drawdown_percentage'],
        'generation_method': audit.get('workflow', ''),
        'evidence_records_count': len(ids) if evidence is not None else '',
        'stock_count': len(stocks), 'holdings_with_record_citations': citations if ids else '',
        'prompt_fingerprint': sha256(question.encode()).hexdigest() if question else '',
        'prior_turns': assessment.get('prior_turns', ''),
        'holding_pnl_json': json_field(result['allocations']),
        'portfolio_json': json_field(saved['portfolio']),
        'daily_values_json': json_field(result['daily_values']),
        'dataset_sha256': dataset_sha256,
    }


def save_evaluation(path: Path, row: dict) -> None:
    """Write each portfolio, capital, duration and data version once, even on concurrent runs."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_suffix('.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        rows = []
        if path.is_file():
            with path.open(encoding='utf-8', newline='') as source:
                rows = list(csv.DictReader(source))
        if any(item['simulation_id'] == row['simulation_id'] for item in rows):
            return
        with NamedTemporaryFile(mode='w', encoding='utf-8', newline='', dir=path.parent, delete=False) as output:
            staging = Path(output.name)
            try:
                writer = csv.DictWriter(output, fieldnames=COLUMNS)
                writer.writeheader()
                writer.writerows(rows)
                writer.writerow(row)
            except Exception:
                staging.unlink(missing_ok=True)
                raise
        staging.replace(path)
