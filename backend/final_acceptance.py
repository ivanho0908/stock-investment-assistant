"""Offline preparation and explicitly gated, one-shot real acceptance stages.

prepare never creates a live client. Each paid stage requires --approved AND
existing user-configured live/paid flags. It never changes environment flags.
"""
from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
from uuid import uuid4

from dotenv import load_dotenv

from backend.api_client import APIClient, PRICING, ModelError
from backend.baseline import Baseline, PROMPT, PROMPT_SHA256, resolve_conditions
from backend.budget import BudgetGuard, estimate_reservation, input_token_bound
from backend.chat import ChatService
from backend.chat_schemas import ChatRequest
from backend.conversations import ConversationStore
from backend.schemas import RecommendRequest
from backend.settings import ROOT, MODEL, VERSION, TEMPERATURE, MAX_TOKENS, load_parameters

MESSAGES = [
    'Recommend a hypothetical portfolio for my investment profile.',
    'Why would you recommend Microsoft instead of Tesla?',
    'What if I want to keep 40% of my budget in cash?',
    'Explain the main risks of this portfolio in simple terms.',
]
CONNECTION_MESSAGES = [{'role':'user','content':'Return only this JSON object: {"status":"ok"}.'}]


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def save_once(path: Path, value: dict | str) -> None:
    """Never replace an existing artifact, including failed/incomplete attempts."""
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = value if isinstance(value,str) else json.dumps(value,indent=2,ensure_ascii=False,allow_nan=False)+'\n'
    fd = os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    with os.fdopen(fd,'w') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def source_hashes() -> dict:
    names = ('experiment_config.json','experiment_lock.json','profiles.json',
             'backend/baseline.py','backend/schemas.py','backend/settings.py','baseline_manifest.json')
    return {name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in names}


def paid_plan(prior: float = 0.0) -> dict:
    estimates = [('connection',1,128,16,1024,64),
                 ('P1_chat_1',1,1000,900,24000,2000),
                 ('P1_chat_2',1,2200,400,24000,2000),
                 ('P1_chat_3',1,3000,1000,24000,2000),
                 ('P1_chat_4',1,4500,500,24000,2000),
                 ('baseline_P1_P2_P3',3,400,1000,2048,2000)]
    rows=[]
    for name,count,expected_in,expected_out,input_cap,output_cap in estimates:
        cost=lambda i,o:(i*PRICING['input_per_million']+o*PRICING['output_per_million'])/1e6
        rows.append({'stage':name,'calls':count,'expected_input_tokens_per_call':expected_in,
                     'expected_output_tokens_per_call':expected_out,'input_token_bound_cap':input_cap,
                     'max_output_tokens':output_cap,'expected_cost_usd':round(count*cost(expected_in,expected_out),8),
                     'single_attempt_total_ceiling_usd':round(count*cost(input_cap,output_cap),8)})
    ceiling=round(sum(r['single_attempt_total_ceiling_usd'] for r in rows),8)
    return {'requested_model':MODEL,'primary_calls':8,'sdk_automatic_retries':0,'rows':rows,
            'expected_input_tokens':sum(r['calls']*r['expected_input_tokens_per_call'] for r in rows),
            'expected_output_tokens':sum(r['calls']*r['expected_output_tokens_per_call'] for r in rows),
            'expected_cost_usd':round(sum(r['expected_cost_usd'] for r in rows),8),
            'single_attempt_total_ceiling_usd':ceiling,
            'planning_ceiling_including_two_additional_attempts_per_call_usd':round(ceiling*3,8),
            'prior_verified_local_cost_usd':prior,'project_total_limit_usd':5.0,'pricing':dict(PRICING),
            'retry_policy':'Stop on request failure. No automatic or manual retries without separate review/approval.',
            'approval_status':'pending; this file is a plan, not authorization',
            'account_billing_verified':False}


