"""One-shot read-only Poe balance check; preparation never sends a request.

This module has no model client or completion call. Execute the authenticated
branch only after a separate owner approval for exactly one balance GET.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import stat
import time

from dotenv import dotenv_values
import httpx

from backend.settings import ROOT

BALANCE_URL='https://api.poe.com/usage/current_balance'


def key_state(env_file=ROOT/'.env'):
    path=Path(env_file)
    configured=False
    # Read only into memory; return booleans and file metadata, never credentials.
    value=os.environ.get('POE_API_KEY')
    if value is None and path.is_file():value=dotenv_values(path).get('POE_API_KEY')
    configured=bool(value and value.strip() and value.strip()!='your-poe-key-here')
    return {'configured':configured,'validated_with_poe':False,
            'env_file_exists':path.is_file(),
            'env_permissions':oct(stat.S_IMODE(path.stat().st_mode)) if path.is_file() else None,
            'env_file_private':path.is_file() and not path.is_symlink() and
                path.stat().st_uid==os.getuid() and stat.S_IMODE(path.stat().st_mode)==0o600}


def save_once(path,data):
    path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'w') as stream:json.dump(data,stream,ensure_ascii=False,indent=2);stream.write('\n')


def prepare(directory,env_file=ROOT/'.env'):
    protected=['logs/budget/ledger.json','experiment_config.json','experiment_lock.json','profiles.json',
               'stocks.db','experiments/baseline/baseline_prompt.txt','experiments/baseline/baseline_config.json',
               'provider_configs/poe.json']
    record={'status':'prepared_waiting_for_owner_approval','timestamp_utc':datetime.now(timezone.utc).isoformat(),
            'provider':'poe','method':'GET','url':BALANCE_URL,'max_requests':1,'max_retries':0,
            'follow_redirects':False,'verify_tls':True,'timeout':{'connect':5,'read':20,'write':20,'pool':20},
            'key_state':key_state(env_file),'authenticated_requests_sent':0,'model_requests_sent':0,
            'current_point_balance':None,'model_availability_verified':False,
            'sha256_before':{n:hashlib.sha256((ROOT/n).read_bytes()).hexdigest() for n in protected},
            'scope':'Balance GET only. No model inference, history lookup or other Provider. No live/paid toggle changes.'}
    save_once(Path(directory)/'preparation.json',record)
    return record


def query_once(directory,*,approved=False,env_file=ROOT/'.env',transport=None):
    if approved is not True:raise PermissionError('A separate owner approval is required for one authenticated balance GET.')
    directory=Path(directory)
    preparation=json.loads((directory/'preparation.json').read_text())
    if preparation['url']!=BALANCE_URL or preparation['max_requests']!=1:raise ValueError('Invalid balance preparation.')
    state=key_state(env_file)
    if not state['configured'] or not state['env_file_private']:
        raise ValueError('Configure POE_API_KEY securely in a private local .env before querying.')
    # A permanent intent prevents any automatic/manual replay of this same run.
    save_once(directory/'balance_intent.json',{'timestamp_utc':datetime.now(timezone.utc).isoformat(),
              'owner_approved_read_only':True,'method':'GET','url':BALANCE_URL,'max_retries':0})
    result={'provider':'poe','timestamp_utc':datetime.now(timezone.utc).isoformat(),
            'method':'GET','url':BALANCE_URL,'requests_attempted':0,'model_requests_sent':0,
            'max_retries':0,'current_point_balance':None,'model_permission_verified':False}
    started=time.monotonic()
    try:
        key=os.environ.get('POE_API_KEY')
        if key is None:key=dotenv_values(env_file).get('POE_API_KEY')
        # HTTPX defaults to zero transport retries. No OpenAI SDK/model endpoint involved.
        with httpx.Client(transport=transport,timeout=httpx.Timeout(20,connect=5),
                          follow_redirects=False,verify=True) as client:
            result['requests_attempted']=1
            response=client.get(BALANCE_URL,headers={'Authorization':'Bearer '+key.strip(),'Accept':'application/json'})
            result['http_status']=response.status_code
            response.raise_for_status()
            balance=response.json()['current_point_balance']
            if isinstance(balance,bool) or not isinstance(balance,int) or balance<0:
                raise ValueError('Invalid balance format.')
            result.update(status='success',current_point_balance=balance,usage_api_authenticated=True)
    except Exception as exc:
        chain=[];seen=set();cause=exc
        while cause is not None and id(cause) not in seen:
            seen.add(id(cause));number=getattr(cause,'errno',None)
            chain.append({'type':type(cause).__name__,'errno':number if isinstance(number,int) else None})
            cause=cause.__cause__ or cause.__context__
        result.update(status='error',error_type=type(exc).__name__,exception_chain=chain,
                      stop_reason='No retry. No model request.')
    result['elapsed_seconds']=round(time.monotonic()-started,4)
    save_once(directory/'balance_result.json',result)
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['prepare','query'])
    parser.add_argument('--run-dir',type=Path,required=True)
    parser.add_argument('--approved-read-only',action='store_true')
    args=parser.parse_args()
    try:
        result=prepare(args.run_dir) if args.action=='prepare' else query_once(args.run_dir,approved=args.approved_read_only)
    except (OSError,ValueError,PermissionError,KeyError):
        parser.exit(1,'Balance preparation/query stopped by a local safety check; no automatic retry.\n')
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=='__main__':main()
