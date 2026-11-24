"""Independent Points liability plus the existing shared USD guard.

Owner-reviewed USD ceilings are reservations, never Points conversions or prices.
Unknown liabilities remain reserved in both units until explicitly reconciled.
"""
from datetime import datetime
from decimal import Decimal
import json
from pathlib import Path
from zoneinfo import ZoneInfo

from backend.api_client import ModelError, write_record
from backend.budget import BudgetGuard, BudgetError, decimal_cost, input_token_bound
from backend.providers import POE_MODEL


def positive_integer(value):
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError('Expected a positive integer Points bound.')
    return value


def reviewed_limits(log_dir: Path) -> dict:
    try:
        row=json.loads((log_dir/'poe_account'/'authorization.json').read_text())
        assert row['model']==POE_MODEL
        assert row['checked_on']==datetime.now(ZoneInfo('Asia/Hong_Kong')).date().isoformat()
        assert row['api_access_confirmed'] is True
        assert isinstance(row['source'],str) and row['source'].startswith('https://poe.com/')
        positive_integer(row['points_per_request_upper_bound'])
        positive_integer(row['project_points_limit'])
        positive_integer(row['input_tokens_upper_bound'])
        assert 1 <= positive_integer(row['max_output_tokens']) <= 2000
        assert Decimal('0') < decimal_cost(row['usd_per_request_upper_bound']) <= Decimal('5')
        return {k:row[k] for k in ['model','checked_on','api_access_confirmed','source',
                    'points_per_request_upper_bound','project_points_limit','usd_per_request_upper_bound',
                    'input_tokens_upper_bound','max_output_tokens']}
    except (OSError, ValueError, KeyError, TypeError, AssertionError, BudgetError) as exc:
        raise ModelError('Poe requires reviewed daily Points/USD ceilings and owner-confirmed API access before live requests.',503) from exc


class PoeBudget:
    def __init__(self,log_dir: Path):
        self.usd=BudgetGuard(log_dir)
        self.directory=log_dir/'poe_points'
        self.path=self.directory/'ledger.json'

    def read(self):
        if not self.path.exists():return {'schema_version':1,'entries':{}}
        row=json.loads(self.path.read_text())
        if row['schema_version']!=1 or not isinstance(row['entries'],dict):raise BudgetError('Invalid Poe Points ledger.')
        for item in row['entries'].values():
            value=item['charged_or_reserved_points']
            if isinstance(value,bool) or not isinstance(value,int) or value<0:raise BudgetError('Invalid Poe Points liability.')
        return row

    def save(self,row):write_record(self.directory,'ledger',row)

    def reserve(self,run_id,messages,output_limit,limits):
        if input_token_bound(messages)>limits['input_tokens_upper_bound'] or output_limit>limits['max_output_tokens']:
            raise BudgetError('Request exceeds the input/output bounds reviewed for these Poe cost ceilings.')
        # Same lock serializes Points writes; shared USD guard retains its own atomic check.
        with self.usd.locked():
            row=self.read()
            if run_id in row['entries']:raise BudgetError('Duplicate Poe run refused.')
            limit=min(row.get('limit_points',limits['project_points_limit']),limits['project_points_limit'])
            bound=limits['points_per_request_upper_bound']
            if sum(r['charged_or_reserved_points'] for r in row['entries'].values())+bound>limit:
                raise BudgetError('Poe project Points ceiling exceeded.')
            row['limit_points']=limit
            row['entries'][run_id]={'status':'reserved','charged_or_reserved_points':bound,
                                   'reserved_points':bound,'actual_points':None}
            self.save(row)
        # Encode the approved per-request USD ceiling using the guard's output budget.
        # This synthetic pricing is explicitly tagged; it is NOT a token-price estimate.
        ceiling=decimal_cost(limits['usd_per_request_upper_bound'])
        pricing={'provider':'poe','model':POE_MODEL,'input_per_million':0,
                 'output_per_million':str(ceiling*1000000/output_limit),
                 'source':limits['source'],'checked_on':limits['checked_on'],
                 'reservation_only':True,'points_to_usd_conversion':False}
        try:
            usd=self.usd.reserve(run_id,messages,output_limit,0,pricing)
        except Exception:
            self.finish_points(run_id,None,not_sent=True)
            raise
        return {'usd':usd,'points':bound,'source':'owner-reviewed per-request ceilings, not prices'}

    def finish_points(self,run_id,actual,*,not_sent=False):
        with self.usd.locked():
            row=self.read();entry=row['entries'][run_id]
            if entry['status']!='reserved':raise BudgetError('Poe Points reservation already finalized.')
            if not_sent:entry.update(status='not_sent',charged_or_reserved_points=0,actual_points=0)
            elif actual is None:entry['status']='unknown_outcome_reserved'
            else:
                if isinstance(actual,bool) or not isinstance(actual,int) or actual<0:raise BudgetError('Invalid actual Points.')
                entry.update(status='completed',charged_or_reserved_points=actual,actual_points=actual)
            self.save(row)

    def finish(self,run_id,usd=None,points=None,*,not_sent=False):
        self.usd.finish(run_id,usd,not_sent=not_sent)
        self.finish_points(run_id,points,not_sent=not_sent)
