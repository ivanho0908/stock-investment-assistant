"""OpenRouter integration: all SDK/account/inference responses are MockTransport.

No real environment Key or credential file is loaded by this test suite.
"""
from datetime import datetime,timezone,timedelta
import hashlib
import json
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import httpx
import pytest
from openai import OpenAI
from fastapi.testclient import TestClient

from backend.api_client import APIClient,ModelError
from backend.baseline import Baseline,PROMPT,PROMPT_SHA256
from backend.budget import BudgetGuard
from backend.chat import ChatService
from backend.chat_routes import get_chat_client,get_store
from backend.chat_schemas import ChatRequest
from backend.conversations import ConversationStore,SessionError
from backend.main import app,get_baseline
from backend.openrouter_client import OpenRouterClient,mock_openrouter
from backend.provider_client import from_environment
from backend.provider_credits import confirm_dashboard_credits,confirmation_path
from backend.provider_costs import breakdown
from backend.provider_sessions import ProviderScopedStore
from backend.providers import OPENROUTER_MODEL,OPENROUTER_URL,ROUTING
from backend.schemas import RecommendRequest
from backend.settings import ROOT


def fixture_sdk(handler):
    return OpenAI(api_key='unit-fixture-not-a-real-key',base_url=OPENROUTER_URL,max_retries=0,
                  http_client=httpx.Client(transport=httpx.MockTransport(handler)),
                  timeout=httpx.Timeout(20,connect=5))


def provider_response(request,**updates):
    data=mock_openrouter(request).json()
    data.update(model=OPENROUTER_MODEL,provider='OpenAI',id='fixture-response-only')
    data.update(updates)
    return httpx.Response(200,json=data)


def live_fixture(tmp_path,handler):
    confirm_dashboard_credits(1.0,tmp_path)
    return OpenRouterClient('live',sdk=fixture_sdk(handler),log_dir=tmp_path)


def test_mock_initialization_does_not_read_keys_or_make_network(monkeypatch,tmp_path):
    monkeypatch.delenv('OPENROUTER_API_KEY',raising=False)
    monkeypatch.delenv('OPENAI_API_KEY',raising=False)
    client=OpenRouterClient('mock',log_dir=tmp_path)
    assert client.model==OPENROUTER_MODEL and client.sdk.max_retries==0
    assert str(client.sdk.base_url).rstrip('/')==OPENROUTER_URL
    assert client.sdk.timeout.connect==5 and client.sdk.timeout.read==20
    assert not list(tmp_path.glob('*.json'))
    client.close()


@pytest.mark.parametrize('provider',['openai','openrouter'])
def test_environment_factory_provider_selection_is_explicit(monkeypatch,provider):
    monkeypatch.setenv('LLM_PROVIDER',provider);monkeypatch.setenv('LLM_MODE','mock')
    monkeypatch.setenv('PYTHON_DOTENV_DISABLED','1')
    client=from_environment()
    assert (isinstance(client,OpenRouterClient))==(provider=='openrouter')
    assert client.sdk.max_retries==0
    client.close()


