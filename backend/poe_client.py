"""Poe Chat Completions adapter. Mock construction never reads a credential.

Real calls require separate owner approval and reviewed cost ceilings. No retry,
repair, fallback, or automatic USD/Points conversion is performed.
"""
from datetime import datetime,timezone
import json
import os
from pathlib import Path
import time
from uuid import uuid4

import httpx
from openai import OpenAI,APITimeoutError

from backend.api_client import APIClient,ModelError,mock_completion,write_record
from backend.budget import BudgetError,decimal_cost
from backend.poe_budget import PoeBudget,reviewed_limits
from backend.providers import POE_MODEL,POE_URL,POE_TRACK,POE_LIMITATIONS
from backend.settings import ROOT,MAX_TOKENS,TEMPERATURE,VERSION


def mock_poe(request):
    if request.url.path=='/usage/current_balance':
        return httpx.Response(200,json={'current_point_balance':10000})
    if request.url.path=='/usage/points_history':
        return httpx.Response(200,json={'data':[],'has_more':False})
    body=json.loads(request.content)
    if len(body['messages'])==1:
        data={'id':'mock-poe-probe','object':'chat.completion','created':0,
              'choices':[{'index':0,'message':{'role':'assistant','content':'{"status":"ok"}'},'finish_reason':'stop'}],
              'usage':{'prompt_tokens':0,'completion_tokens':0,'total_tokens':0}}
    else:data=mock_completion(request).json()
    data['model']='mock:'+POE_MODEL
    return httpx.Response(200,json=data)


def error_details(exc):
    # Deliberately exclude exception text, request headers and response body.
    chain=[];seen=set();cause=exc
    while cause is not None and id(cause) not in seen:
        seen.add(id(cause))
        number=getattr(cause,'errno',None)
        chain.append({'type':type(cause).__name__,'errno':number if isinstance(number,int) else None})
        cause=cause.__cause__ or cause.__context__
    return {'error_type':type(exc).__name__,'http_status':getattr(exc,'status_code',None),'exception_chain':chain}


def matched_charge(history,response_id):
    # No nearest-time/balance-delta guess: other apps may share this Poe account.
    rows=[r for r in history.get('data',[]) if r.get('query_id')==response_id
          and r.get('usage_type')=='API' and str(r.get('bot_name','')).casefold()==POE_MODEL]
    if len(rows)!=1:return None
    row=rows[0];points=row.get('cost_points')
    if isinstance(points,bool) or not isinstance(points,int) or points<0:raise ValueError('Invalid Points accounting.')
    usd=decimal_cost(row['cost_usd'])
    return {'query_id':response_id,'actual_points':points,'actual_cost_usd':float(usd),
            'source':'Poe Usage API exact query_id match'}