def prepare(base: Path = ROOT/'experiments') -> dict:
    config,profiles = load_parameters()
    manifest=json.loads((ROOT/'baseline_manifest.json').read_text())
    if manifest['prompt_sha256']!=PROMPT_SHA256 or manifest['prompt']!=PROMPT:
        raise RuntimeError('Existing baseline manifest does not match the fixed Prompt.')
    experiment_id=f"{config['experiment_id']}-B-baseline-v1-20261115"
    baseline=base/'baseline'
    settings={'model':MODEL,'temperature':TEMPERATURE,'max_completion_tokens':MAX_TOKENS,
              'response_format':{'type':'json_object'},'store':False,
              'timeout_seconds':20,'connect_timeout_seconds':5,'sdk_max_retries':0,
              'other_generation_parameters':'SDK/provider defaults; none added to the original baseline request'}
    freeze={'experiment_id':experiment_id,'prepared_at_utc':now(),'status':'frozen_conditions_only_no_responses',
            'baseline_version':VERSION,'prompt_sha256':PROMPT_SHA256,'source_sha256':source_hashes(),
            'generation_settings':settings,'pricing_snapshot':dict(PRICING),
            'tickers':config['tickers'],'history':config['history'],'holdout':config['test_period'],
            'profiles':profiles['profiles'],'independent_requests':True,
            'model_input_fields':['budget_usd','risk_preference','investment_horizon_months','max_single_stock_weight','allowed_tickers'],
            'limitations':['Retrospective holdout, not a prospective prediction.',
                          'Potential pretrained future-event knowledge; look-ahead bias is not fully excluded.',
                          'Model alias may resolve differently over time; preserve returned model IDs.',
                          'Transport retries disabled for acceptance; model generation settings unchanged.']}
    if (baseline/'baseline_config.json').exists():
        existing=json.loads((baseline/'baseline_config.json').read_text())
        verify_freeze(base)
        return existing
    save_once(baseline/'baseline_prompt.txt',PROMPT) # exact bytes; no trailing newline
    save_once(baseline/'baseline_prompt_hash.txt',PROMPT_SHA256+'\n')
    save_once(baseline/'baseline_config.json',freeze)
    status=BudgetGuard(ROOT/'logs').status()
    save_once(base/'acceptance'/'paid_call_plan.json',paid_plan(status['prior_verified_local_cost_usd']+status['known_guarded_cost_usd']))
    save_once(base/'acceptance'/'preparation.json',{'status':'awaiting_credentials_and_explicit_paid_approval',
              'created_at_utc':now(),'experiment_id':experiment_id,'real_calls_executed':0,'budget':status})
    return freeze


def verify_freeze(base: Path) -> dict:
    baseline=base/'baseline'
    freeze=json.loads((baseline/'baseline_config.json').read_text())
    if freeze['source_sha256']!=source_hashes():
        raise RuntimeError('Frozen source/configuration changed; stop and review rather than silently refreezing.')
    if (baseline/'baseline_prompt.txt').read_text()!=PROMPT or freeze['prompt_sha256']!=PROMPT_SHA256:
        raise RuntimeError('Saved Baseline Prompt changed.')
    if (baseline/'baseline_prompt_hash.txt').read_text().strip()!=PROMPT_SHA256:
        raise RuntimeError('Saved Prompt hash changed.')
    environment_path=base/'acceptance'/'execution_environment.json'
    if environment_path.exists():
        environment=json.loads(environment_path.read_text())
        for name,digest in environment['source_sha256'].items():
            if hashlib.sha256((ROOT/name).read_bytes()).hexdigest()!=digest:
                raise RuntimeError('Execution source changed since final preparation; review before paid calls.')
    if freeze['pricing_snapshot']!=PRICING:
        raise RuntimeError('Pricing changed since preparation; review the cost plan before paid calls.')
    return freeze


def live_client(approved: bool, output_limit: int = MAX_TOKENS) -> APIClient:
    if not approved:
        raise RuntimeError('Explicit paid approval is required. No client or API call was created.')
    load_dotenv(ROOT/'.env',override=False)
    if os.getenv('LLM_MODE','mock')!='live' or os.getenv('ALLOW_PAID_API_CALLS','').lower()!='true':
        raise RuntimeError('Owner-configured live mode and paid-call flag are required; this runner never enables them.')
    if not os.getenv('OPENAI_API_KEY','').strip():
        raise RuntimeError('OPENAI_API_KEY is missing. Configure it locally without printing it.')
    return APIClient('live',output_limit=output_limit,max_retries=0)


def connection_passed(base: Path) -> bool:
    path=base/'acceptance'/'connection.json'
    return path.exists() and json.loads(path.read_text()).get('accepted') is True


