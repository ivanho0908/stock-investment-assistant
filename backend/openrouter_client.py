"""OpenRouter adapter using the official OpenAI SDK. No fallback or SDK retries.

Real credit/key preflights and inference are all behind the paid-approval gate.
Development uses only synthetic SDK transports, never real credentials.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import json
import os
from pathlib import Path
import time
from uuid import uuid4
from zoneinfo import ZoneInfo

import httpx
from openai import OpenAI, APIConnectionError, APIStatusError, APITimeoutError

from backend.api_client import APIClient, ModelError, mock_completion, write_record
from backend.budget import BudgetGuard, BudgetError, decimal_cost, estimate_reservation
from backend.providers import OPENROUTER_MODEL, OPENROUTER_URL, OPENROUTER_PRICING, ROUTING
from backend.settings import ROOT, TEMPERATURE, MAX_TOKENS, VERSION
from backend.provider_credits import read_confirmation


def mock_openrouter(request: httpx.Request) -> httpx.Response:
    if request.url.path.endswith('/credits'):
        return httpx.Response(200,json={'data':{'total_credits':10,'total_usage':1}})
    if request.url.path.endswith('/key'):
        return httpx.Response(200,json={'data':{'limit_remaining':5,'is_free_tier':False,'budgets':[]}})
    payload=json.loads(request.content)
    if len(payload.get('messages',[]))==1:
        data={'id':'mock-probe','object':'chat.completion','created':0,
              'choices':[{'index':0,'message':{'role':'assistant','content':'{"status":"ok"}'},'finish_reason':'stop'}],
              'usage':{'prompt_tokens':0,'completion_tokens':0,'total_tokens':0}}
    else:
        data=mock_completion(request).json()
    data.update(model='mock:'+OPENROUTER_MODEL,provider='OpenAI',id='mock-openrouter-fixture')
    data['usage']['cost']=0.0
    return httpx.Response(200,json=data)


def money_number(value) -> Decimal:
    if isinstance(value,bool) or not isinstance(value,(int,float)):
        raise ValueError('Missing numeric account/cost field')
    return decimal_cost(value)


class OpenRouterClient(APIClient):
    provider='openrouter'
    model=OPENROUTER_MODEL

    def __init__(self,mode: str='mock',sdk: OpenAI | None=None,log_dir: Path | None=None,*,output_limit: int=MAX_TOKENS):
        if mode not in {'mock','live'} or isinstance(output_limit,bool) or not 1<=output_limit<=MAX_TOKENS:
            raise ValueError('Unsupported OpenRouter mode or output limit')
        self.mode=mode
        self.output_limit=output_limit
        self.log_dir=Path(log_dir) if log_dir else ROOT/'logs'
        self.budget=BudgetGuard(self.log_dir) if mode=='live' else None
        self.routing=json.loads(json.dumps(ROUTING))
        if sdk is not None: # Explicit fixture dependency; production factory never injects an SDK.
            self.sdk=sdk
        elif mode=='mock':
            self.sdk=OpenAI(api_key='mock-not-a-real-key',base_url=OPENROUTER_URL,max_retries=0,
                            http_client=httpx.Client(transport=httpx.MockTransport(mock_openrouter)),
                            timeout=httpx.Timeout(20.0,connect=5.0))
        else:
            if os.getenv('ALLOW_PAID_API_CALLS','').lower()!='true':
                raise ModelError('Paid calls are disabled. OpenRouter requires a separate explicit owner approval.',503)
            if OPENROUTER_PRICING['checked_on']!=datetime.now(ZoneInfo('Asia/Hong_Kong')).date().isoformat():
                raise ModelError('Reverify OpenRouter pricing today before real calls.',503)
            key=os.getenv('OPENROUTER_API_KEY','').strip()
            if not key or key=='your-openrouter-key-here':
                raise ModelError('OPENROUTER_API_KEY is not configured on the server.',503)
            self.sdk=OpenAI(api_key=key,base_url=OPENROUTER_URL,max_retries=0,
                            timeout=httpx.Timeout(20.0,connect=5.0),
                            http_client=httpx.Client(timeout=httpx.Timeout(20.0,connect=5.0),follow_redirects=False))
        if self.sdk.max_retries!=0 or str(self.sdk.base_url).rstrip('/')!=OPENROUTER_URL:
            self.sdk.close()
            raise ValueError('OpenRouter requires its fixed official Base URL and zero SDK retries.')

    def check_credits(self,minimum_usd: float) -> dict:
        """Called only by an approved live completion, before any inference.

        /credits requires management credentials, which this application never
        requests. Account balance is explicitly owner-confirmed, not API-verified.
        """
        receipt=read_confirmation(self.log_dir,minimum_usd)
        key_info=self.sdk.get('/key',cast_to=dict[str,object])['data']
        available=decimal_cost(receipt['available_usd'])
        remaining=key_info.get('limit_remaining')
        if remaining is not None: available=min(available,money_number(remaining))
        for budget in key_info.get('budgets',[]):
            available=min(available,money_number(budget['remaining_usd']))
        if available<=0 or available<Decimal(str(minimum_usd)):
            raise ModelError('OpenRouter credits/key budget are insufficient; no model call was sent.',503)
        return {'status':'sufficient_for_reserved_request','checked_at_utc':datetime.now(timezone.utc).isoformat(),
                'minimum_required_usd':minimum_usd,'source':'owner-confirmed dashboard balance plus authenticated key-limit preflight',
                'account_balance_api_verified':False,'dashboard_confirmed_at_utc':receipt['confirmed_at_utc'],
                'account_details_retained':False}

    def complete(self,messages: list[dict[str,str]],*,workflow: str='baseline',session_id: str | None=None) -> dict:
        if self.mode=='live' and (self.log_dir/'provider_halts/openrouter.json').exists():
            raise ModelError('An OpenRouter anomaly was previously recorded; review before another request.',503)
        run_id=str(uuid4())
        parameters={'model':self.model,'temperature':TEMPERATURE,'max_tokens':self.output_limit,
                    'response_format':{'type':'json_object'},'stream':False,'store':False,
                    'provider':self.routing}
        record={'run_id':run_id,'mode':self.mode,'provider':self.provider,'workflow':workflow,
                'baseline_version':VERSION if workflow=='baseline' else None,
                'experiment_track':'openrouter-candidate-v1','session_id':session_id,
                'model_requested':self.model,'base_url':OPENROUTER_URL,'generation_settings':parameters,
                'temperature':TEMPERATURE,'max_completion_tokens':self.output_limit,
                'parameter_mapping':{'max_completion_tokens':'max_tokens'},
                'messages':messages,'timestamp_utc':datetime.now(timezone.utc).isoformat(),
                'pricing':dict(OPENROUTER_PRICING),'status':'started','usage':None,
                'actual_cost_usd':None,'estimated_cost_usd':None,'cost_source':'unknown',
                'max_retries':0,'upstream_provider':None,
                'research_limitations':['New provider and explicit snapshot; do not overwrite or pool with the original OpenAI track.',
                    'Upstream pin does not freeze region/hardware or guarantee provider-side identical handling.',
                    'store=False is requested; OpenRouter/provider data-retention policies are separate.']}
        reserved=False
        phase='budget_or_audit'
        started=time.monotonic()
        try:
            estimate=estimate_reservation(messages,self.output_limit,0,OPENROUTER_PRICING)
            if self.budget:
                record['budget_reservation']=self.budget.reserve(run_id,messages,self.output_limit,0,OPENROUTER_PRICING)
                reserved=True
            try:
                write_record(self.log_dir,run_id,record)
            except OSError:
                if reserved:self.budget.finish(run_id,None,not_sent=True)
                raise
            phase='credit_preflight'
            started=time.monotonic()
            if self.mode=='live':
                try:
                    record['credit_preflight']=self.check_credits(estimate['reserved_usd'])
                except Exception as credit_exc:
                    if reserved:self.budget.finish(run_id,None,not_sent=True)
                    reserved=False
                    if isinstance(credit_exc,BudgetError):
                        raise ModelError('Invalid credit confirmation; no inference sent.',503) from credit_exc
                    raise
            else:record['credit_preflight']={'status':'simulated_not_real_account_verification'}
            phase='inference'
            response=self.sdk.chat.completions.create(
                model=self.model,messages=messages,temperature=TEMPERATURE,max_tokens=self.output_limit,
                response_format={'type':'json_object'},stream=False,store=False,
                extra_body={'provider':self.routing})
        except BudgetError as exc:
            raise ModelError(str(exc),503) from exc
        except (APIConnectionError,APIStatusError,ModelError,ValueError,KeyError,TypeError) as exc:
            if reserved:self.budget.finish(run_id,None)
            if phase=='credit_preflight':
                record.update(estimated_cost_usd=0.0,cost_source='inference_not_sent')
            code=504 if isinstance(exc,APITimeoutError) else 503 if isinstance(exc,ModelError) or getattr(exc,'status_code',None) in {402,429} else 502
            record.update(status='error',error_type=type(exc).__name__,error_phase=phase,
                          http_status=getattr(exc,'status_code',None),elapsed_seconds=time.monotonic()-started)
            # No raw exception message, headers or account response: these can contain credentials.
            write_record(self.log_dir,run_id,record)
            raise ModelError(f'OpenRouter request stopped ({type(exc).__name__}, {phase}). Run: {run_id}',code) from exc
        usage=response.usage.model_dump() if response.usage else None
        estimated=None
        actual=None
        anomalies=[]
        if usage:
            cached=(usage.get('prompt_tokens_details') or {}).get('cached_tokens') or 0
            estimated=((usage['prompt_tokens']-cached)*2.5+cached*1.25+usage['completion_tokens']*10)/1e6
            if usage.get('cost') is not None:
                try:actual=float(money_number(usage['cost']))
                except (ValueError,BudgetError):anomalies.append('Invalid provider-reported cost')
        if self.mode=='mock':estimated=0.0;actual=None
        upstream=getattr(response,'provider',None)
        if not isinstance(upstream,str):upstream=None
        if self.mode=='live':
            if usage is None:anomalies.append('Token usage is missing')
            if response.model!=self.model:anomalies.append('Returned model differs from pinned snapshot')
            if upstream and upstream.casefold()!='openai':anomalies.append('Reported upstream differs from pinned provider')
            if actual is not None and actual>estimate['reserved_usd']:anomalies.append('Reported cost exceeds conservative reservation')
        choice=response.choices[0] if response.choices else None
        record.update(status='completed' if not anomalies else 'completed_with_anomaly',response=response.model_dump(),
                      response_id=response.id,model_returned=response.model,upstream_provider=upstream,
                      system_fingerprint=response.system_fingerprint,usage=usage,actual_cost_usd=actual,
                      estimated_cost_usd=estimated,cost_source='mock_zero' if self.mode=='mock' else 'provider_reported_usage.cost' if actual is not None else 'token_rate_estimate' if estimated is not None else 'unknown',
                      raw_response=choice.message.content or '' if choice else '',
                      finish_reason=choice.finish_reason if choice else 'missing_choice',
                      refusal=choice.message.refusal if choice else None,transport_anomalies=anomalies,
                      elapsed_seconds=time.monotonic()-started,completed_at_utc=datetime.now(timezone.utc).isoformat())
        if self.budget:self.budget.finish(run_id,actual if actual is not None else None if anomalies else estimated)
        write_record(self.log_dir,run_id,record)
        if anomalies:
            write_record(self.log_dir/'provider_halts','openrouter',{'run_id':run_id,'status':'halted','anomalies':anomalies})
            raise ModelError(f'OpenRouter response anomaly retained without correction. Run: {run_id}',502)
        return record

    def close(self) -> None:
        self.sdk.close()
