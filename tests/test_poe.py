"""Poe fixtures only. No real credentials or authenticated network requests."""
from datetime import datetime
import hashlib
import json
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo
from unittest.mock import patch

import httpx
from openai import OpenAI
import pytest
from fastapi.testclient import TestClient

from backend.api_client import APIClient,ModelError
from backend.baseline import Baseline,PROMPT,PROMPT_SHA256
from backend.budget import BudgetGuard
from backend.chat import ChatService
from backend.chat_routes import get_chat_client,get_store
from backend.chat_schemas import ChatRequest
from backend.conversations import ConversationStore,SessionError
from backend.main import app,get_baseline
from backend.openrouter_client import OpenRouterClient
from backend.poe_budget import PoeBudget,reviewed_limits
from backend.poe_client import PoeClient,mock_poe,matched_charge
from backend.provider_client import from_environment
from backend.provider_costs import breakdown
from backend.provider_sessions import ProviderScopedStore
from backend.providers import POE_MODEL,POE_URL,POE_TRACK,POE_ACTIVE_TRACK,public_provider_info
from backend.schemas import RecommendRequest
from backend.settings import ROOT

PROBE=[{'role':'user','content':'Return only this JSON object: {"status":"ok"}.'}]


def fixture_sdk(handler):
    return OpenAI(api_key='fixture-poe-not-a-real-key',base_url=POE_URL,max_retries=0,
                  timeout=httpx.Timeout(20,connect=5),http_client=httpx.Client(transport=httpx.MockTransport(handler)))


def limits(directory):
    data={'model':POE_MODEL,'checked_on':datetime.now(ZoneInfo('Asia/Hong_Kong')).date().isoformat(),
          'api_access_confirmed':True,'source':'https://poe.com/gpt-4o',
          'points_per_request_upper_bound':100,'project_points_limit':500,
          'input_tokens_upper_bound':20000,'max_output_tokens':2000,
          'usd_per_request_upper_bound':0.01}
    path=directory/'poe_account';path.mkdir(parents=True,exist_ok=True)
    (path/'authorization.json').write_text(json.dumps(data))
    return data


def live_fixture(monkeypatch,directory,handler,output_limit=64):
    monkeypatch.setenv('ALLOW_PAID_API_CALLS','true');monkeypatch.setenv('ALLOW_POE_USAGE_API_CALLS','true')
    limits(directory)
    return PoeClient('live',sdk=fixture_sdk(handler),log_dir=directory,output_limit=output_limit)


def complete_response(request,**updates):
    data=mock_poe(request).json();data.update(model=POE_MODEL,id='fixture-query')
    data['usage']={'prompt_tokens':128,'completion_tokens':16,'total_tokens':144}
    data.update(updates)
    return httpx.Response(200,json=data)


def history(points=5,usd='0.0004',query_id='fixture-query'):
    return {'data':[{'query_id':query_id,'bot_name':'GPT-4o','usage_type':'API',
                     'cost_points':points,'cost_usd':usd,'api_key_name':'PRIVATE_ACCOUNT_LABEL',
                     'chat_name':'PRIVATE_CHAT_TITLE'}]}


def handler(request):
    if request.url.path=='/usage/current_balance':return httpx.Response(200,json={'current_point_balance':1000})
    if request.url.path=='/usage/points_history':return httpx.Response(200,json=history())
    return complete_response(request)


def read_record(directory):return json.loads(next(directory.glob('*.json')).read_text())


def test_mock_init_without_any_key(monkeypatch,tmp_path):
    for name in ['POE_API_KEY','OPENAI_API_KEY','OPENROUTER_API_KEY']:monkeypatch.delenv(name,raising=False)
    c=PoeClient(log_dir=tmp_path)
    assert c.model==POE_MODEL and c.sdk.max_retries==0 and c.sdk.timeout.connect==5 and c.sdk.timeout.read==20
    assert str(c.sdk.base_url).rstrip('/')==POE_URL
    r=c.complete(PROBE,workflow='connection_mock');c.close()
    assert r['estimated_cost_usd']==0 and r['estimated_points']==0 and r['actual_points'] is None
    assert json.loads(r['raw_response'])=={'status':'ok'}
    assert not (tmp_path/'budget').exists() and not (tmp_path/'poe_points').exists()


