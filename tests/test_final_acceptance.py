"""Free-only cost/archiving tests. Every SDK fixture uses MockTransport."""
from decimal import Decimal
import json
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import httpx
import pytest

from backend.api_client import APIClient, PRICING, ModelError
from backend.baseline import PROMPT, PROMPT_SHA256, Baseline
from backend.budget import BudgetGuard, BudgetError, estimate_reservation, input_token_bound
from backend.final_acceptance import (prepare, verify_freeze, paid_plan, save_once, live_client,
                                      run_connection, run_baseline, run_chat, attempt_once, MESSAGES)
from backend.chat import ChatService
from backend.chat_schemas import ChatRequest
from backend.conversations import ConversationStore
from backend.schemas import RecommendRequest
from backend.settings import ROOT
from tests.test_baseline import sdk_for, completion, portfolio


def test_pricing_plan_reserves_and_bounds():
    plan=paid_plan()
    assert plan['primary_calls']==8 and plan['sdk_automatic_retries']==0
    assert plan['expected_input_tokens']==12028 and plan['expected_output_tokens']==5816
    assert plan['expected_cost_usd']==pytest.approx(.08823)
    assert plan['single_attempt_total_ceiling_usd']==pytest.approx(.39856)
    assert plan['planning_ceiling_including_two_additional_attempts_per_call_usd']==pytest.approx(1.19568)
    assert plan['planning_ceiling_including_two_additional_attempts_per_call_usd']<5
    assert plan['approval_status'].startswith('pending')


def test_guard_counts_prior_verified_live_cost_and_rejects_excess(tmp_path):
    (tmp_path/'previous.json').write_text(json.dumps({'run_id':'old','mode':'live','estimated_cost_usd':4.99}))
    guard=BudgetGuard(tmp_path)
    with pytest.raises(BudgetError,match='US\\$5'):
        guard.reserve('new',[{'role':'user','content':'test'}],2000,2,PRICING)
    assert guard.status()['charged_or_reserved_usd']==4.99


def test_guard_unknown_previous_cost_fails_closed(tmp_path):
    (tmp_path/'previous.json').write_text(json.dumps({'mode':'live','estimated_cost_usd':None}))
    with pytest.raises(BudgetError,match='unknown cost'):
        BudgetGuard(tmp_path).reserve('new',[],64,0,PRICING)


def test_guard_atomic_cumulative_and_retry_liability(tmp_path):
    a=BudgetGuard(tmp_path);b=BudgetGuard(tmp_path)
    reservation=a.reserve('one',[{'role':'user','content':'hello'}],2000,2,PRICING)
    expected=estimate_reservation([{'role':'user','content':'hello'}],2000,2,PRICING)
    assert reservation['reserved_usd']==expected['per_attempt_upper_usd']*3
    assert b.status()['charged_or_reserved_usd']==reservation['reserved_usd']
    a.finish('one',.001)
    assert b.status()['charged_or_reserved_usd']==pytest.approx(.001+2*reservation['per_attempt_upper_usd'])
    assert b.status()['known_guarded_cost_usd']==.001
    # The completed audit record is not double-counted after being settled in the ledger.
    (tmp_path/'one.json').write_text(json.dumps({'run_id':'one','mode':'live','estimated_cost_usd':.001}))
    assert b.status()['prior_verified_local_cost_usd']==0
    with pytest.raises(BudgetError,match='duplicate'):
        b.reserve('one',[],64,0,PRICING)


def test_unknown_and_not_sent_reservations(tmp_path):
    guard=BudgetGuard(tmp_path)
    r=guard.reserve('unknown',[],64,0,PRICING)
    guard.finish('unknown',None)
    assert guard.status()['charged_or_reserved_usd']==r['reserved_usd']
    guard.reserve('not_sent',[],64,0,PRICING)
    guard.finish('not_sent',None,not_sent=True)
    assert guard.status()['charged_or_reserved_usd']==r['reserved_usd']


@pytest.mark.parametrize('kwargs',[{'output_limit':0,'retries':0},{'output_limit':2001,'retries':0},{'output_limit':64,'retries':3}])
def test_unapproved_limits_rejected(kwargs):
    with pytest.raises(BudgetError): estimate_reservation([],pricing=PRICING,**kwargs)


def test_byte_bound_includes_escaping_and_framing():
    message=[{'role':'user','content':'\u4e2d\u6587🙂'}]
    assert input_token_bound(message)>len(json.dumps(message,ensure_ascii=False).encode())
    with pytest.raises(BudgetError,match='context'):
        estimate_reservation([{'role':'user','content':'x'*128000}],2000,0,PRICING)


def test_live_sdk_transport_never_called_after_budget_rejection(tmp_path):
    (tmp_path/'prior.json').write_text(json.dumps({'run_id':'prior','mode':'live','estimated_cost_usd':5}))
    calls=[]
    sdk=sdk_for(lambda request:calls.append(request))
    client=APIClient('live',sdk=sdk,log_dir=tmp_path)
    with pytest.raises(ModelError,match='US\\$5'):
        client.complete([{'role':'user','content':'test'}])
    assert calls==[]
    client.close()


