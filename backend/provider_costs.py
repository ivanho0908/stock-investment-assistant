"""Read-only provider cost split, including preserved unknown-outcome reserves."""
import json
from pathlib import Path
from backend.settings import ROOT


def breakdown(directory: Path = ROOT/'logs') -> dict:
    result={provider:{'live_runs':0,'mock_runs':0,'provider_reported_cost_usd':0.0,
                      'known_token_estimates_usd':0.0,'unknown_cost_runs':0,
                      'charged_or_reserved_usd':0.0} for provider in ('openai','openrouter','poe')}
    result['poe'].update(actual_points=0,unknown_points_runs=0,charged_or_reserved_points=0,
                         points_to_usd_conversion=False)
    ledger_path=directory/'budget'/'ledger.json'
    ledger=json.loads(ledger_path.read_text()) if ledger_path.exists() else {'entries':{}}
    seen=set()
    for path in directory.glob('*.json'):
        row=json.loads(path.read_text())
        provider=row.get('provider','openai')
        bucket=result.setdefault(provider,{'live_runs':0,'mock_runs':0,'provider_reported_cost_usd':0.0,
                                            'known_token_estimates_usd':0.0,'unknown_cost_runs':0,'charged_or_reserved_usd':0.0})
        if row.get('mode')!='live':bucket['mock_runs']+=1;continue
        bucket['live_runs']+=1
        if provider=='poe':
            if row.get('actual_points') is None:bucket['unknown_points_runs']+=1
            else:bucket['actual_points']+=row['actual_points']
        actual=row.get('actual_cost_usd')
        estimate=row.get('estimated_cost_usd')
        if actual is not None:bucket['provider_reported_cost_usd']+=actual
        if estimate is not None:bucket['known_token_estimates_usd']+=estimate
        if actual is None and estimate is None:bucket['unknown_cost_runs']+=1
        run_id=row.get('run_id',path.stem)
        if run_id in ledger['entries']:
            bucket['charged_or_reserved_usd']+=ledger['entries'][run_id]['budget_charge_usd'];seen.add(run_id)
        elif actual is not None or estimate is not None:
            bucket['charged_or_reserved_usd']+=actual if actual is not None else estimate
    for run_id,entry in ledger['entries'].items():
        if run_id not in seen:
            provider=entry.get('pricing',{}).get('provider','openai')
            result[provider]['charged_or_reserved_usd']+=entry['budget_charge_usd']
    for bucket in result.values():
        for key in ('provider_reported_cost_usd','known_token_estimates_usd','charged_or_reserved_usd'):
            bucket[key]=round(bucket[key],10)
    points_path=directory/'poe_points'/'ledger.json'
    if points_path.exists():
        points=json.loads(points_path.read_text())
        result['poe']['charged_or_reserved_points']=sum(r['charged_or_reserved_points'] for r in points['entries'].values())
    return {'providers':result,'project_charged_or_reserved_usd':round(sum(r['charged_or_reserved_usd'] for r in result.values()),10),
            'project_limit_usd':5.0,'note':'Reported costs, token estimates and unknown-outcome reservations are distinct; never add actual and estimated costs for the same call.'}