def test_factory_poe_and_public_info(monkeypatch,tmp_path):
    monkeypatch.setenv('LLM_PROVIDER','poe');monkeypatch.setenv('LLM_MODE','mock');monkeypatch.setenv('PYTHON_DOTENV_DISABLED','1')
    c=from_environment();assert isinstance(c,PoeClient);c.close()
    info=public_provider_info()
    assert info['model']==POE_MODEL and info['experiment_track']==POE_ACTIVE_TRACK
    assert info['json_mode_enforced'] is False and info['credits_verified'] is False


@pytest.mark.parametrize('flag',['ALLOW_PAID_API_CALLS','ALLOW_POE_USAGE_API_CALLS'])
def test_gates_before_sdk_or_key(monkeypatch,tmp_path,flag):
    monkeypatch.setenv('ALLOW_PAID_API_CALLS','true');monkeypatch.setenv('ALLOW_POE_USAGE_API_CALLS','true');monkeypatch.setenv(flag,'false')
    with patch('backend.poe_client.OpenAI',side_effect=AssertionError('no construction')):
        with pytest.raises(ModelError,match='authorization'):PoeClient('live',log_dir=tmp_path)


def test_only_poe_key_accepted(monkeypatch,tmp_path):
    monkeypatch.setenv('ALLOW_PAID_API_CALLS','true');monkeypatch.setenv('ALLOW_POE_USAGE_API_CALLS','true')
    monkeypatch.setenv('OPENAI_API_KEY','fixture-other-key');monkeypatch.setenv('OPENROUTER_API_KEY','fixture-other-key')
    monkeypatch.delenv('POE_API_KEY',raising=False);limits(tmp_path)
    with pytest.raises(ModelError,match='POE_API_KEY'):PoeClient('live',log_dir=tmp_path)


@pytest.mark.parametrize('field,value',[('model','other'),('checked_on','2000-01-01'),('api_access_confirmed',False),
    ('points_per_request_upper_bound',0),('points_per_request_upper_bound',True),('project_points_limit',-1),
    ('usd_per_request_upper_bound',None),('usd_per_request_upper_bound',6),('source','https://third-party.example/')])
def test_incomplete_or_stale_limits_block_live(tmp_path,field,value):
    data=limits(tmp_path);data[field]=value
    (tmp_path/'poe_account/authorization.json').write_text(json.dumps(data))
    with pytest.raises(ModelError):reviewed_limits(tmp_path)


def test_missing_limits_block_live(tmp_path):
    with pytest.raises(ModelError):reviewed_limits(tmp_path)


@pytest.mark.parametrize('profile',['P1','P2','P3'])
def test_baseline_fixed_prompt_and_generation_differences(profile,tmp_path):
    captured=[]
    def transport(request):captured.append(json.loads(request.content));return mock_poe(request)
    c=PoeClient(sdk=fixture_sdk(transport),log_dir=tmp_path)
    r=Baseline(c).recommend(RecommendRequest(profile_id=profile));c.close()
    assert not r.issues and r.recommendation and r.model_requested=='gpt-4o'
    body=captured[0]
    assert body['messages'][0]['content']==PROMPT and len(body['messages'])==2
    assert body['temperature']==0 and body['max_completion_tokens']==2000 and body['stream'] is False
    assert 'response_format' not in body and 'store' not in body and 'tools' not in body and 'provider' not in body
    record=read_record(tmp_path)
    assert record['prompt_sha256']==PROMPT_SHA256 and record['experiment_track']==POE_TRACK
    assert record['documented_backing_model']=='gpt-4o-2024-11-20' and record['actual_backing_model'] is None
    assert record['omitted_unsupported_parameters']['response_format']


