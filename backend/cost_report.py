"""Summarize saved usage without making any API requests."""
from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from backend.settings import ROOT


def summarize(directory: Path = ROOT / 'logs') -> dict:
    records = [json.loads(path.read_text()) for path in sorted(directory.glob('*.json'))]
    live = [row for row in records if row['mode'] == 'live']
    known = [row for row in live if row.get('estimated_cost_usd') is not None or row.get('actual_cost_usd') is not None]
    from backend.provider_costs import breakdown
    return {**breakdown(directory), 'runs': len(records), 'mock_runs': len(records) - len(live), 'live_runs': len(live),
            'live_runs_with_unknown_cost': len(live) - len(known),
            'known_live_estimated_cost_usd': float(sum(
                (Decimal(str(row['estimated_cost_usd'])) for row in known if row.get('estimated_cost_usd') is not None), Decimal('0'))),
            'note': 'Estimates are not invoices. Failed or interrupted calls may have unreported usage.'}


if __name__ == '__main__':
    print(json.dumps(summarize(), indent=2))
