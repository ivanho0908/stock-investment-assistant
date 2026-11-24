"""Seven-call continuation with immutable artifacts and independent Poe v2 services."""
from datetime import datetime,timezone
import hashlib,json,os
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo
from dotenv import load_dotenv,set_key
from backend.api_client import ModelError,write_record
from backend.budget import BudgetGuard,input_token_bound
from backend.chat_schemas import ChatRequest
from backend.conversations import ConversationStore
from backend.poe_acceptance import MESSAGES
from backend.poe_balance import key_state,save_once
from backend.poe_client import error_details
from backend.poe_client_v2 import PoeClientV2
from backend.poe_parsing import prepare_json
from backend.poe_services import PoeBaseline,PoeChatService
from backend.provider_sessions import ProviderScopedStore
from backend.schemas import RecommendRequest
from backend.settings import ROOT

PRIOR=ROOT/'experiments/acceptance/poe_full_20261117T180458Z_74c0754a'


class ContinuationClient(PoeClientV2):
    def __init__(self,controller,*,sdk=None,log_dir=None):
        self.controller=controller
        super().__init__('live',sdk=sdk,log_dir=log_dir,output_limit=2000)
        self.round_initial_balance=960969;self.round_points_cap=96096
    def complete(self,messages,**kwargs):
        c=self.controller
        if c.calls>=7:raise ModelError('Seven-call approval exhausted.',503)
        if input_token_bound(messages)>24000:raise ModelError('Input exceeds reviewed conservative ceiling.',503)
        save_once(c.path/'intents'/f'{c.stage}.json',{'ordinal':c.calls+1,'messages':messages,'output_cap':2000,'max_retries':0})
        c.calls+=1;before=set(self.log_dir.glob('*.json'))
        try:
            row=super().complete(messages,**kwargs)
            row['acceptance_run']=c.path.name
            write_record(self.log_dir,row['run_id'],row)
            c.records.append(row)
            save_once(c.path/'raw'/f'{c.stage}.json',row)
            return row
        except Exception:
            for file in set(self.log_dir.glob('*.json'))-before:
                target=c.path/'raw'/f'{c.stage}.json'
                if not target.exists():save_once(target,json.loads(file.read_text()))
            raise


def create_run():
    path=ROOT/'experiments/acceptance'/('poe_continuation_v2_'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'_'+uuid4().hex[:8])
    names=['experiment_config.json','experiment_lock.json','profiles.json','stocks.db','historical_prices.csv',
           'experiments/baseline/baseline_prompt.txt','experiments/baseline/baseline_config.json',
           'experiments/baseline/baseline_prompt_hash.txt','baseline_manifest.json','backend/baseline.py','backend/chat.py']
    save_once(path/'approval.json',{'approved_main_calls':7,'provider':'poe','model':'gpt-4o','retry':0,
              'fallback':False,'readonly_balance_and_usage_queries':True,'original_initial_balance':960969,
              'combined_points_ceiling':96096,'retain_prior_unknown_points_reserve':4800,
              'format_errors_are_observations_not_retry_triggers':True})
    save_once(path/'protected_hashes.json',{n:hashlib.sha256((ROOT/n).read_bytes()).hexdigest() for n in names})
    for name,source in [('usd_ledger_before.json',ROOT/'logs/budget/ledger.json'),('points_ledger_before.json',ROOT/'logs/poe_points/ledger.json'),('prior_rate_card.json',PRIOR/'official_rate_card.json')]:
        save_once(path/name,json.loads(source.read_text()))
    prior=json.loads((PRIOR/'raw/connection.json').read_text())
    _,parsing=prepare_json(prior['raw_response'])
    save_once(path/'prior_connection_reassessment.json',{'original_run_id':prior['run_id'],'original_response_sha256':hashlib.sha256((PRIOR/'raw/connection.json').read_bytes()).hexdigest(),
              'model_response_valid':bool(prior['raw_response'].strip()) and prior['finish_reason']=='stop',
              'parsing':parsing,'schema_required':False,'original_artifact_modified':False})
    save_once(path/'experiment_version.json',{'version':'poe-gpt4o-json-accounting-v2','baseline_generation_changes':None,
              'parsing_policy':'single JSON fence unwrap, then unchanged schema/business checks; raw retained',
              'accounting_policy':'before/after balance and history evidence; unknown liabilities retained without halting',
              'unsupported_parameters':{'response_format':'ignored, omitted','store':'ignored, omitted'}})
    return path