def test_live_fixture_balance_inference_usage_and_independent_costs(monkeypatch,tmp_path):
    paths=[]
    def transport(request):paths.append(request.url.path);return handler(request)
    c=live_fixture(monkeypatch,tmp_path,transport)
    r=c.complete(PROBE,workflow='connection_acceptance');c.close()
    assert paths==['/usage/current_balance','/v1/chat/completions','/usage/points_history']
    assert r['usage']['prompt_tokens']==128 and r['usage']['completion_tokens']==16
    assert r['actual_points']==5 and r['actual_cost_usd']==.0004 and r['estimated_cost_usd'] is None
    assert r['response_id']=='fixture-query' and r['upstream_provider'] is None
    report=breakdown(tmp_path)
    assert report['providers']['poe']['actual_points']==5 and report['providers']['poe']['charged_or_reserved_points']==5
    assert report['project_charged_or_reserved_usd']==.0004
    assert 'PRIVATE_ACCOUNT_LABEL' not in json.dumps(r) and 'PRIVATE_CHAT_TITLE' not in json.dumps(r)
    assert 'fixture-poe-not-a-real-key' not in json.dumps(r)


@pytest.mark.parametrize('failure',['timeout','connection','auth','points','permission','model','rate','server'])
def test_transport_errors_zero_retry_no_fallback_and_unknown_reserves(monkeypatch,tmp_path,failure):
    calls=[]
    def transport(request):
        calls.append(request.url.path)
        if request.url.path=='/usage/current_balance':return handler(request)
        if failure=='timeout':raise httpx.ReadTimeout('SENSITIVE_DO_NOT_SAVE',request=request)
        if failure=='connection':raise httpx.ConnectError('SENSITIVE_DO_NOT_SAVE',request=request)
        status={'auth':401,'points':402,'permission':403,'model':404,'rate':429,'server':500}[failure]
        return httpx.Response(status,json={'error':{'message':'SENSITIVE_DO_NOT_SAVE'}})
    c=live_fixture(monkeypatch,tmp_path,transport)
    with pytest.raises(ModelError):c.complete(PROBE)
    with pytest.raises(ModelError,match='anomaly'):c.complete(PROBE)
    c.close()
    assert calls==['/usage/current_balance','/v1/chat/completions']
    r=read_record(tmp_path);assert r['status']=='error' and r['error_phase']=='inference'
    assert r['exception_chain'] and 'SENSITIVE_DO_NOT_SAVE' not in json.dumps(r)
    assert BudgetGuard(tmp_path).status()['charged_or_reserved_usd']==.01
    assert PoeBudget(tmp_path).read()['entries'][r['run_id']]['charged_or_reserved_points']==100


@pytest.mark.parametrize('balance',[0,99,None,True,'10000'])
def test_insufficient_or_invalid_balance_no_model_request(monkeypatch,tmp_path,balance):
    calls=[]
    def transport(request):
        calls.append(request.url.path)
        return httpx.Response(200,json={'current_point_balance':balance})
    c=live_fixture(monkeypatch,tmp_path,transport)
    with pytest.raises(ModelError):c.complete(PROBE)
    c.close();assert calls==['/usage/current_balance']
    assert BudgetGuard(tmp_path).status()['charged_or_reserved_usd']==0
    r=read_record(tmp_path)
    assert PoeBudget(tmp_path).read()['entries'][r['run_id']]['charged_or_reserved_points']==0


def test_usd_budget_includes_preserved_old_unknown_cost(monkeypatch,tmp_path):
    guard=BudgetGuard(tmp_path);guard.reserve('old-openai',PROBE,64,0,{'input_per_million':2.5,'output_per_million':10})
    guard.finish('old-openai',None)
    old=guard.read()['entries']['old-openai']
    (tmp_path/'legacy.json').write_text(json.dumps({'mode':'live','run_id':'legacy','estimated_cost_usd':4.99}))
    c=live_fixture(monkeypatch,tmp_path,lambda request:pytest.fail('No request allowed'))
    with pytest.raises(ModelError):c.complete(PROBE)
    c.close();assert guard.read()['entries']['old-openai']==old


def test_points_cap_prevents_any_http(monkeypatch,tmp_path):
    c=live_fixture(monkeypatch,tmp_path,lambda request:pytest.fail('No request allowed'))
    path=tmp_path/'poe_account/authorization.json';data=json.loads(path.read_text());data['project_points_limit']=99;path.write_text(json.dumps(data))
    with pytest.raises(ModelError):c.complete(PROBE)
    c.close();assert BudgetGuard(tmp_path).status()['charged_or_reserved_usd']==0


