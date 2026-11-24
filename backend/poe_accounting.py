"""Conservative attribution using independent balance/history evidence."""
import hashlib
import os
import re
from backend.budget import decimal_cost


def valid_balance(data):
    value=data['current_point_balance']
    if isinstance(value,bool) or not isinstance(value,int) or value<0:raise ValueError('Invalid balance.')
    return value


def timestamp_seconds(value):
    if isinstance(value,bool) or not isinstance(value,(int,float)):return None
    if value>1e14:return value/1e6
    if value>1e11:return value/1000
    return value


def reconcile(before,after,history_before,history_after,started,ended,usage,model='gpt-4o'):
    delta=before-after
    old_ids={r.get('query_id') for r in history_before.get('data',[])}
    new=[r for r in history_after.get('data',[]) if r.get('query_id') not in old_ids]
    names={r.get('api_key_name') for r in history_before.get('data',[]) if r.get('usage_type')=='API' and r.get('api_key_name')}
    expected=os.getenv('POE_API_KEY_NAME')
    name_source='configured_key_name' if expected else 'single_api_key_name_in_before_history'
    if not expected and len(names)==1:expected=next(iter(names))
    result={'status':'unreconciled','balance_before':before,'balance_after':after,'observed_account_delta_points':delta,
            'balance_delta_is_not_automatically_request_cost':True,'new_history_rows':len(new),
            'attribution_policy':'unique new API row + model + time + key name + exact token breakdown + balance delta',
            'actual_points':None,'actual_cost_usd':None}
    candidates=[]
    for row in new:
        when=timestamp_seconds(row.get('creation_time'))
        if row.get('usage_type')!='API' or str(row.get('bot_name','')).casefold()!=model.casefold():continue
        if when is None or not started-2<=when<=ended+2:continue
        if not expected or row.get('api_key_name')!=expected:continue
        breakdown=row.get('cost_breakdown_in_points') or {}
        tokens={}
        for kind in ['Input','Output']:
            match=re.search(r'\(([\d,]+)\s+tokens?\)',str(breakdown.get(kind,'')))
            tokens[kind]=int(match.group(1).replace(',','')) if match else None
        if not usage or tokens['Input']!=usage.get('prompt_tokens') or tokens['Output']!=usage.get('completion_tokens'):continue
        points=row.get('cost_points')
        if isinstance(points,bool) or not isinstance(points,int) or points<0 or points!=delta:continue
        try:usd=float(decimal_cost(row['cost_usd']))
        except (KeyError,ValueError):continue
        candidates.append({'query_id':row['query_id'],'actual_points':points,'actual_cost_usd':usd,
                           'history_time_utc_seconds':when,'key_name_evidence':name_source,
                           'key_name_fingerprint':hashlib.sha256(expected.encode()).hexdigest(),
                           'source':'Poe balance delta and uniquely corroborating Usage API history'})
    # Any competing new account usage makes balance attribution ambiguous.
    if len(candidates)==1 and len(new)==1:result.update(candidates[0],status='confirmed')
    return result
