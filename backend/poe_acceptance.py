"""Authorized one-shot Poe acceptance; all model calls use the existing adapter.

An exclusive run intent prohibits replay. Initial balance is queried separately
once. Subsequent balance checks use that snapshot minus verified round charges;
no additional balance GETs, retries, repairs or model/provider fallbacks occur.
"""
from datetime import datetime,timezone
from decimal import Decimal
import json
import os
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4
from zoneinfo import ZoneInfo

import httpx
from dotenv import load_dotenv
from openai import OpenAI

from backend.api_client import ModelError,write_record
from backend.baseline import Baseline,PROMPT_SHA256
from backend.budget import BudgetGuard,input_token_bound
from backend.chat import ChatService
from backend.chat_schemas import ChatRequest
from backend.conversations import ConversationStore
from backend.final_acceptance import CONNECTION_MESSAGES
from backend.poe_balance import save_once,key_state
from backend.poe_client import PoeClient,error_details
from backend.provider_sessions import ProviderScopedStore
from backend.providers import POE_URL,POE_MODEL
from backend.schemas import RecommendRequest
from backend.settings import ROOT

MESSAGES=['Recommend a hypothetical portfolio.','Why Microsoft instead of Tesla?',
          'Keep 40% in cash.','Explain the main risks.']


class RoundSDK:
    """Reuse one authenticated balance snapshot; forward billing GETs unchanged."""
    def __init__(self,sdk,controller):
        self.sdk=sdk;self.controller=controller
        self.max_retries=sdk.max_retries;self.base_url=sdk.base_url;self.chat=sdk.chat
    def get(self,url,**kwargs):
        if url=='https://api.poe.com/usage/current_balance':
            return {'current_point_balance':self.controller.initial_balance-self.controller.spent}
        if url=='https://api.poe.com/usage/points_history?limit=100':return self.sdk.get(url,**kwargs)
        raise ValueError('Endpoint outside authorized acceptance scope.')
    def close(self):self.sdk.close()


class AcceptanceClient(PoeClient):
    def __init__(self,controller,sdk):
        self.controller=controller
        super().__init__('live',sdk=RoundSDK(sdk,controller),output_limit=64)
    def complete(self,messages,**kwargs):
        c=self.controller
        if c.calls>=8:raise ModelError('Eight-model-call approval exhausted.',503)
        if c.spent+4800>c.cap:raise ModelError('Round Points reserve would exceed 10% cap.',503)
        if input_token_bound(messages)>24000:raise ModelError('Reviewed input bound exceeded.',503)
        # Intent written before any call, even one that fails later.
        stage=c.stage
        save_once(c.path/'intents'/f'{stage}.json',{'stage':stage,'ordinal':c.calls+1,
                  'max_retries':0,'messages':messages,'output_cap':self.output_limit})
        c.calls+=1
        before=set(self.log_dir.glob('*.json'))
        try:
            r=super().complete(messages,**kwargs)
            r['acceptance_run']=c.path.name
            r['points_preflight']['source']='one authorized initial balance snapshot minus verified round charges; no extra balance request'
            write_record(self.log_dir,r['run_id'],r)
            c.spent+=r['actual_points']
            c.usd+=Decimal(str(r['actual_cost_usd']))
            c.records.append(r)
            save_once(c.path/'raw'/f'{stage}.json',r)
            if c.spent>c.cap:raise ModelError('Round Points cap exceeded; stop.',503)
            return r
        except Exception:
            # Capture the original adapter record, including a response when billing failed.
            for f in set(self.log_dir.glob('*.json'))-before:
                target=c.path/'raw'/f'{stage}.json'
                if not target.exists():save_once(target,json.loads(f.read_text()))
            raise