def attempt_once(base: Path, stage: str, messages: list[dict], input_cap: int, action):
    if input_token_bound(messages)>input_cap:
        raise RuntimeError('Conservative input bound exceeds the reviewed per-call cost plan; no request sent.')
    save_once(base/'acceptance'/'intents'/f'{stage}.json',{
        'stage':stage,'timestamp_utc':now(),'status':'one_shot_intent_do_not_retry',
        'input_messages':messages,'input_tokens_upper_bound':input_token_bound(messages),
        'pricing':dict(PRICING),'note':'If execution is interrupted, inspect audit logs before any recovery.'})
    try:
        return action()
    except Exception as exc:
        # Only exception class and sanitized API error are saved, never SDK headers/key.
        save_once(base/'acceptance'/'failures'/f'{stage}.json',{
            'stage':stage,'status':'failed_or_interrupted_no_automatic_retry','timestamp_utc':now(),
            'error_type':type(exc).__name__,
            'detail':str(exc) if isinstance(exc,ModelError) else 'Review local audit records; no retry was made.'})
        raise


def run_connection(base: Path, approved: bool) -> dict:
    freeze=verify_freeze(base)
    client=live_client(approved,64)
    try:
        record=attempt_once(base,'connection',CONNECTION_MESSAGES,1024,
                            lambda:client.complete(CONNECTION_MESSAGES,workflow='connection_acceptance'))
    finally:
        client.close()
    try:
        valid_json=json.loads(record['raw_response'])=={'status':'ok'}
    except ValueError:
        valid_json=False
    result={'experiment_id':freeze['experiment_id'],'source':'real_api','record':record,
            'accepted':bool(valid_json and record['usage'] and record['finish_reason']=='stop'
                            and (record['model_returned']=='gpt-4o' or record['model_returned'].startswith('gpt-4o-20')))}
    save_once(base/'acceptance'/'connection.json',result)
    return result


def run_chat(base: Path, approved: bool, session_id: str | None = None) -> dict:
    verify_freeze(base)
    if not connection_passed(base):
        raise RuntimeError('The one-shot connection acceptance must pass before real chat.')
    client=live_client(approved)
    store=ConversationStore() # browser can restore the same existing P1 session
    session=store.get(session_id) if session_id else store.create('P1')
    if session['profile_id']!='P1' or session['messages']:
        client.close()
        raise RuntimeError('Real chat acceptance requires an empty P1 conversation.')
    save_once(base/'acceptance'/'chat_session.json',{'session_id':session['session_id'],'profile_id':'P1'})
    results=[]
    try:
        for index,message in enumerate(MESSAGES,1):
            # Bound the exact request assembled by the existing ChatService before SDK submission.
            original=client.complete
            def bounded(messages, **kwargs):
                if input_token_bound(messages)>24000:
                    raise RuntimeError('Chat context exceeds the reviewed 24,000-token conservative cap.')
                return original(messages,**kwargs)
            client.complete=bounded
            request=ChatRequest(session_id=session['session_id'],request_id=str(uuid4()),message=message,profile_id='P1')
            result=attempt_once(base,f'chat_{index}',[{'role':'user','content':message}],24000,
                                lambda:ChatService(client,store).send(request))
            client.complete=original
            save_once(base/'acceptance'/f'chat_{index}.json',{'source':'real_api_interactive_demo','result':result})
            results.append(result)
    finally:
        client.close()
    third=results[2]['current_portfolio']
    budget=results[2]['conditions']['budget_usd']
    checks={'first_valid_portfolio':results[0]['portfolio'] is not None,
            'all_profiles_P1':all(r['profile_id']=='P1' for r in results),
            'no_output_schema_or_allocation_issues':all(not r['issues'] for r in results),
            'cash_40_percent':bool(third and abs(third['remaining_cash']-budget*.4)<=.01),
            'risk_reply_did_not_replace_portfolio':results[3]['portfolio'] is None and results[3]['current_portfolio']==third}
    summary={'source':'real_api_interactive_demo','session_id':session['session_id'],
             'checks':checks,'automated_checks_passed':all(checks.values()),
             'semantic_context_review':'pending human-readable review of saved raw replies',
             'frontend_live_rendering':'pending browser reload of this same session; no extra model call needed'}
    save_once(base/'acceptance'/'chat_acceptance.json',summary)
    return summary


