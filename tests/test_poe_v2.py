"""Only synthetic fixtures: JSON packaging, balance attribution and continuation."""
from datetime import datetime,timezone
from pathlib import Path
import json,time
from uuid import uuid4
import httpx,pytest
from openai import OpenAI
from backend.poe_parsing import prepare_json
from backend.poe_accounting import reconcile
from backend.poe_client_v2 import PoeClientV2
from backend.poe_services import PoeBaseline,PoeChatService
from backend.chat_schemas import ChatModelReply,ChatRequest
from backend.schemas import RecommendRequest
from backend.baseline import PROMPT
from backend.conversations import ConversationStore
from backend.provider_sessions import ProviderScopedStore
from backend.budget import BudgetGuard
from backend.api_client import ModelError,mock_completion
from tests.test_poe import limits,fixture_sdk,PROBE


@pytest.mark.parametrize('raw,compliant,unwrap,valid',[
 ('{"assistant_message":"ok","portfolio":null}',True,False,True),
 ('```json\n{"assistant_message":"ok","portfolio":null}\n```',False,True,True),
 ('  ```JSON\r\n{"assistant_message":"ok","portfolio":null}\r\n```  ',False,True,True),
 ('prefix\n```json\n{}\n```',False,False,False),
 ('```json\n{}\n```\n```json\n{}\n```',False,False,False),
 ('```json\n{"a":1,"a":2}\n```',False,False,False),
 ('```json\n{"assistant_message":1,"portfolio":null}\n```',False,True,False),
 ('{"assistant_message":"ok","portfolio":NaN}',False,False,False)])
def test_unwrap_exactly_one_block_then_schema(raw,compliant,unwrap,valid):
    _,state=prepare_json(raw,ChatModelReply)
    assert state['raw_format_compliant']==compliant and state['parsed_after_unwrap']==unwrap
    assert state['schema_valid']==valid


def test_connection_reassessment_does_not_require_portfolio():
    _,status=prepare_json('```json\n{"status":"ok"}\n```')
    assert status['parsed_after_unwrap'] and status['schema_valid'] is None


def v2_fixture(monkeypatch,tmp_path,*,fenced=False,fail=None,reconciled=False):
    monkeypatch.setenv('ALLOW_PAID_API_CALLS','true');monkeypatch.setenv('ALLOW_POE_USAGE_API_CALLS','true')
    limits(tmp_path);calls=[];model_count=0;history_count=0;balance_count=0;last_usage={};event_time=time.time()
    base_row={'query_id':'old-query','bot_name':'gpt-4o','usage_type':'API','api_key_name':'fixture-key-label',
              'creation_time':event_time-100,'cost_points':1,'cost_usd':'0.0001'}
    def handler(request):
        nonlocal model_count,history_count,balance_count,last_usage,event_time
        calls.append(request.url.path)
        if request.url.path=='/usage/current_balance':
            balance_count+=1
            if fail=='balance' and balance_count==2:return httpx.Response(500,json={'error':{'message':'SECRET'}})
            return httpx.Response(200,json={'current_point_balance':960969-model_count*5})
        if request.url.path=='/usage/points_history':
            history_count+=1;data=[base_row]
            if reconciled and model_count:
                data=[{**base_row,'query_id':f'usage-different-{model_count}','creation_time':event_time*1e6,
                       'cost_points':5,'cost_usd':'0.0004',
                       'cost_breakdown_in_points':{'Input':f"1 points ({last_usage['prompt_tokens']} tokens)",'Output':f"4 points ({last_usage['completion_tokens']} tokens)"}},base_row]
            return httpx.Response(200,json={'data':data})
        assert request.url.path=='/v1/chat/completions'
        model_count+=1;event_time=time.time()
        if fail=='model':return httpx.Response(429,json={'error':{'message':'SECRET'}})
        data=mock_completion(request).json() if len(json.loads(request.content)['messages'])>1 else {'choices':[{'index':0,'message':{'role':'assistant','content':'{"status":"ok"}'},'finish_reason':'stop'}]}
        if fenced:data['choices'][0]['message']['content']='```json\n'+data['choices'][0]['message']['content']+'\n```'
        last_usage={'prompt_tokens':128,'completion_tokens':16,'total_tokens':144}
        data.update(id=f'chatcmpl-distinct-{model_count}',model='gpt-4o',object='chat.completion',created=0,usage=last_usage)
        return httpx.Response(200,json=data)
    sdk=fixture_sdk(handler)
    return PoeClientV2('live',sdk=sdk,log_dir=tmp_path),calls


def test_unreconciled_cost_keeps_reserve_and_allows_next_request(monkeypatch,tmp_path):
    client,calls=v2_fixture(monkeypatch,tmp_path)
    one=client.complete(PROBE);two=client.complete(PROBE);client.close()
    assert one['status']==two['status']=='completed_unreconciled'
    assert one['actual_points'] is None and one['estimated_points']==14.4
    assert calls.count('/v1/chat/completions')==2
    assert calls.count('/usage/current_balance')==4 and calls.count('/usage/points_history')==4
    assert BudgetGuard(tmp_path).status()['charged_or_reserved_usd']==.02
    assert not (tmp_path/'provider_halts/poe-v2.json').exists()