class AcceptanceRound:
    def __init__(self,path):
        self.path=Path(path);self.stage='local_checks';self.calls=0;self.spent=0;self.usd=Decimal(0);self.records=[]
        balance=json.loads((self.path/'balance_result.json').read_text())
        if balance.get('status')!='success':raise ValueError('Successful balance check required.')
        self.initial_balance=balance['current_point_balance'];self.cap=self.initial_balance//10
        rate=json.loads((self.path/'official_rate_card.json').read_text())
        if rate['eight_request_max_points_reserve']>self.cap:raise ValueError('Insufficient round Points for conservative eight-call plan.')
        if BudgetGuard(ROOT/'logs').status()['remaining_local_budget_usd']<1.152:raise ValueError('Insufficient shared USD budget.')

    def execute(self):
        save_once(self.path/'execution_intent.json',{'started_utc':datetime.now(timezone.utc).isoformat(),
                  'max_main_calls':8,'round_points_cap':self.cap,'no_replay':True})
        state=key_state()
        if not state['configured'] or not state['env_file_private']:raise ValueError('Secure Poe credential required.')
        load_dotenv(ROOT/'.env',override=False)
        os.environ.update(LLM_PROVIDER='poe',LLM_MODE='live',ALLOW_PAID_API_CALLS='true',ALLOW_POE_USAGE_API_CALLS='true')
        write_record(ROOT/'logs/poe_account','authorization',{
            'model':POE_MODEL,'checked_on':datetime.now(ZoneInfo('Asia/Hong_Kong')).date().isoformat(),
            'api_access_confirmed':True,'source':'https://poe.com/gpt-4o/api',
            'points_per_request_upper_bound':4800,'project_points_limit':self.cap,
            'usd_per_request_upper_bound':.144,'input_tokens_upper_bound':24000,'max_output_tokens':2000,
            'evidence':'Owner approved this acceptance; Usage API HTTP200 and subscribed official Rates UI. Actual model permission tested by the first inference.',
            'acceptance_run':self.path.name})
        sdk=OpenAI(api_key=os.environ['POE_API_KEY'].strip(),base_url=POE_URL,max_retries=0,
                   timeout=httpx.Timeout(20,connect=5),http_client=httpx.Client(timeout=httpx.Timeout(20,connect=5),follow_redirects=False))
        client=AcceptanceClient(self,sdk)
        report={'provider':'poe','experiment_version':'poe-gpt4o-v1:'+self.path.name,'initial_points':self.initial_balance,
                'round_cap_points':self.cap,'connection_passed':False,'chat_passed':False,'baselines':{},'status':'running'}
        try:
            self.stage='connection'
            r=client.complete(CONNECTION_MESSAGES,workflow='connection_acceptance')
            report['connection_passed']=json.loads(r['raw_response'])=={'status':'ok'} and r['finish_reason']=='stop'
            if not report['connection_passed']:raise ModelError('Minimal response failed acceptance; no retry.',502)
            client.output_limit=2000
            store=ConversationStore(self.path/'conversations');session=store.create('P1')
            chat=ChatService(client,ProviderScopedStore(store,client));turns=[]
            for i,message in enumerate(MESSAGES,1):
                self.stage=f'P1_chat_{i}'
                reply=chat.send(ChatRequest(session_id=session['session_id'],request_id=str(uuid4()),message=message))
                save_once(self.path/'chat'/f'turn_{i}.json',reply);turns.append(reply)
                if reply['issues']:raise ModelError('Real chat output failed validation; raw output retained.',502)
            checks={'initial_portfolio':turns[0]['portfolio'] is not None,
                    'explanation_preserves_portfolio':turns[1]['portfolio'] is None and turns[1]['current_portfolio']==turns[0]['portfolio'],
                    'cash_revision':turns[2]['portfolio'] is not None and turns[2]['portfolio']['remaining_cash']>=4000,
                    'risk_preserves_portfolio':turns[3]['portfolio'] is None and turns[3]['current_portfolio']==turns[2]['portfolio'],
                    'all_turns_valid':all(not x['issues'] for x in turns)}
            save_once(self.path/'chat'/'checks.json',checks)
            report['chat_passed']=all(checks.values())
            if not report['chat_passed']:raise ModelError('Chat context/portfolio acceptance failed.',502)
            for profile in ['P1','P2','P3']:
                self.stage=f'baseline_{profile}'
                result=Baseline(client).recommend(RecommendRequest(profile_id=profile))
                save_once(self.path/'baselines'/f'{profile}.json',{'experiment_version':report['experiment_version'],
                          'provider':'poe','prompt_sha256':PROMPT_SHA256,'result':result.model_dump()})
                report['baselines'][profile]=result.model_dump()
                # Invalid formal outputs are observations, never regenerated or repaired.
            report['status']='completed'
        except Exception as exc:
            report.update(status='stopped',stopped_stage=self.stage,error=error_details(exc))
        finally:
            client.close()
            os.environ.update(LLM_PROVIDER='poe',LLM_MODE='mock',ALLOW_PAID_API_CALLS='false',ALLOW_POE_USAGE_API_CALLS='false')
            report.update(main_call_attempts=self.calls,verified_points_consumed=self.spent,verified_cost_usd=float(self.usd),
                          canonical_run_ids=[r['run_id'] for r in self.records],
                          safe_process_defaults_restored=True,completed_at_utc=datetime.now(timezone.utc).isoformat())
            save_once(self.path/'execution_result.json',report)
        return report


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-dir',type=Path,required=True)
    parser.add_argument('--approved',action='store_true')
    args=parser.parse_args()
    if not args.approved:parser.error('Explicit complete-round owner approval required.')
    result=AcceptanceRound(args.run_dir).execute()
    print(json.dumps({k:v for k,v in result.items() if k!='baselines'},ensure_ascii=False,indent=2))