@pytest.mark.parametrize('change',[{'model':'wrong-model'},{'usage':None}])
def test_model_and_usage_anomaly_no_regeneration(monkeypatch,tmp_path,change):
    calls=[]
    def transport(request):
        calls.append(request.url.path)
        return complete_response(request,**change) if request.url.path.endswith('/chat/completions') else handler(request)
    c=live_fixture(monkeypatch,tmp_path,transport)
    with pytest.raises(ModelError):c.complete(PROBE)
    c.close();r=read_record(tmp_path)
    assert r['status']=='completed_with_anomaly' and r['raw_response']
    assert calls.count('/v1/chat/completions')==1


@pytest.mark.parametrize('history_mode',['missing','unmatched','duplicate','over_cap','lookup_error'])
def test_usage_reconciliation_no_guess_no_retry(monkeypatch,tmp_path,history_mode):
    calls=[]
    def transport(request):
        calls.append(request.url.path)
        if request.url.path=='/usage/points_history':
            if history_mode=='lookup_error':return httpx.Response(500,json={'error':{'message':'SENSITIVE_DO_NOT_SAVE'}})
            data=history(points=101 if history_mode=='over_cap' else 5,query_id='unrelated' if history_mode=='unmatched' else 'fixture-query')
            if history_mode=='missing':data['data']=[]
            if history_mode=='duplicate':data['data']*=2
            return httpx.Response(200,json=data)
        return handler(request)
    c=live_fixture(monkeypatch,tmp_path,transport)
    with pytest.raises(ModelError):c.complete(PROBE)
    c.close();r=read_record(tmp_path)
    assert r['raw_response'] and r['response_id']=='fixture-query' and len(calls)==3
    assert (tmp_path/'provider_halts/poe.json').exists()
    if history_mode!='over_cap':
        assert r['actual_points'] is None and BudgetGuard(tmp_path).status()['charged_or_reserved_usd']==.01
    else:assert r['actual_points']==101


def test_json_parse_failure_preserved_once(tmp_path):
    calls=[]
    def transport(request):
        calls.append(request);data=mock_poe(request).json();data['choices'][0]['message']['content']='original invalid output'
        return httpx.Response(200,json=data)
    c=PoeClient(sdk=fixture_sdk(transport),log_dir=tmp_path)
    r=Baseline(c).recommend(RecommendRequest(profile_id='P1'));c.close()
    assert r.issues and r.recommendation is None and r.raw_response=='original invalid output' and len(calls)==1


def test_four_turn_chat_portfolio_and_provider_isolation(tmp_path):
    store=ConversationStore(tmp_path/'sessions');s=store.create('P1');c=PoeClient(log_dir=tmp_path/'usage')
    chat=ChatService(c,ProviderScopedStore(store,c))
    def send(text):return chat.send(ChatRequest(session_id=s['session_id'],request_id=str(uuid4()),message=text))
    first=send('Recommend a hypothetical portfolio.')
    why=send('Why Microsoft instead of Tesla?')
    assert why['portfolio'] is None and why['current_portfolio']==first['portfolio']
    cash=send('Keep 40% in cash.');assert cash['portfolio']['remaining_cash']==4000
    risk=send('Explain the risks.');assert risk['portfolio'] is None and risk['current_portfolio']==cash['portfolio']
    assert store.get(s['session_id'])['provider_context']['provider']=='poe'
    for cls in [APIClient,OpenRouterClient]:
        other=cls(log_dir=tmp_path/'other')
        with patch.object(other,'complete',side_effect=AssertionError('No request')),pytest.raises(SessionError):
            ChatService(other,ProviderScopedStore(store,other)).send(ChatRequest(session_id=s['session_id'],request_id=str(uuid4()),message='Why?'))
        other.close()
    c.close()