def test_unknown_provider_never_falls_back(monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER','other');monkeypatch.setenv('PYTHON_DOTENV_DISABLED','1')
    with pytest.raises(ModelError,match='fallback'):from_environment()


def test_paid_gate_is_checked_before_reading_credential(monkeypatch):
    monkeypatch.setenv('ALLOW_PAID_API_CALLS','false')
    monkeypatch.delenv('OPENROUTER_API_KEY',raising=False)
    with patch('backend.openrouter_client.OpenAI',side_effect=AssertionError('no SDK')):
        with pytest.raises(ModelError,match='disabled'):OpenRouterClient('live')


def test_wrong_key_is_not_used_for_openrouter(monkeypatch):
    monkeypatch.setenv('ALLOW_PAID_API_CALLS','true')
    monkeypatch.setenv('OPENAI_API_KEY','unit-openai-key-must-not-be-used')
    monkeypatch.delenv('OPENROUTER_API_KEY',raising=False)
    with patch('backend.openrouter_client.OpenAI',side_effect=AssertionError('no SDK')):
        with pytest.raises(ModelError,match='OPENROUTER_API_KEY'):OpenRouterClient('live')


def test_stale_price_stops_real_initialization_before_key(monkeypatch):
    monkeypatch.setenv('ALLOW_PAID_API_CALLS','true')
    with patch.dict('backend.openrouter_client.OPENROUTER_PRICING',{'checked_on':'2000-01-01'}):
        with pytest.raises(ModelError,match='pricing'):OpenRouterClient('live')


@pytest.mark.parametrize('profile',['P1','P2','P3'])
def test_baseline_payload_snapshot_and_logs(profile,tmp_path):
    captured=[]
    def handler(request):
        captured.append(json.loads(request.content))
        return mock_openrouter(request)
    client=OpenRouterClient('mock',sdk=fixture_sdk(handler),log_dir=tmp_path)
    result=Baseline(client).recommend(RecommendRequest(profile_id=profile))
    assert not result.issues and result.mode=='mock' and result.model_requested==OPENROUTER_MODEL
    body=captured[0]
    assert len(body['messages'])==2 and body['messages'][0]['content']==PROMPT
    assert body['model']==OPENROUTER_MODEL and body['temperature']==0
    assert body['max_tokens']==2000 and 'max_completion_tokens' not in body
    assert body['response_format']=={'type':'json_object'} and body['store'] is False
    assert body['provider']['only']==['openai'] and body['provider']['allow_fallbacks'] is False
    assert body['provider']['require_parameters'] is True
    assert 'tools' not in body and 'models' not in body
    record=json.loads((tmp_path/f'{result.run_id}.json').read_text())
    assert record['provider']=='openrouter' and record['experiment_track']=='openrouter-candidate-v1'
    assert record['upstream_provider']=='OpenAI' and record['prompt_sha256']==PROMPT_SHA256
    assert record['actual_cost_usd'] is None and record['estimated_cost_usd']==0
    assert 'unit-fixture-not-a-real-key' not in json.dumps(record)
    assert 'Authorization' not in json.dumps(record)
    client.close()


def test_credits_and_key_limits_precede_one_inference_and_cost_is_separate(tmp_path):
    paths=[]
    def handler(request):
        paths.append(request.url.path)
        if request.url.path.endswith('/key'):return httpx.Response(200,json={'data':{'limit_remaining':1,'budgets':[]}})
        response=provider_response(request)
        data=response.json();data['usage'].update(prompt_tokens=100,completion_tokens=50,total_tokens=150,cost=.0009)
        return httpx.Response(200,json=data)
    client=live_fixture(tmp_path,handler)
    result=Baseline(client).recommend(RecommendRequest(profile_id='P1'))
    record=json.loads((tmp_path/f'{result.run_id}.json').read_text())
    assert paths==['/api/v1/key','/api/v1/chat/completions']
    assert record['actual_cost_usd']==.0009
    assert record['estimated_cost_usd']==pytest.approx(.00075)
    assert record['credit_preflight']['account_balance_api_verified'] is False
    assert record['cost_source']=='provider_reported_usage.cost'
    assert client.budget.status()['charged_or_reserved_usd']==.0009
    stats=breakdown(tmp_path)['providers']['openrouter']
    assert stats['provider_reported_cost_usd']==.0009 and stats['known_token_estimates_usd']==.00075
    client.close()


@pytest.mark.parametrize('scenario',['missing','expired','insufficient','key_limit','account_error'])
def test_credit_failures_do_not_send_model_or_use_management_key(tmp_path,scenario):
    paths=[]
    def handler(request):
        paths.append(request.url.path)
        assert request.url.path.endswith('/key')
        if scenario=='account_error':return httpx.Response(403,json={'error':{'message':'secret must not be logged'}})
        return httpx.Response(200,json={'data':{'limit_remaining':0 if scenario=='key_limit' else 1}})
    client=live_fixture(tmp_path,handler)
    if scenario=='missing':confirmation_path(tmp_path).unlink()
    if scenario=='expired':
        data=json.loads(confirmation_path(tmp_path).read_text());data['confirmed_at_utc']=(datetime.now(timezone.utc)-timedelta(hours=2)).isoformat();confirmation_path(tmp_path).write_text(json.dumps(data))
    if scenario=='insufficient':confirm_dashboard_credits(.000001,tmp_path)
    with pytest.raises(ModelError):client.complete([{'role':'user','content':'test'}])
    assert '/api/v1/chat/completions' not in paths and '/api/v1/credits' not in paths
    record=json.loads(next(tmp_path.glob('*.json')).read_text())
    assert record['error_phase']=='credit_preflight'
    assert client.budget.status()['charged_or_reserved_usd']==0
    assert 'secret must not be logged' not in json.dumps(record)
    client.close()


def test_global_budget_includes_old_openai_reserve_before_account_or_model_calls(tmp_path):
    guard=BudgetGuard(tmp_path)
    guard.reserve('old-openai',[],64,0,{'input_per_million':2.5,'output_per_million':10,'provider':'openai'})
    guard.finish('old-openai',None)
    old=json.loads(guard.path.read_text())
    (tmp_path/'legacy.json').write_text(json.dumps({'run_id':'old-legacy','mode':'live','estimated_cost_usd':4.999}))
    client=live_fixture(tmp_path,lambda request:pytest.fail('No account or model request permitted'))
    with pytest.raises(ModelError,match='US\\$5'):client.complete([{'role':'user','content':'x'}])
    assert json.loads(guard.path.read_text())==old
    client.close()


@pytest.mark.parametrize('failure',['timeout','connection','rate','server'])
def test_zero_retry_and_no_provider_fallback(tmp_path,failure):
    model_calls=[]
    def handler(request):
        if request.url.path.endswith('/key'):return httpx.Response(200,json={'data':{'limit_remaining':1}})
        model_calls.append(request)
        if failure=='timeout':raise httpx.ReadTimeout('sensitive message',request=request)
        if failure=='connection':raise httpx.ConnectError('sensitive message',request=request)
        return httpx.Response(429 if failure=='rate' else 500,json={'error':{'message':'sensitive message'}})
    client=live_fixture(tmp_path,handler)
    with pytest.raises(ModelError):client.complete([{'role':'user','content':'test'}])
    assert len(model_calls)==1
    record=json.loads(next(tmp_path.glob('*.json')).read_text())
    assert 'sensitive message' not in json.dumps(record)
    assert client.budget.status()['charged_or_reserved_usd']>0
    client.close()


@pytest.mark.parametrize('change',[{'provider':'Azure'},{'model':'openai/gpt-4o'},{'usage':None}])
def test_anomaly_is_preserved_and_halts_next_call(tmp_path,change):
    count=[]
    def handler(request):
        if request.url.path.endswith('/key'):return httpx.Response(200,json={'data':{'limit_remaining':1}})
        count.append(request)
        return provider_response(request,**change)
    client=live_fixture(tmp_path,handler)
    with pytest.raises(ModelError,match='anomaly'):
        Baseline(client).recommend(RecommendRequest(profile_id='P1'))
    assert (tmp_path/'provider_halts/openrouter.json').exists()
    with pytest.raises(ModelError,match='previously'):client.complete([])
    assert len(count)==1
    record=json.loads(next(tmp_path.glob('*.json')).read_text())
    assert record['response'] and record['transport_anomalies']
    client.close()


def test_multi_turn_and_provider_mode_isolation(tmp_path):
    store=ConversationStore(tmp_path/'sessions');session=store.create('P1')
    router=OpenRouterClient(log_dir=tmp_path/'usage')
    service=ChatService(router,ProviderScopedStore(store,router))
    def send(message):return service.send(ChatRequest(session_id=session['session_id'],request_id=str(uuid4()),message=message))
    first=send('Recommend a hypothetical portfolio.')
    why=send('Why Microsoft instead of Tesla?')
    assert why['portfolio'] is None and why['current_portfolio']==first['portfolio']
    cash=send('Keep 40% in cash.')
    assert cash['portfolio']['remaining_cash']==4000
    risk=send('Explain the risks.')
    assert risk['portfolio'] is None and risk['current_portfolio']==cash['portfolio']
    assert store.get(session['session_id'])['provider_context']['provider']=='openrouter'
    original=APIClient(log_dir=tmp_path/'original')
    with pytest.raises(SessionError,match='Provider'):
        ChatService(original,ProviderScopedStore(store,original)).send(ChatRequest(session_id=session['session_id'],request_id=str(uuid4()),message='Why?'))
    original.close();router.close()


def test_legacy_conversation_does_not_leak_to_openrouter(tmp_path):
    store=ConversationStore(tmp_path/'sessions');session=store.create('P1')
    original=APIClient(log_dir=tmp_path/'original')
    ChatService(original,store).send(ChatRequest(session_id=session['session_id'],request_id=str(uuid4()),message='Recommend a portfolio. Legacy marker.'))
    router=OpenRouterClient(log_dir=tmp_path/'router')
    with patch.object(router,'complete',side_effect=AssertionError('No provider call')),pytest.raises(SessionError,match='Provider'):
        ChatService(router,ProviderScopedStore(store,router)).send(ChatRequest(session_id=session['session_id'],request_id=str(uuid4()),message='Why?'))
    original.close();router.close()


def test_baseline_and_api_frontend_contracts_unchanged_with_openrouter(tmp_path,monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER','openrouter');monkeypatch.setenv('LLM_MODE','mock');monkeypatch.setenv('PYTHON_DOTENV_DISABLED','1')
    client=OpenRouterClient(log_dir=tmp_path/'usage');store=ConversationStore(tmp_path/'sessions')
    app.dependency_overrides[get_baseline]=lambda:Baseline(client)
    app.dependency_overrides[get_chat_client]=lambda:client
    app.dependency_overrides[get_store]=lambda:store
    try:
        with TestClient(app) as web:
            info=web.get('/model-info').json()
            assert info['provider']=='openrouter' and info['model']==OPENROUTER_MODEL
            assert info['credits_verified'] is False
            assert web.get('/baseline.html').status_code==200
            session=web.post('/api/sessions',json={'profile_id':'P1'}).json()
            result=web.post('/api/chat',json={'session_id':session['session_id'],'request_id':str(uuid4()),'profile_id':'P1','message':'Recommend a portfolio.'})
            assert result.status_code==200
            baseline=web.post('/recommend',json={'profile_id':'P2'})
            assert baseline.status_code==200 and baseline.json()['model_requested']==OPENROUTER_MODEL
            record=json.loads((tmp_path/'usage'/f'{baseline.json()["run_id"]}.json').read_text())
            assert len(record['messages'])==2 and 'current_portfolio' not in record['messages'][1]['content']
    finally:app.dependency_overrides.clear();client.close()


def test_preserved_originals_and_unknown_reservation():
    before=json.loads((ROOT/'reports/openrouter_integration_20261118/before_hashes.json').read_text())
    for name in ('backend/api_client.py','backend/budget.py','backend/baseline.py','backend/chat.py','backend/schemas.py','logs/budget/ledger.json'):
        from tests.budget_integrity import original_ledger_bytes
        data=original_ledger_bytes(ROOT/name) if name=='logs/budget/ledger.json' else (ROOT/name).read_bytes()
        assert hashlib.sha256(data).hexdigest()==before[name],name
    entry=json.loads((ROOT/'logs/budget/ledger.json').read_text())['entries']['50cf7134-2f67-4f3c-baae-3dc3c5efb2d5']
    assert entry['status']=='unknown_outcome_reserved' and entry['budget_charge_usd']==.00156
    assert entry['estimated_cost_usd'] is None
    assert hashlib.sha256((ROOT/'experiments/baseline/baseline_prompt.txt').read_bytes()).hexdigest()==PROMPT_SHA256


def test_minimal_probe_mock_does_not_access_account_or_send_network(tmp_path):
    client=OpenRouterClient('mock',log_dir=tmp_path,output_limit=64)
    result=client.complete([{'role':'user','content':'Return only this JSON object: {"status":"ok"}.'}],workflow='connection_mock')
    assert json.loads(result['raw_response'])=={'status':'ok'}
    assert result['mode']=='mock' and result['generation_settings']['max_tokens']==64
    assert result['credit_preflight']['status']=='simulated_not_real_account_verification'
    client.close()


def test_invalid_model_json_is_preserved_without_another_generation(tmp_path):
    calls=[]
    def handler(request):
        calls.append(request)
        data=provider_response(request).json()
        data['choices'][0]['message']['content']='original invalid JSON, never repair'
        return httpx.Response(200,json=data)
    client=OpenRouterClient('mock',sdk=fixture_sdk(handler),log_dir=tmp_path)
    result=Baseline(client).recommend(RecommendRequest(profile_id='P1'))
    assert result.raw_response=='original invalid JSON, never repair'
    assert result.recommendation is None and result.issues and len(calls)==1
    client.close()


def test_mode_switch_does_not_reuse_mock_history(tmp_path):
    store=ConversationStore(tmp_path/'sessions');session=store.create('P1')
    client=OpenRouterClient(log_dir=tmp_path/'mock_usage')
    ChatService(client,ProviderScopedStore(store,client)).send(ChatRequest(session_id=session['session_id'],request_id=str(uuid4()),message='Recommend a portfolio.'))
    live=live_fixture(tmp_path/'live_usage',lambda request:pytest.fail('No account or inference call'))
    with pytest.raises(SessionError,match='mode changed'):
        ChatService(live,ProviderScopedStore(store,live)).send(ChatRequest(session_id=session['session_id'],request_id=str(uuid4()),message='Why?'))
    client.close();live.close()