def test_different_query_id_can_be_reliably_reconciled(monkeypatch,tmp_path):
    client,calls=v2_fixture(monkeypatch,tmp_path,reconciled=True)
    row=client.complete(PROBE);client.close()
    assert row['status']=='completed' and row['actual_points']==5 and row['actual_cost_usd']==.0004
    assert row['usage_charge']['query_id']!=row['response_id']
    assert row['usage_charge']['key_name_evidence']=='single_api_key_name_in_before_history'
    assert 'fixture-key-label' not in json.dumps(row)


@pytest.mark.parametrize('failure',['model','balance'])
def test_true_api_error_stops_no_retry_and_preserves_model_response(monkeypatch,tmp_path,failure):
    client,calls=v2_fixture(monkeypatch,tmp_path,fail=failure)
    with pytest.raises(ModelError):client.complete(PROBE)
    with pytest.raises(ModelError):client.complete(PROBE)
    client.close();assert calls.count('/v1/chat/completions')==1
    row=json.loads(next(tmp_path.glob('*.json')).read_text())
    assert row['status']=='error' and 'SECRET' not in json.dumps(row)
    if failure=='balance':assert row['raw_response']


def test_fenced_baseline_retains_raw_numbers_and_schema_validation(monkeypatch,tmp_path):
    client,_=v2_fixture(monkeypatch,tmp_path,fenced=True)
    result=PoeBaseline(client).recommend(RecommendRequest(profile_id='P1'));client.close()
    row=json.loads((tmp_path/f'{result.run_id}.json').read_text())
    assert result.raw_response.startswith('```json') and result.recommendation
    assert row['parsing']['schema_valid'] and row['parsing']['parsed_after_unwrap']
    assert row['constraints_valid'] and result.issues==['Raw Format Violation']
    assert row['messages'][0]['content']==PROMPT and len(row['messages'])==2
    assert result.recommendation.remaining_cash_usd==5000


def test_fenced_four_turn_chat_updates_cash_and_preserves_context(monkeypatch,tmp_path):
    client,_=v2_fixture(monkeypatch,tmp_path/'usage',fenced=True)
    store=ConversationStore(tmp_path/'sessions');session=store.create('P1')
    service=PoeChatService(client,ProviderScopedStore(store,client));turns=[]
    for message in ['Recommend a hypothetical portfolio.','Why Microsoft instead of Tesla?','Keep 40% in cash.','Explain the main risks.']:
        turns.append(service.send(ChatRequest(session_id=session['session_id'],request_id=str(uuid4()),message=message)))
    client.close()
    assert all(t['parsing']['parsed_after_unwrap'] and t['parsing']['schema_valid'] and not t['issues'] for t in turns)
    assert turns[1]['current_portfolio']==turns[0]['portfolio']
    assert turns[2]['portfolio']['remaining_cash']==4000
    assert turns[3]['current_portfolio']==turns[2]['portfolio']
    assert all(t['raw_response'].startswith('```json') for t in turns)


def test_ambiguous_account_activity_not_confirmed():
    start=time.time();r={'query_id':'new','usage_type':'API','bot_name':'gpt-4o','api_key_name':'name',
     'creation_time':start,'cost_points':5,'cost_usd':'0.0004','cost_breakdown_in_points':{'Input':'1 points (128 tokens)','Output':'4 points (16 tokens)'}}
    before={'data':[dict(r,query_id='old')]}
    after={'data':[r,dict(r,query_id='unrelated')]}
    value=reconcile(1000,995,before,after,start,start+1,{'prompt_tokens':128,'completion_tokens':16})
    assert value['status']=='unreconciled' and value['actual_points'] is None


def test_seven_call_continuation_keeps_old_reserve_and_does_not_stop_for_fences(monkeypatch,tmp_path):
    import backend.poe_continue as continuation
    logdir=tmp_path/'logs'
    fixture,calls=v2_fixture(monkeypatch,logdir,fenced=True)
    monkeypatch.setattr(continuation,'ROOT',tmp_path)
    monkeypatch.setattr(continuation,'key_state',lambda:{'configured':True,'env_file_private':True})
    monkeypatch.setattr(continuation,'load_dotenv',lambda *a,**k:None)
    (tmp_path/'.env').write_text('POE_API_KEY=fixture-only\n')
    points=logdir/'poe_points';points.mkdir()
    old={'status':'unknown_outcome_reserved','reserved_points':4800,'charged_or_reserved_points':4800,'actual_points':None}
    (points/'ledger.json').write_text(json.dumps({'schema_version':1,'limit_points':96096,'entries':{'old':old}}))
    path=tmp_path/'run'
    result=continuation.ContinuationRound(path).execute(client_factory=lambda c:continuation.ContinuationClient(c,sdk=fixture.sdk,log_dir=logdir))
    assert result['status']=='completed' and result['main_call_attempts']==7 and result['chat_passed']
    assert calls.count('/v1/chat/completions')==7 and calls.count('/usage/current_balance')==14
    assert calls.count('/usage/points_history')==14
    assert len(list((path/'raw').glob('*.json')))==7 and len(list((path/'baselines').glob('*.json')))==3
    ledger=json.loads((points/'ledger.json').read_text())
    assert ledger['entries']['old']==old
    assert sum(r['charged_or_reserved_points'] for r in ledger['entries'].values())==38400
    assert all(b['audit']['parsing']['schema_valid'] and b['audit']['constraints_valid'] for b in result['baselines'].values())
    assert result['safe_defaults_restored']
    before=len(calls)
    with pytest.raises(FileExistsError):continuation.ContinuationRound(path).execute()
    assert len(calls)==before