def test_live_sdk_usage_and_elapsed_fields_with_mock_transport(tmp_path):
    raw=json.dumps(portfolio())
    sdk=sdk_for(lambda request:completion(raw))
    client=APIClient('live',sdk=sdk,log_dir=tmp_path,max_retries=0)
    record=client.complete([{'role':'user','content':'test'}])
    assert record['response_id']=='test' and record['elapsed_seconds']>=0
    assert record['budget_reservation']['max_retries']==0
    assert record['pricing']['checked_on']=='2026-11-15'
    assert client.budget.status()['known_guarded_cost_usd']==record['estimated_cost_usd']
    client.close()


def test_failed_sdk_outcome_keeps_budget(tmp_path):
    def fail(request): raise httpx.ReadTimeout('do not log key',request=request)
    client=APIClient('live',sdk=sdk_for(fail),log_dir=tmp_path)
    with pytest.raises(ModelError):client.complete([{'role':'user','content':'test'}])
    assert client.budget.status()['charged_or_reserved_usd']>0
    assert client.budget.status()['known_guarded_cost_usd']==0
    client.close()


def test_unwritable_audit_cancels_unsent_reservation(tmp_path):
    client=APIClient('live',sdk=sdk_for(lambda _:completion('{}')),log_dir=tmp_path)
    with patch('backend.api_client.write_record',side_effect=OSError('disk full')),pytest.raises(OSError):
        client.complete([{'role':'user','content':'test'}])
    assert client.budget.status()['charged_or_reserved_usd']==0
    client.close()


def test_immutable_files_and_one_shot_intent(tmp_path):
    file=tmp_path/'original.json'
    save_once(file,{'raw':'unaltered'})
    with pytest.raises(FileExistsError):save_once(file,{'raw':'replacement'})
    assert json.loads(file.read_text())['raw']=='unaltered'
    calls=[]
    assert attempt_once(tmp_path,'P1',[],1000,lambda:calls.append('one')) is None
    with pytest.raises(FileExistsError):attempt_once(tmp_path,'P1',[],1000,lambda:calls.append('two'))
    assert calls==['one']


def test_intent_failure_saved_without_retry(tmp_path):
    calls=[]
    def fail():
        calls.append(1)
        raise ModelError('Sanitized connection failure',502)
    with pytest.raises(ModelError):attempt_once(tmp_path,'connection',[],1000,fail)
    saved=json.loads((tmp_path/'acceptance/failures/connection.json').read_text())
    assert saved['error_type']=='ModelError' and len(calls)==1
    with pytest.raises(FileExistsError):attempt_once(tmp_path,'connection',[],1000,fail)
    assert len(calls)==1


def test_prepare_has_no_network_or_real_result_files(tmp_path):
    with patch('backend.final_acceptance.APIClient',side_effect=AssertionError('No client during prepare')):
        freeze=prepare(tmp_path)
    assert freeze['prompt_sha256']==PROMPT_SHA256
    assert (tmp_path/'baseline/baseline_prompt.txt').read_bytes()==PROMPT.encode()
    assert not list((tmp_path/'baseline').glob('P*_raw.json'))
    assert freeze['generation_settings']['sdk_max_retries']==0
    assert freeze['generation_settings']['temperature']==0
    assert verify_freeze(tmp_path)==freeze
    assert prepare(tmp_path)==freeze
    (tmp_path/'baseline/baseline_prompt.txt').write_text('changed')
    with pytest.raises(RuntimeError,match='Prompt changed'):verify_freeze(tmp_path)


def test_no_explicit_approval_means_no_live_client(monkeypatch):
    monkeypatch.setenv('LLM_MODE','live');monkeypatch.setenv('ALLOW_PAID_API_CALLS','true')
    with patch('backend.final_acceptance.APIClient',side_effect=AssertionError('must not construct')):
        with pytest.raises(RuntimeError,match='approval'):live_client(False)


@pytest.mark.parametrize('mode,paid',[('mock','false'),('live','false'),('mock','true')])
def test_runner_never_enables_paid_flags(monkeypatch,mode,paid):
    monkeypatch.setenv('LLM_MODE',mode);monkeypatch.setenv('ALLOW_PAID_API_CALLS',paid)
    with patch('backend.final_acceptance.load_dotenv'),pytest.raises(RuntimeError,match='never enables'):
        live_client(True)
    import os
    assert os.getenv('ALLOW_PAID_API_CALLS')==paid and os.getenv('LLM_MODE')==mode


def test_runner_missing_key_never_constructs_sdk(monkeypatch):
    monkeypatch.setenv('LLM_MODE','live');monkeypatch.setenv('ALLOW_PAID_API_CALLS','true');monkeypatch.delenv('OPENAI_API_KEY',raising=False)
    with patch('backend.final_acceptance.load_dotenv'),patch('backend.final_acceptance.APIClient',side_effect=AssertionError('no SDK')):
        with pytest.raises(RuntimeError,match='missing'):live_client(True)