class ContinuationRound:
    def __init__(self,path):self.path=Path(path);self.calls=0;self.records=[];self.stage='preflight'
    def execute(self,*,client_factory=ContinuationClient):
        save_once(self.path/'execution_intent.json',{'no_replay':True,'started_at_utc':datetime.now(timezone.utc).isoformat(),'max_calls':7})
        status={'status':'running','provider':'poe','model':'gpt-4o','chat':[],'baselines':{}}
        client=None
        try:
            state=key_state()
            if not state['configured'] or not state['env_file_private']:raise ModelError('Secure Poe credential not configured.',503)
            if BudgetGuard(ROOT/'logs').status()['remaining_local_budget_usd']<1.008:raise ModelError('Insufficient USD reserve.',503)
            points=json.loads((ROOT/'logs/poe_points/ledger.json').read_text())
            if sum(r['charged_or_reserved_points'] for r in points['entries'].values())+7*4800>96096:raise ModelError('Combined Points reserves exceed approval.',503)
            load_dotenv(ROOT/'.env',override=False)
            os.environ.update(LLM_PROVIDER='poe',LLM_MODE='live',ALLOW_PAID_API_CALLS='true',ALLOW_POE_USAGE_API_CALLS='true')
            write_record(ROOT/'logs/poe_account','authorization',{'model':'gpt-4o','checked_on':datetime.now(ZoneInfo('Asia/Hong_Kong')).date().isoformat(),
                'api_access_confirmed':True,'source':'https://poe.com/gpt-4o/api','points_per_request_upper_bound':4800,
                'project_points_limit':96096,'usd_per_request_upper_bound':.144,'input_tokens_upper_bound':24000,
                'max_output_tokens':2000,'acceptance_run':self.path.name,'evidence':'Prior official Poe Rates UI: 75/300 Points per 1k tokens and USD2.25/9 per million; twofold margin. Prior successful real model retained.'})
            client=client_factory(self)
            store=ConversationStore(self.path/'conversations');session=store.create('P1')
            service=PoeChatService(client,ProviderScopedStore(store,client))
            for i,message in enumerate(MESSAGES,1):
                self.stage=f'P1_chat_{i}'
                reply=service.send(ChatRequest(session_id=session['session_id'],request_id=str(uuid4()),message=message))
                status['chat'].append(reply)
                row=json.loads((client.log_dir/f"{reply['run_id']}.json").read_text())
                save_once(self.path/'chat'/f'turn_{i}.json',{'response':reply,'audit':row})
            turns=status['chat']
            checks={'all_schema_valid':all(t['parsing']['schema_valid'] for t in turns),
                    'all_constraints_valid':all(not t['issues'] for t in turns),
                    'initial_portfolio':turns[0]['portfolio'] is not None,
                    'explanation_preserves_portfolio':turns[1]['portfolio'] is None and turns[1]['current_portfolio']==turns[0]['portfolio'],
                    'cash_update':turns[2]['portfolio'] is not None and turns[2]['portfolio']['remaining_cash']>=4000,
                    'risk_preserves_portfolio':turns[3]['portfolio'] is None and turns[3]['current_portfolio']==turns[2]['portfolio'],
                    'context_history_present':all(len(self.records[i]['messages'])==3+2*i for i in range(4))}
            status['chat_checks']=checks;status['chat_passed']=all(checks.values())
            save_once(self.path/'chat'/'checks.json',checks)
            for profile in ['P1','P2','P3']:
                self.stage=f'baseline_{profile}'
                answer=PoeBaseline(client).recommend(RecommendRequest(profile_id=profile))
                row=json.loads((client.log_dir/f'{answer.run_id}.json').read_text())
                record={'experiment_version':'poe-gpt4o-json-accounting-v2','profile_id':profile,
                        'result':answer.model_dump(),'audit':row}
                save_once(self.path/'baselines'/f'{profile}.json',record)
                status['baselines'][profile]=record
            status['status']='completed'
        except Exception as exc:
            status.update(status='stopped',stopped_stage=self.stage,error=error_details(exc))
        finally:
            if client:client.close()
            os.environ.update(LLM_PROVIDER='poe',LLM_MODE='mock',ALLOW_PAID_API_CALLS='false',ALLOW_POE_USAGE_API_CALLS='false')
            for name,value in [('LLM_PROVIDER','poe'),('LLM_MODE','mock'),('ALLOW_PAID_API_CALLS','false'),('ALLOW_POE_USAGE_API_CALLS','false')]:set_key(ROOT/'.env',name,value)
            os.chmod(ROOT/'.env',0o600)
            status.update(main_call_attempts=self.calls,canonical_run_ids=[r['run_id'] for r in self.records],safe_defaults_restored=True,
                          completed_at_utc=datetime.now(timezone.utc).isoformat())
            save_once(self.path/'execution_result.json',status)
        return status


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-dir',type=Path);parser.add_argument('--create',action='store_true');parser.add_argument('--approved',action='store_true')
    args=parser.parse_args()
    if args.create:print(create_run())
    else:
        if not args.approved or not args.run_dir:parser.error('Explicit owner approval and new run required.')
        result=ContinuationRound(args.run_dir).execute()
        print(json.dumps({k:v for k,v in result.items() if k not in {'chat','baselines'}},ensure_ascii=False,indent=2))
