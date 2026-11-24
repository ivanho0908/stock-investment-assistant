from datetime import datetime
import csv
import json
from uuid import uuid4

from fastapi.testclient import TestClient

from backend.main import app
from backend.portfolio_simulation import evaluation_file, log_directory, portfolio_snapshot


def test_simulation_loads_saved_variants_and_scales_without_price_data(tmp_path):
    runs = {}
    for variant in ('baseline', 'advanced'):
        run_id = str(uuid4())
        response = {'run_id': run_id, 'workflow': 'conversational_demo', 'variant': variant,
                    'mode': 'live', 'profile_id': 'P1', 'conditions': {'budget_usd': 10000.0},
                    'issues': [], 'portfolio': {'stocks': [{'ticker': 'TSLA', 'amount_usd': 1234.56}],
                                                'remaining_cash': 8765.44}}
        record = {'assessment': response, 'timestamp_utc': '2026-11-22T18:15:00+00:00'}
        if variant == 'advanced':
            record['portfolio_snapshot'] = portfolio_snapshot(response, record['timestamp_utc'])
        (tmp_path / f'{run_id}.json').write_text(json.dumps(record))
        runs[variant] = run_id

    app.dependency_overrides[log_directory] = lambda: tmp_path
    archive = tmp_path / 'results.csv'
    app.dependency_overrides[evaluation_file] = lambda: archive
    try:
        with TestClient(app) as web:
            history = web.get('/api/portfolios').json()['portfolios']
            assert {item['variant']: item['portfolio_id'] for item in history} == runs
            assert all(datetime.fromisoformat(item['generated_at_hkt']).isoformat()
                       == '2026-11-23T02:15:00+08:00' for item in history)
            result = web.post('/api/portfolio-simulation/setup', json={
                'portfolio_id': runs['advanced'], 'amount_usd': 15000.0, 'months': 12,
            }).json()
            assert result['status'] == 'setup_ready'
            assert (result['start_date'], result['end_date']) == ('2025-01-01', '2025-12-31')
            assert [row['amount_usd'] for row in result['allocations']] == [1851.84, 13148.16]
            assert web.get('/baseline.html').url.path == '/portfolio-simulation.html'
            assert 'Fixed Baseline Evaluation' in web.get('/fixed-baseline.html').text
            run_input = {'portfolio_id': runs['advanced'], 'amount_usd': 15000.0, 'months': 12}
            first = web.post('/api/portfolio-simulation/run', json=run_input)
            second = web.post('/api/portfolio-simulation/run', json=run_input)
            assert first.status_code == second.status_code == 200
            assert first.json()['simulation_id'] == second.json()['simulation_id']
            with archive.open(newline='') as file:
                saved, = list(csv.DictReader(file))
            assert saved['model_type'] == 'advanced' and saved['portfolio_id'] == runs['advanced']
            assert json.loads(saved['holding_pnl_json'])[0]['ticker'] == 'TSLA'
    finally:
        app.dependency_overrides.pop(log_directory)
        app.dependency_overrides.pop(evaluation_file)


def test_buy_and_hold_uses_price_ratios_and_keeps_cash_constant():
    import pandas as pd

    from backend.portfolio_simulation import simulate_buy_and_hold

    setup = {'start_date': '2025-01-01', 'end_date': '2025-01-31', 'amount_usd': 10000.0,
             'allocations': [{'ticker': 'TSLA', 'amount_usd': 5000.0}, {'ticker': 'Cash', 'amount_usd': 5000.0}]}
    quotes = pd.DataFrame({
        'ticker': ['TSLA'] * 3,
        'date': ['2025-01-02', '2025-01-03', '2025-01-06'],
        'close': [100.0, 120.0, 80.0],
    })
    results = simulate_buy_and_hold(setup, quotes)
    assert [point['value_usd'] for point in results['daily_values']] == [10000, 11000, 9000]
    assert results['ending_value_usd'] == 9000
    assert abs(results['return_percentage'] + 10) < 1e-9
    assert abs(results['max_drawdown_percentage'] - (9000 / 11000 - 1) * 100) < 1e-9
    assert results['daily_values'][-1]['drawdown_percentage'] == results['max_drawdown_percentage']
    assert [row['gain_usd'] for row in results['allocations']] == [-1000.0, 0.0]
    assert results['allocations'][-1]['ending_value_usd'] == 5000