class PoeClient(APIClient):
    provider='poe'
    model=POE_MODEL

    def __init__(self,mode='mock',sdk=None,log_dir: Path | None=None,*,output_limit=MAX_TOKENS):
        if mode not in {'mock','live'} or isinstance(output_limit,bool) or not isinstance(output_limit,int) or not 1<=output_limit<=MAX_TOKENS:
            raise ValueError('Unsupported Poe mode or output limit.')
        self.mode=mode;self.output_limit=output_limit
        self.log_dir=Path(log_dir) if log_dir else ROOT/'logs'
        self.budget=PoeBudget(self.log_dir) if mode=='live' else None
        self.limits=None
        if mode=='live':
            if os.getenv('ALLOW_PAID_API_CALLS','').lower()!='true' or os.getenv('ALLOW_POE_USAGE_API_CALLS','').lower()!='true':
                raise ModelError('Poe live inference and Usage API checks need explicit owner authorization.',503)
            self.limits=reviewed_limits(self.log_dir)
        if sdk is not None:self.sdk=sdk
        elif mode=='mock':
            self.sdk=OpenAI(api_key='mock-poe-not-a-secret',base_url=POE_URL,max_retries=0,
                            timeout=httpx.Timeout(20,connect=5),
                            http_client=httpx.Client(transport=httpx.MockTransport(mock_poe)))
        else:
            key=os.getenv('POE_API_KEY','').strip()
            if not key or key=='your-poe-key-here':raise ModelError('POE_API_KEY is not configured.',503)
            self.sdk=OpenAI(api_key=key,base_url=POE_URL,max_retries=0,
                            timeout=httpx.Timeout(20,connect=5),
                            http_client=httpx.Client(timeout=httpx.Timeout(20,connect=5),follow_redirects=False))
        if self.sdk.max_retries!=0 or str(self.sdk.base_url).rstrip('/')!=POE_URL:
            self.sdk.close();raise ValueError('Poe requires the fixed official URL and zero retries.')

    def complete(self,messages,*,workflow='baseline',session_id=None):
        if self.mode=='live' and (self.log_dir/'provider_halts/poe.json').exists():
            raise ModelError('Poe accounting or transport anomaly requires review before another call.',503)
        run_id=str(uuid4());started=time.monotonic();reserved=False;sent=False;phase='local_preflight'
        settings={'model':POE_MODEL,'temperature':TEMPERATURE,'max_completion_tokens':self.output_limit,'stream':False}
        record={'run_id':run_id,'provider':'poe','mode':self.mode,'workflow':workflow,'session_id':session_id,
                'baseline_version':VERSION if workflow=='baseline' else None,'experiment_track':POE_TRACK,
                'timestamp_utc':datetime.now(timezone.utc).isoformat(),'base_url':POE_URL,
                'model_requested':POE_MODEL,'documented_backing_model':'gpt-4o-2024-11-20',
                'actual_backing_model':None,'upstream_provider':None,'messages':messages,
                'generation_settings':settings,'temperature':TEMPERATURE,'max_completion_tokens':self.output_limit,
                'omitted_unsupported_parameters':{'response_format':'ignored by Poe','store':'ignored by Poe'},
                'research_limitations':POE_LIMITATIONS,'max_retries':0,'automatic_fallback':False,
                'status':'started','usage':None,'actual_points':None,'estimated_points':None,
                'actual_cost_usd':None,'estimated_cost_usd':None,'cost_source':'unknown'}
        try:
            if self.mode=='live':
                # Recheck daily receipt and paid gates at send time too.
                if os.getenv('ALLOW_PAID_API_CALLS','').lower()!='true' or os.getenv('ALLOW_POE_USAGE_API_CALLS','').lower()!='true':
                    raise ModelError('Poe authorization was disabled.',503)
                self.limits=reviewed_limits(self.log_dir)
                record['reviewed_cost_limits']=self.limits
                record['budget_reservation']=self.budget.reserve(run_id,messages,self.output_limit,self.limits)
                reserved=True
            write_record(self.log_dir,run_id,record)
            if self.mode=='live':
                phase='points_balance_preflight'
                data=self.sdk.get('https://api.poe.com/usage/current_balance',cast_to=dict[str,object])
                balance=data['current_point_balance']
                if isinstance(balance,bool) or not isinstance(balance,int) or balance<self.limits['points_per_request_upper_bound']:
                    raise ModelError('Poe Points are insufficient; no inference sent.',503)
                record['points_preflight']={'balance_points':balance,'sufficient':True,
                    'api_access':'Usage API authenticated; model permission remains unverified until inference'}
                # Persist preflight before any generation.
                write_record(self.log_dir,run_id,record)
            phase='inference';sent=True
            response=self.sdk.chat.completions.create(messages=messages,**settings)
            choice=response.choices[0] if response.choices else None
            usage=response.usage.model_dump() if response.usage else None
            record.update(response=response.model_dump(),response_id=response.id,model_returned=response.model,
                          usage=usage,raw_response=choice.message.content or '' if choice else '',
                          finish_reason=choice.finish_reason if choice else 'missing_choice',
                          refusal=choice.message.refusal if choice else None,
                          model_elapsed_seconds=time.monotonic()-started)
            anomalies=[]
            if self.mode=='mock':
                record.update(actual_points=None,estimated_points=0,estimated_cost_usd=0.0,cost_source='mock_zero')
            else:
                if response.model.casefold() not in {POE_MODEL,'gpt-4o-2024-11-20'}:anomalies.append('Unexpected returned model')
                if response.model=='gpt-4o-2024-11-20':record['actual_backing_model']=response.model
                upstream=getattr(response,'provider',None)
                if isinstance(upstream,str):record['upstream_provider']=upstream
                if usage is None or any(isinstance(usage.get(k),bool) or not isinstance(usage.get(k),int) or usage[k]<0
                                        for k in ['prompt_tokens','completion_tokens','total_tokens']):
                    anomalies.append('Missing or invalid Token Usage')
                # Retain raw completion even if subsequent billing lookup fails.
                write_record(self.log_dir,run_id,record)
                phase='usage_reconciliation'
                history=self.sdk.get('https://api.poe.com/usage/points_history?limit=100',cast_to=dict[str,object])
                charge=matched_charge(history,response.id)
                if charge is None:anomalies.append('No exact Usage API query_id match; liabilities remain reserved')
                else:
                    record.update(actual_points=charge['actual_points'],actual_cost_usd=charge['actual_cost_usd'],
                                  cost_source=charge['source'],usage_charge=charge)
                    if charge['actual_points']>self.limits['points_per_request_upper_bound'] or decimal_cost(charge['actual_cost_usd'])>decimal_cost(self.limits['usd_per_request_upper_bound']):
                        anomalies.append('Charge exceeded owner-reviewed reservation')
                self.budget.finish(run_id,record['actual_cost_usd'],record['actual_points']);reserved=False
            record.update(status='completed_with_anomaly' if anomalies else 'completed',transport_anomalies=anomalies,
                          elapsed_seconds=time.monotonic()-started,completed_at_utc=datetime.now(timezone.utc).isoformat())
            write_record(self.log_dir,run_id,record)
            if anomalies:
                write_record(self.log_dir/'provider_halts','poe',{'run_id':run_id,'anomalies':anomalies})
                raise ModelError(f'Poe anomaly retained without regeneration. Run: {run_id}',502)
            return record
        except Exception as exc:
            if reserved:self.budget.finish(run_id,not_sent=not sent)
            # Do not replace a completed response/anomaly record with a generic error.
            if record['status'] not in {'completed','completed_with_anomaly'}:
                record.update(status='error',error_phase=phase,elapsed_seconds=time.monotonic()-started,**error_details(exc))
                if not sent:record.update(actual_cost_usd=0.0,actual_points=0,estimated_cost_usd=0.0,estimated_points=0,cost_source='inference_not_sent')
                write_record(self.log_dir,run_id,record)
            if self.mode=='live' and sent:
                write_record(self.log_dir/'provider_halts','poe',{'run_id':run_id,'status':'halted','reason':'Review saved response/error and accounting before another request.'})
            code=504 if isinstance(exc,APITimeoutError) else 503 if isinstance(exc,(ModelError,BudgetError)) or getattr(exc,'status_code',None) in {402,429} else 502
            raise ModelError(f'Poe request stopped ({type(exc).__name__}, {phase}). Run: {run_id}',code) from exc

    def close(self):self.sdk.close()