def test_api_endpoints_and_baseline_session_isolation(monkeypatch,tmp_path):
    monkeypatch.setenv('LLM_PROVIDER','poe');monkeypatch.setenv('LLM_MODE','mock');monkeypatch.setenv('PYTHON_DOTENV_DISABLED','1')
    c=PoeClient(log_dir=tmp_path/'usage');store=ConversationStore(tmp_path/'sessions')
    app.dependency_overrides[get_baseline]=lambda:Baseline(c)
    app.dependency_overrides[get_chat_client]=lambda:c
    app.dependency_overrides[get_store]=lambda:store
    try:
        with TestClient(app) as web:
            info=web.get('/model-info').json();assert info['provider']=='poe' and info['experiment_track']==POE_ACTIVE_TRACK
            assert web.get('/baseline.html').status_code==200
            session=web.post('/api/sessions',json={'profile_id':'P1'}).json()
            chat=web.post('/api/chat',json={'session_id':session['session_id'],'request_id':str(uuid4()),'message':'Recommend a portfolio. CHAT_ONLY_MARKER'})
            assert chat.status_code==200 and chat.json()['current_portfolio']
            baseline=web.post('/recommend',json={'profile_id':'P2'})
            assert baseline.status_code==200
            record=json.loads((tmp_path/'usage'/f'{baseline.json()["run_id"]}.json').read_text())
            assert len(record['messages'])==2 and record['messages'][0]['content']==PROMPT
            assert 'CHAT_ONLY_MARKER' not in json.dumps(record['messages']) and record['session_id'] is None
    finally:app.dependency_overrides.clear();c.close()


def test_frozen_files_old_reserve_and_source_project_unchanged():
    directory=ROOT/'reports/poe_integration_20261118'
    for name,value in json.loads((directory/'before_hashes.json').read_text()).items():
        from tests.budget_integrity import original_ledger_bytes
        path = ROOT / ('README_A_W8W9.md' if name == 'README.md' else name)
        data=original_ledger_bytes(path) if name=='logs/budget/ledger.json' else path.read_bytes()
        assert hashlib.sha256(data).hexdigest()==value,name
    for name,value in json.loads((directory/'comp4431_source_hashes.json').read_text()).items():
        assert hashlib.sha256(Path(name).read_bytes()).hexdigest()==value,name
    assert hashlib.sha256((ROOT/'experiments/baseline/baseline_prompt.txt').read_bytes()).hexdigest()==PROMPT_SHA256


@pytest.mark.parametrize('field,value',[('input_tokens_upper_bound',300),('max_output_tokens',16)])
def test_probe_ceiling_cannot_authorize_larger_request(monkeypatch,tmp_path,field,value):
    c=live_fixture(monkeypatch,tmp_path,lambda request:pytest.fail('No network allowed'))
    path=tmp_path/'poe_account/authorization.json';data=json.loads(path.read_text());data[field]=value;path.write_text(json.dumps(data))
    with pytest.raises(ModelError):c.complete(PROBE)
    c.close();assert BudgetGuard(tmp_path).status()['charged_or_reserved_usd']==0


@pytest.mark.parametrize('retry,url',[(1,POE_URL),(0,'https://api.openai.com/v1')])
def test_injected_sdk_cannot_change_url_or_retries(tmp_path,retry,url):
    sdk=OpenAI(api_key='fixture-only',base_url=url,max_retries=retry,http_client=httpx.Client(transport=httpx.MockTransport(mock_poe)))
    with pytest.raises(ValueError):PoeClient(sdk=sdk,log_dir=tmp_path)


def test_cost_summary_knows_actual_usd_without_estimate(monkeypatch,tmp_path):
    from backend.cost_report import summarize
    c=live_fixture(monkeypatch,tmp_path,handler);c.complete(PROBE);c.close()
    report=summarize(tmp_path)
    assert report['live_runs_with_unknown_cost']==0
    assert report['known_live_estimated_cost_usd']==0
    assert report['providers']['poe']['provider_reported_cost_usd']==.0004


def test_model_snapshot_recorded_only_when_returned(monkeypatch,tmp_path):
    def transport(request):
        if request.url.path.endswith('/chat/completions'):
            return complete_response(request,model='gpt-4o-2024-11-20',provider='OpenAI')
        return handler(request)
    c=live_fixture(monkeypatch,tmp_path,transport)
    r=c.complete(PROBE);c.close()
    assert r['actual_backing_model']=='gpt-4o-2024-11-20' and r['upstream_provider']=='OpenAI'
