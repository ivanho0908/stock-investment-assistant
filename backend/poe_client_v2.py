"""Poe v2: independent balance checks, conservative accounting, no ID equality requirement."""
from datetime import datetime,timezone
import os,time
from uuid import uuid4
from openai import APITimeoutError
from backend.api_client import ModelError,write_record
from backend.budget import BudgetError,decimal_cost
from backend.poe_budget import reviewed_limits
from backend.poe_client import PoeClient,error_details
from backend.poe_accounting import valid_balance,reconcile
from backend.providers import POE_MODEL,POE_URL,POE_LIMITATIONS
from backend.settings import TEMPERATURE,VERSION


class PoeClientV2(PoeClient):
    def complete(self,messages,*,workflow='baseline',session_id=None):
        if self.mode=='live' and (self.log_dir/'provider_halts/poe-v2.json').exists():
            raise ModelError('Poe accounting or transport anomaly requires review before another call.',503)
        run_id=str(uuid4());started=time.monotonic();reserved=False;sent=False;phase='local_preflight'
        settings={'model':POE_MODEL,'temperature':TEMPERATURE,'max_completion_tokens':self.output_limit,'stream':False}
        record={'run_id':run_id,'provider':'poe','mode':self.mode,'workflow':workflow,'session_id':session_id,
                'baseline_version':VERSION if workflow=='baseline' else None,'experiment_track':'poe-gpt4o-json-accounting-v2',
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
                balance=valid_balance(data)
                if balance<self.limits['points_per_request_upper_bound']:
                    raise ModelError('Poe Points are insufficient; no inference sent.',503)
                if hasattr(self,'round_initial_balance') and self.round_initial_balance-balance+self.limits['points_per_request_upper_bound']>self.round_points_cap:
                    raise ModelError('Combined round Points ceiling would be exceeded.',503)
                record['points_preflight']={'balance_points':balance,'sufficient':True,
                    'api_access':'Usage API authenticated; model permission remains unverified until inference'}
                history_before=self.sdk.get('https://api.poe.com/usage/points_history?limit=100',cast_to=dict[str,object])
                # Persist preflight before any generation.
                write_record(self.log_dir,run_id,record)
            phase='inference';sent=True;inference_started=time.time()
            response=self.sdk.chat.completions.create(messages=messages,**settings)
            choice=response.choices[0] if response.choices else None
            usage=response.usage.model_dump() if response.usage else None
            raw = (choice.message.content or '') if choice else ''
            finish = choice.finish_reason if choice else 'missing_choice'
            refusal = choice.message.refusal if choice else None
            record.update(response=response.model_dump(),response_id=response.id,model_returned=response.model,
                          usage=usage,raw_response=raw,finish_reason=finish,refusal=refusal,
                          model_elapsed_seconds=time.monotonic()-started)
            anomalies=[]
            if self.mode=='mock':
                record.update(actual_points=None,estimated_points=0,estimated_cost_usd=0.0,cost_source='mock_zero')
            else:
                if (response.model or '').casefold() not in {POE_MODEL,'gpt-4o-2024-11-20'}:anomalies.append('Unexpected returned model')
                if response.model=='gpt-4o-2024-11-20':record['actual_backing_model']=response.model
                upstream=getattr(response,'provider',None)
                if isinstance(upstream,str):record['upstream_provider']=upstream
                if usage is None or any(isinstance(usage.get(k),bool) or not isinstance(usage.get(k),int) or usage[k]<0
                                        for k in ['prompt_tokens','completion_tokens','total_tokens']):
                    anomalies.append('Missing or invalid Token Usage')
                # Retain raw completion even if subsequent billing lookup fails.
                write_record(self.log_dir,run_id,record)
                phase='points_balance_postflight'
                after=valid_balance(self.sdk.get('https://api.poe.com/usage/current_balance',cast_to=dict[str,object]))
                phase='usage_reconciliation'
                history_after=self.sdk.get('https://api.poe.com/usage/points_history?limit=100',cast_to=dict[str,object])
                charge=reconcile(balance,after,history_before,history_after,inference_started,time.time(),usage)
                record['accounting']=charge
                if charge['status']=='confirmed':
                    record.update(actual_points=charge['actual_points'],actual_cost_usd=charge['actual_cost_usd'],
                                  cost_source=charge['source'],usage_charge=charge)
                else:record['cost_source']='estimated_unreconciled; conservative liabilities retained'
                if usage and all(isinstance(usage.get(k),int) and not isinstance(usage[k],bool) and usage[k]>=0 for k in ['prompt_tokens','completion_tokens']):
                    record['estimated_points']=(usage['prompt_tokens']*75+usage['completion_tokens']*300)/1000
                    record['estimated_cost_usd']=(usage['prompt_tokens']*2.25+usage['completion_tokens']*9)/1000000
                    record['estimate_source']='Official Poe Rates UI, input 75/output 300 Points per 1k, USD 2.25/9 per million; no conversion'
                if balance-after>self.limits['points_per_request_upper_bound']:
                    anomalies.append('Observed account depletion exceeds conservative reservation')
                if hasattr(self,'round_initial_balance') and self.round_initial_balance-after>self.round_points_cap:
                    anomalies.append('Combined observed account depletion exceeds 10% ceiling')
                if charge['actual_points'] is not None and (charge['actual_points']>self.limits['points_per_request_upper_bound'] or decimal_cost(charge['actual_cost_usd'])>decimal_cost(self.limits['usd_per_request_upper_bound'])):
                    anomalies.append('Charge exceeded reviewed reservation')
                self.budget.finish(run_id,record['actual_cost_usd'],record['actual_points']);reserved=False
            record.update(status='completed_with_anomaly' if anomalies else 'completed_unreconciled' if self.mode=='live' and record['actual_points'] is None else 'completed',transport_anomalies=anomalies,
                          elapsed_seconds=time.monotonic()-started,completed_at_utc=datetime.now(timezone.utc).isoformat())
            write_record(self.log_dir,run_id,record)
            if anomalies:
                write_record(self.log_dir/'provider_halts','poe-v2',{'run_id':run_id,'anomalies':anomalies})
                raise ModelError(f'Poe anomaly retained without regeneration. Run: {run_id}',502)
            return record
        except Exception as exc:
            if reserved:self.budget.finish(run_id,not_sent=not sent)
            # Do not replace a completed response/anomaly record with a generic error.
            if record['status'] not in {'completed','completed_unreconciled','completed_with_anomaly'}:
                record.update(status='error',error_phase=phase,elapsed_seconds=time.monotonic()-started,**error_details(exc))
                if not sent:record.update(actual_cost_usd=0.0,actual_points=0,estimated_cost_usd=0.0,estimated_points=0,cost_source='inference_not_sent')
                write_record(self.log_dir,run_id,record)
            if self.mode=='live' and sent:
                write_record(self.log_dir/'provider_halts','poe-v2',{'run_id':run_id,'status':'halted','reason':'Review saved response/error and accounting before another request.'})
            code=504 if isinstance(exc,APITimeoutError) else 503 if isinstance(exc,(ModelError,BudgetError)) or getattr(exc,'status_code',None) in {402,429} else 502
            raise ModelError(f'Poe request stopped ({type(exc).__name__}, {phase}). Run: {run_id}',code) from exc