def test_later_stages_require_successful_connection(tmp_path):
    prepare(tmp_path)
    with pytest.raises(RuntimeError,match='connection'):run_chat(tmp_path,False)
    with pytest.raises(RuntimeError,match='connection'):run_baseline(tmp_path,False)
    with patch('backend.final_acceptance.APIClient',side_effect=AssertionError('No SDK')):
        with pytest.raises(RuntimeError,match='approval'):run_connection(tmp_path,False)
    assert not list((tmp_path/'baseline').glob('P*_raw.json'))


def test_mock_rehearsal_captures_actual_bounded_inputs_without_official_outputs(tmp_path):
    client=APIClient(log_dir=tmp_path/'mock_audits')
    store=ConversationStore(tmp_path/'mock_sessions')
    session=store.create('P1')
    for message in MESSAGES:
        result=ChatService(client,store).send(ChatRequest(session_id=session['session_id'],request_id=str(uuid4()),message=message))
        assert result['mode']=='mock' and result['usage']['total_tokens']==0
        record=json.loads((client.log_dir/f'{result["run_id"]}.json').read_text())
        assert input_token_bound(record['messages'])<=24000
    for profile in ('P1','P2','P3'):
        result=Baseline(client).recommend(RecommendRequest(profile_id=profile))
        record=json.loads((client.log_dir/f'{result.run_id}.json').read_text())
        assert len(record['messages'])==2 and record['messages'][0]['content']==PROMPT
        assert input_token_bound(record['messages'])<=2048
    client.close()


def test_current_project_freeze_and_no_fake_official_results():
    freeze=verify_freeze(ROOT/'experiments')
    assert freeze['tickers']==['MSFT','AMZN','JPM','TSLA','AAPL']
    assert freeze['history']['cutoff_date']=='2024-12-31'
    assert freeze['holdout']=={'start_date':'2025-01-01','end_date':'2025-03-31'}
    # This test belongs to the preparation gate; actual results must be produced only after owner approval.
    for path in (ROOT/'experiments/baseline').glob('P*_raw.json'):
        assert json.loads(path.read_text())['source']=='real_api'


def test_entire_archive_pipeline_with_injected_fixture_only_in_temp(tmp_path):
    # Synthetic provider responses stay exclusively in pytest temporary storage.
    # This test must never populate the real project's P1/P2/P3 result files.
    from backend.api_client import mock_completion
    base=tmp_path/'fixture_experiments'
    prepare(base)
    calls=[]
    def handler(request):
        payload=json.loads(request.content)
        calls.append(payload)
        response=completion('{"status":"ok"}') if len(payload['messages'])==1 else mock_completion(request)
        data=response.json()
        data['model']='gpt-4o-2024-08-06'
        data['id']='synthetic-test-only-response'
        if len(payload['messages'])==2 and payload['messages'][0]['content']==PROMPT:
            conditions=json.loads(payload['messages'][1]['content'])
            if conditions['budget_usd']==25000:
                raw=json.loads(data['choices'][0]['message']['content'])
                raw['recommended_stocks'][0]['amount_usd']=50000.0
                data['choices'][0]['message']['content']=json.dumps(raw)
        return httpx.Response(200,json=data)
    def factory(approved,output_limit=2000):
        assert approved
        return APIClient('live',sdk=sdk_for(handler),log_dir=tmp_path/'fixture_audits',output_limit=output_limit,max_retries=0)
    store=ConversationStore(tmp_path/'fixture_sessions')
    with patch('backend.final_acceptance.live_client',side_effect=factory),patch('backend.final_acceptance.ConversationStore',return_value=store):
        assert run_connection(base,True)['accepted']
        summary=run_chat(base,True)
        assert summary['automated_checks_passed'] and summary['frontend_live_rendering'].startswith('pending')
        results=run_baseline(base,True)
        assert len(results)==3 and len(calls)==8
        assert results[1]['assessment']['issues']
        assert results[1]['assessment']['recommendation']['recommended_stocks'][0]['amount_usd']==50000
        assert results[1]['record']['raw_response']==results[1]['assessment']['raw_response']
        assert (base/'baseline/baseline_summary.csv').is_file()
        assert (base/'baseline/baseline_metadata.json').is_file()
        before=(base/'baseline/P1_raw.json').read_bytes()
        with pytest.raises(FileExistsError):run_baseline(base,True)
        assert (base/'baseline/P1_raw.json').read_bytes()==before and len(calls)==8
    assert not list((ROOT/'experiments/baseline').glob('P*_raw.json'))


def test_actual_live_constructor_rejects_stale_pricing(monkeypatch):
    monkeypatch.setenv('ALLOW_PAID_API_CALLS','true')
    monkeypatch.setenv('OPENAI_API_KEY','unit-test-placeholder-never-sent')
    with patch.dict('backend.api_client.PRICING',{'checked_on':'2000-01-01'}),patch('backend.api_client.OpenAI',side_effect=AssertionError('no SDK')):
        with pytest.raises(ModelError,match='reverified'):APIClient('live')
