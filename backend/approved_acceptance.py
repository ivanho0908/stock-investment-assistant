"""Execute the explicitly approved 2026-11-16 acceptance, one request per stage.

Original 2026-11-15 Baseline/environment snapshots remain byte-for-byte intact.
Today's independently reviewed rates and approval are additive provenance.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
from uuid import uuid4

from dotenv import load_dotenv

from backend.api_client import APIClient, ModelError, PRICING
from backend.baseline import Baseline, PROMPT, PROMPT_SHA256, resolve_conditions
from backend.budget import BudgetGuard, estimate_reservation, input_token_bound
from backend.chat import ChatService
from backend.chat_schemas import ChatRequest
from backend.conversations import ConversationStore
from backend.final_acceptance import CONNECTION_MESSAGES, MESSAGES, save_once
from backend.schemas import RecommendRequest
from backend.settings import ROOT, MODEL, MAX_TOKENS, TEMPERATURE, load_parameters

BASE=ROOT/'experiments'
ACCEPTANCE=BASE/'acceptance'
APPROVAL=ACCEPTANCE/'approval_20261116.json'
ORDER=['connection','chat_1','chat_2','chat_3','chat_4','P1','P2','P3']


def verify_originals() -> dict:
    freeze=json.loads((BASE/'baseline/baseline_config.json').read_text())
    for name,digest in freeze['source_sha256'].items():
        if hashlib.sha256((ROOT/name).read_bytes()).hexdigest()!=digest:
            raise RuntimeError('Frozen Baseline source or experiment configuration changed.')
    environment=json.loads((ACCEPTANCE/'execution_environment.json').read_text())
    for name,digest in environment['source_sha256'].items():
        if hashlib.sha256((ROOT/name).read_bytes()).hexdigest()!=digest:
            raise RuntimeError('Previously reviewed execution source changed.')
    if (BASE/'baseline/baseline_prompt.txt').read_bytes()!=PROMPT.encode():
        raise RuntimeError('Frozen Prompt bytes changed.')
    if freeze['prompt_sha256']!=PROMPT_SHA256:
        raise RuntimeError('Frozen Prompt hash changed.')
    settings=freeze['generation_settings']
    if settings['model']!=MODEL or settings['temperature']!=TEMPERATURE or settings['max_completion_tokens']!=MAX_TOKENS:
        raise RuntimeError('Frozen generation settings mismatch.')
    return freeze


def today_pricing() -> dict:
    # These numerical rates were fetched from the official model page on this date.
    rates={**PRICING,'checked_on':'2026-11-16'}
    freeze=json.loads((BASE/'baseline/baseline_config.json').read_text())
    for key in ('input_per_million','cached_input_per_million','output_per_million'):
        if rates[key]!=freeze['pricing_snapshot'][key]:
            raise RuntimeError('Rate changed; approved cost plan needs review before a call.')
    return rates


def initialize() -> None:
    freeze=verify_originals()
    status=BudgetGuard(ROOT/'logs').status()
    document={'approved_date_asia_shanghai':'2026-11-16',
              'authorization':'Owner explicitly approved 8 primary GPT-4o calls in this chat.',
              'experiment_id':freeze['experiment_id'],'max_primary_calls':8,'automatic_retries':0,
              'round_budget_usd':1.20,'project_budget_usd':5.0,
              'opening_project_charged_or_reserved_usd':status['charged_or_reserved_usd'],
              'stage_order':ORDER,'stop_policy':'Any API/model/budget anomaly stops the round. No retries or fallback.',
              'pricing_review':today_pricing(),'original_snapshots_preserved':True,
              'controller_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    if APPROVAL.exists():
        old=json.loads(APPROVAL.read_text())
        if old!=document:
            # Opening expenditure changes after the first request; the stored opening is authoritative.
            for key in ('stage_order','max_primary_calls','round_budget_usd','project_budget_usd','pricing_review','controller_sha256'):
                if old[key]!=document[key]:
                    raise RuntimeError('Approval record changed; review required.')
        return
    if list((ACCEPTANCE/'intents').glob('*.json')):
        raise RuntimeError('Existing attempts require reconciliation before initializing approval.')
    save_once(APPROVAL,document)


def check_stage(stage: str) -> dict:
    verify_originals()
    approval=json.loads(APPROVAL.read_text())
    if approval['controller_sha256']!=hashlib.sha256(Path(__file__).read_bytes()).hexdigest():
        raise RuntimeError('Approved controller changed.')
    if list((ACCEPTANCE/'failures').glob('*.json')):
        raise RuntimeError('A failure was recorded. The approved round is stopped.')
    completed=[]
    if (ACCEPTANCE/'connection.json').exists(): completed.append('connection')
    completed += [f'chat_{i}' for i in range(1,5) if (ACCEPTANCE/f'chat_{i}.json').exists()]
    completed += [p for p in ('P1','P2','P3') if (BASE/'baseline'/f'{p}_raw.json').exists()]
    if len(completed)>=8 or completed!=ORDER[:len(completed)] or stage!=ORDER[len(completed)]:
        raise RuntimeError('Stage is duplicate, out of order, or exceeds eight approved requests.')
    intents=list((ACCEPTANCE/'intents').glob('*.json'))
    if len(intents)!=len(completed):
        raise RuntimeError('An uncompleted intent exists; stop rather than resending.')
    if stage!='connection' and not json.loads((ACCEPTANCE/'connection.json').read_text()).get('accepted'):
        raise RuntimeError('Connection did not pass.')
    return approval


class ApprovedClient(APIClient):
    def __init__(self, approval: dict, output_limit: int):
        load_dotenv(ROOT/'.env',override=False)
        if not os.getenv('OPENAI_API_KEY','').strip():
            raise RuntimeError('API Key is missing.')
        # Process-local activation is explicitly authorized; .env stays untouched.
        os.environ['ALLOW_PAID_API_CALLS']='true'
        PRICING.update(approval['pricing_review'])
        self.approval=approval
        self.calls=0
        super().__init__('live',output_limit=output_limit,max_retries=0)

    def complete(self,messages,**kwargs):
        if self.calls or self.sdk.max_retries!=0:
            raise RuntimeError('Only one SDK completion with zero retries is allowed per stage.')
        estimate=estimate_reservation(messages,self.output_limit,0,PRICING)
        status=self.budget.status()
        used=Decimal(str(status['charged_or_reserved_usd']))-Decimal(str(self.approval['opening_project_charged_or_reserved_usd']))
        if used<0 or used+Decimal(str(estimate['reserved_usd']))>Decimal('1.20'):
            raise RuntimeError('This request would exceed the approved round US$1.20 bound.')
        self.calls+=1
        result=super().complete(messages,**kwargs)
        if result['model_returned']!='gpt-4o' and not result['model_returned'].startswith('gpt-4o-20'):
            raise RuntimeError('Unexpected returned model ID; original API audit saved. Stop.')
        if not result['usage'] or result['estimated_cost_usd'] is None:
            raise RuntimeError('Token usage/cost is unavailable; API audit saved. Stop.')
        return result


def safe_failure(stage: str, exc: Exception) -> dict:
    code=None
    cause=exc.__cause__
    if cause is not None and isinstance(getattr(cause,'body',None),dict):
        body=cause.body
        error=body.get('error',body)
        candidate=error.get('code') if isinstance(error,dict) else None
        if candidate in {'insufficient_quota','invalid_api_key','model_not_found','rate_limit_exceeded','billing_hard_limit_reached','permission_denied'}:
            code=candidate
    result={'stage':stage,'status':'stopped_no_retry','error_type':type(exc).__name__,
            'http_status':getattr(cause,'status_code',None),'provider_error_code':code,
            'timestamp_utc':datetime.now(timezone.utc).isoformat(),
            'detail':str(exc) if isinstance(exc,ModelError) else 'Stopped; inspect preserved audit records. No subsequent stage is allowed.'}
    save_once(ACCEPTANCE/'failures'/f'{stage}.json',result)
    return result


def run(stage: str) -> dict:
    approval=check_stage(stage)
    freeze=verify_originals()
    output_limit=64 if stage=='connection' else 2000
    client=ApprovedClient(approval,output_limit)
    save_once(ACCEPTANCE/'intents'/f'{stage}.json',{
        'stage':stage,'timestamp_utc':datetime.now(timezone.utc).isoformat(),
        'automatic_retries':0,'status':'one_shot_intent_no_resend','approval_file':APPROVAL.name})
    try:
        if stage=='connection':
            record=client.complete(CONNECTION_MESSAGES,workflow='connection_acceptance')
            accepted=record['finish_reason']=='stop' and json.loads(record['raw_response'])=={'status':'ok'}
            result={'experiment_id':freeze['experiment_id'],'source':'real_api','record':record,'accepted':accepted}
            save_once(ACCEPTANCE/'connection.json',result)
            if not accepted: raise RuntimeError('Connection output acceptance failed.')
            return {'stage':stage,'accepted':True,'run_id':record['run_id'],'model_returned':record['model_returned'],
                    'usage':record['usage'],'estimated_cost_usd':record['estimated_cost_usd'],'elapsed_seconds':record['elapsed_seconds']}
        if stage.startswith('chat_'):
            store=ConversationStore()
            session_path=ACCEPTANCE/'chat_session.json'
            if not session_path.exists():
                session=store.create('P1')
                save_once(session_path,{'session_id':session['session_id'],'profile_id':'P1'})
            session_id=json.loads(session_path.read_text())['session_id']
            index=int(stage[-1])-1
            session=store.get(session_id)
            if session['revision']!=index: raise RuntimeError('Chat session revision changed; stop.')
            result=ChatService(client,store).send(ChatRequest(session_id=session_id,request_id=str(uuid4()),message=MESSAGES[index],profile_id='P1'))
            save_once(ACCEPTANCE/f'{stage}.json',{'source':'real_api_interactive_demo','result':result})
            return {'stage':stage,'run_id':result['run_id'],'assistant_message':result['assistant_message'],
                    'portfolio':result['portfolio'],'issues':result['issues'],'usage':result['usage'],
                    'estimated_cost_usd':result['estimated_cost_usd']}
        request=RecommendRequest(profile_id=stage)
        conditions=resolve_conditions(request)
        messages=[{'role':'system','content':PROMPT},{'role':'user','content':json.dumps(conditions.model_dump(),sort_keys=True)}]
        if input_token_bound(messages)>2048: raise RuntimeError('Reviewed Baseline input bound exceeded.')
        result=Baseline(client).recommend(request)
        record=json.loads((ROOT/'logs'/f'{result.run_id}.json').read_text())
        profile=next(p for p in freeze['profiles'] if p['profile_id']==stage)
        artifact={'experiment_id':freeze['experiment_id'],'source':'real_api','workflow':'baseline',
                  'profile':profile,'generation_settings':freeze['generation_settings'],
                  'input_messages':messages,'record':record,'assessment':result.model_dump(),
                  'pricing_review':approval['pricing_review'],'approval_file':APPROVAL.name}
        save_once(BASE/'baseline'/f'{stage}_raw.json',artifact)
        return {'stage':stage,'run_id':result.run_id,'portfolio':result.recommendation.model_dump() if result.recommendation else None,
                'issues':result.issues,'usage':result.usage,'estimated_cost_usd':result.estimated_cost_usd}
    except Exception as exc:
        return safe_failure(stage,exc)
    finally:
        client.close()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage',choices=['initialize']+ORDER)
    args=parser.parse_args()
    if args.stage=='initialize':
        initialize()
        print(json.dumps({'status':'approval_recorded_no_api_call','max_calls':8,'round_cap_usd':1.20}))
    else:
        print(json.dumps(run(args.stage),indent=2,ensure_ascii=False))


if __name__=='__main__':main()