def run_baseline(base: Path, approved: bool) -> list[dict]:
    freeze=verify_freeze(base)
    if not connection_passed(base) or not (base/'acceptance'/'chat_acceptance.json').exists():
        raise RuntimeError('Complete connection and chat stages before official Baseline generation.')
    client=live_client(approved)
    results=[]
    try:
        for profile in freeze['profiles']:
            profile_id=profile['profile_id']
            request=RecommendRequest(profile_id=profile_id)
            conditions=resolve_conditions(request)
            messages=[{'role':'system','content':PROMPT},
                      {'role':'user','content':json.dumps(conditions.model_dump(),sort_keys=True)}]
            result=attempt_once(base,profile_id,messages,2048,lambda:Baseline(client).recommend(request))
            record=json.loads((client.log_dir/f'{result.run_id}.json').read_text())
            artifact={'experiment_id':freeze['experiment_id'],'source':'real_api','workflow':'baseline',
                      'profile':profile,'generation_settings':freeze['generation_settings'],
                      'input_messages':messages,'record':record,'assessment':result.model_dump()}
            save_once(base/'baseline'/f'{profile_id}_raw.json',artifact)
            results.append(artifact)
    finally:
        client.close()
    save_once(base/'baseline'/'baseline_run_log.json',{'experiment_id':freeze['experiment_id'],
              'completed_at_utc':now(),'run_ids':[r['record']['run_id'] for r in results],
              'primary_generations_per_profile':1,'automatic_retries':0})
    save_once(base/'baseline'/'baseline_metadata.json',{'experiment_id':freeze['experiment_id'],
              'prompt_sha256':PROMPT_SHA256,'source':'real_api','profile_ids':['P1','P2','P3'],
              'returned_model_ids':[r['record']['model_returned'] for r in results],
              'token_usage':[r['record']['usage'] for r in results],
              'known_estimated_total_cost_usd':sum(r['record']['estimated_cost_usd'] or 0 for r in results),
              'cost_incomplete':any(r['record']['estimated_cost_usd'] is None for r in results),
              'limitations':freeze['limitations']})
    table=io.StringIO()
    writer=csv.writer(table)
    writer.writerow(['experiment_id','profile_id','ticker','amount_usd','allocation_percentage','remaining_cash_usd','issues'])
    for item in results:
        result=item['assessment'];portfolio=result['recommendation']
        for stock in (portfolio['recommended_stocks'] if portfolio else []) or [{}]:
            writer.writerow([freeze['experiment_id'],result['profile_id'],stock.get('ticker',''),stock.get('amount_usd',''),
                             stock.get('allocation_percentage',''),portfolio['remaining_cash_usd'] if portfolio else '',
                             ' | '.join(result['issues'])])
    save_once(base/'baseline'/'baseline_summary.csv',table.getvalue())
    report=['# Baseline Acceptance Report','',f"Experiment: {freeze['experiment_id']}",'',
            'Original results are retained without correction. No holdout returns were calculated.','']
    for item in results:
        result=item['assessment'];portfolio=result['recommendation']
        report.extend([f"## {result['profile_id']}",f"Run: {result['run_id']}",
                       f"Output issues: {json.dumps(result['issues'],ensure_ascii=False)}",
                       f"Parsed JSON: {portfolio is not None}",
                       f"Reasons present: {bool(portfolio) and all(s['reason'].strip() for s in portfolio['recommended_stocks'])}",
                       f"Purchase steps present: {bool(portfolio) and any(s.strip() for s in portfolio['basic_purchase_steps'])}",''])
    report.extend(['## Fact review','Business/forecast assertions remain unverified unless separately supported by traceable sources.',
                   'Review raw reasons manually; automated allocation checks cannot establish factual accuracy.',
                   'Retrospective holdout and potential pretrained future knowledge prevent a claim of fully excluded look-ahead bias.'])
    text='\n'.join(report)+'\n'
    save_once(base/'baseline'/'acceptance_report.md',text)
    # The immutable official copy above is authoritative. The root report is a current status view.
    if base.resolve() == (ROOT/'experiments').resolve():
        (ROOT/'BASELINE_ACCEPTANCE_REPORT.md').write_text(text)
    return results


def main() -> None:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage',choices=['prepare','connection','chat','baseline'])
    parser.add_argument('--approved',action='store_true',help='Requires prior explicit owner approval; never enables environment flags')
    parser.add_argument('--session-id',help='Optional empty P1 browser session, so live replies can be viewed on refresh')
    args=parser.parse_args()
    base=ROOT/'experiments'
    if args.stage=='prepare':
        result=prepare(base)
        print(json.dumps({'status':'prepared_no_paid_calls','experiment_id':result['experiment_id']},indent=2))
        return
    action={'connection':lambda:run_connection(base,args.approved),
            'chat':lambda:run_chat(base,args.approved,args.session_id),
            'baseline':lambda:run_baseline(base,args.approved)}[args.stage]
    action()
    print(json.dumps({'status':'stage_saved','stage':args.stage}))


if __name__=='__main__':
    main()
