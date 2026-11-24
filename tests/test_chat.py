"""All SDK calls in these tests are synthetic HTTP transports; no live OpenAI access."""
import json
from pathlib import Path
from uuid import uuid4
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.api_client import APIClient, ModelError
from backend.baseline import PROMPT
from backend.chat import ChatService, CHAT_PROMPT
from backend.chat_routes import get_store, get_chat_client
from backend.chat_schemas import ChatRequest
from backend.conversations import ConversationStore, SessionError
from backend.main import app
from backend.settings import ROOT, load_parameters
from tests.test_baseline import completion, sdk_for


@pytest.fixture
def setup(tmp_path):
    store=ConversationStore(tmp_path/'conversations')
    client=APIClient(log_dir=tmp_path/'usage')
    yield store,client
    client.close()


@pytest.fixture
def chat_web(setup):
    store,client=setup
    app.dependency_overrides[get_store]=lambda:store
    app.dependency_overrides[get_chat_client]=lambda:client
    with TestClient(app) as web:
        yield web,store,client
    app.dependency_overrides.clear()


def send(store,client,session,message,**kwargs):
    return ChatService(client,store).send(ChatRequest(session_id=session['session_id'],
        request_id=str(uuid4()),message=message,**kwargs))


def test_scripted_multiturn_and_order_and_restoration(setup):
    store,client=setup
    session=store.create('P1')
    first=send(store,client,session,'I have $10,000 and prefer conservative investments. What would you recommend?')
    assert first['portfolio'] and not first['issues']
    assert first['portfolio']['remaining_cash']==2000
    why=send(store,client,session,'Why Microsoft instead of Tesla?')
    assert why['portfolio'] is None and 'MSFT' in why['assistant_message'] and 'TSLA' in why['assistant_message']
    assert why['current_portfolio']==first['portfolio']
    compare=send(store,client,session,'Compare the first two recommendations.')
    assert compare['portfolio'] is None and 'MSFT' in compare['assistant_message'] and 'AMZN' in compare['assistant_message']
    revised=send(store,client,session,'What if I want to keep 40% in cash?')
    assert revised['portfolio']['remaining_cash']==4000
    assert sum(s['amount_usd'] for s in revised['portfolio']['stocks'])==6000
    risk=send(store,client,session,'Explain the main risks in simpler terms.')
    assert risk['portfolio'] is None and risk['current_portfolio']==revised['portfolio']
    assert 'lose value' in risk['assistant_message']
    restored=ConversationStore(store.directory).get(session['session_id'])
    assert restored['revision']==5 and len(restored['messages'])==10
    assert [m['role'] for m in restored['messages']]==['user','assistant']*5
    assert restored['current_portfolio']==revised['portfolio']
    assert all(m['mode']=='mock' for m in restored['messages'] if m['role']=='assistant')
    records=[json.loads(p.read_text()) for p in client.log_dir.glob('*.json')]
    assert len(records)==5 and all(r['workflow']=='conversational_demo' for r in records)
    assert all(r['baseline_version'] is None and r['estimated_cost_usd']==0 for r in records)
    assert all('Simulated response' in r['assessment']['assistant_message'] for r in records)


@pytest.mark.parametrize('profile',['P1','P2','P3'])
def test_original_profile_caps_and_conditions(setup,profile):
    store,client=setup;session=store.create(profile)
    result=send(store,client,session,'Recommend a hypothetical portfolio.')
    original=next(p for p in load_parameters()[1]['profiles'] if p['profile_id']==profile)
    for key in ('budget_usd','risk_preference','investment_horizon_months','max_single_stock_weight'):
        assert result['conditions'][key]==original[key]
    assert all(s['amount_usd']<=original['budget_usd']*original['max_single_stock_weight'] for s in result['portfolio']['stocks'])


def test_session_and_profile_isolation(setup):
    store,client=setup;a=store.create('P1');b=store.create('P2');c=store.create('P1')
    send(store,client,a,'Recommend my portfolio, secret marker alpha.')
    assert store.get(b['session_id'])['messages']==[]
    assert store.get(c['session_id'])['current_portfolio'] is None
    with pytest.raises(SessionError,match='Profile does not match'):
        send(store,client,a,'Why that stock?',profile_id='P3')
    send(store,client,b,'Recommend a portfolio.')
    b_record=next(json.loads(p.read_text()) for p in client.log_dir.glob('*.json')
                  if json.loads(p.read_text())['session_id']==b['session_id'])
    assert 'secret marker alpha' not in json.dumps(b_record)
    assert len(store.get(a['session_id'])['messages'])==2


def test_context_is_bounded_but_keeps_current_portfolio(setup):
    store,client=setup;session=store.create('P1')
    send(store,client,session,'Recommend a portfolio.')
    for i in range(22): send(store,client,session,f'Explain portfolio risks in simple terms, turn {i}.')
    saved=store.get(session['session_id'])
    assert len(saved['messages'])==40 and saved['discarded_messages']==6
    assert saved['messages'][0]['role']=='user'
    latest=max((json.loads(p.read_text()) for p in client.log_dir.glob('*.json')),key=lambda r:r['timestamp_utc'])
    assert len(latest['messages'])==43 # Two system messages, all 40 retained messages, and the new user message.
    assert [m['role'] for m in latest['messages'][2:-1]]==['user','assistant']*20
    assert json.loads(latest['messages'][1]['content'])['current_portfolio']==saved['current_portfolio']


def test_custom_missing_preferences_are_not_invented(setup):
    store,client=setup;session=store.create(None)
    result=send(store,client,session,'I have $10000. What would you recommend?')
    assert result['conditions'] is None and result['portfolio'] is None
    assert result['custom_preferences']=={'budget_usd':10000.0}
    assert 'horizon' in result['assistant_message'] and 'risk preference' in result['assistant_message']
    result=send(store,client,session,'I prefer conservative investments for 12 months. Maximum stock cap 20%. Recommend a portfolio.')
    assert result['profile_id'] is None and result['conditions']['max_single_stock_weight']==0.2
    assert result['portfolio'] and result['conditions']['investment_horizon_months']==12
    assert load_parameters()[1]['profiles'][0]['budget_usd']==10000


def test_custom_condition_change_invalidates_stale_portfolio(setup):
    store,client=setup;session=store.create(None)
    send(store,client,session,'Budget $10000, low risk, 12 months, cap 20%. Recommend a portfolio.')
    result=send(store,client,session,'My budget is $20000. Explain risks.')
    assert result['conditions']['budget_usd']==20000 and result['current_portfolio'] is None


@pytest.mark.parametrize('text',['Keep 101% in cash.','Keep -5% in cash.','Keep 20% in cash or 40% in cash.'])
def test_invalid_cash_no_model_call_no_state_change(setup,text):
    store,client=setup;session=store.create('P1')
    with patch.object(client,'complete') as complete,pytest.raises(SessionError):
        send(store,client,session,text)
    complete.assert_not_called()
    assert store.get(session['session_id'])['revision']==0


@pytest.mark.parametrize('cash',[0,40,100])
def test_cash_revisions(setup,cash):
    store,client=setup;session=store.create('P1')
    result=send(store,client,session,f'Keep {cash}% in cash.')
    assert not result['issues'] and result['portfolio']['remaining_cash']==cash*100


def test_clarification_and_named_reduction(setup):
    store,client=setup;session=store.create('P1')
    result=send(store,client,session,'Recommend a portfolio.')
    original=result['portfolio']
    result=send(store,client,session,'What if I reduce its allocation?')
    assert result['portfolio'] is None and result['current_portfolio']==original
    assert 'ticker' in result['assistant_message']
    reduced=send(store,client,session,'Reduce Microsoft to 10%.')
    assert reduced['portfolio']['stocks'][0]['amount_usd']==1000
    assert reduced['portfolio']['remaining_cash']==2600


def test_risk_followup_without_portfolio_does_not_create_one(setup):
    store,client=setup;session=store.create('P1')
    result=send(store,client,session,'Explain the risks of this stock universe.')
    assert result['portfolio'] is None and 'lose value' in result['assistant_message']


def test_idempotent_request_and_stale_revision(setup):
    store,client=setup;session=store.create('P1')
    request=ChatRequest(session_id=session['session_id'],request_id=str(uuid4()),message='Recommend a portfolio.',expected_revision=0)
    service=ChatService(client,store)
    first=service.send(request)
    with patch.object(client,'complete') as complete:
        assert service.send(request)==first
        complete.assert_not_called()
    assert len(store.get(session['session_id'])['messages'])==2
    with pytest.raises(SessionError,match='different message'):
        service.send(request.model_copy(update={'message':'Different text'}))
    with pytest.raises(SessionError,match='another tab'):
        send(store,client,session,'Why MSFT?',expected_revision=0)


def test_busy_session_blocks_concurrent_send_and_clear(setup):
    store,client=setup;session=store.create('P1')
    with store.locked(session['session_id']):
        with pytest.raises(SessionError,match='busy'):
            send(store,client,session,'Recommend a portfolio.')
        with pytest.raises(SessionError,match='busy'):
            store.delete(session['session_id'])
    assert store.get(session['session_id'])['revision']==0


@pytest.mark.parametrize('kind',['bad_json','over_cap','unknown','missing_risks','cash_violation','truncated','refusal','duplicate_key'])
def test_invalid_output_logged_without_portfolio_replacement(setup,kind):
    store,client=setup;session=store.create('P1')
    previous=send(store,client,session,'Recommend a portfolio.')['portfolio']
    portfolio=json.loads(json.dumps(previous))
    if kind=='over_cap': portfolio['stocks'][0]['amount_usd']=9000
    if kind=='unknown': portfolio['stocks'][0]['ticker']='NVDA'
    if kind=='missing_risks': del portfolio['stocks'][0]['key_risks']
    if kind=='cash_violation': pass # original 20% cash fails new requested 40%
    raw=json.dumps({'assistant_message':'Original answer.','portfolio':portfolio})
    if kind=='bad_json': raw='not JSON'
    if kind=='duplicate_key': raw='{"assistant_message":"a","assistant_message":"b","portfolio":null}'
    replacement=APIClient(log_dir=client.log_dir,sdk=sdk_for(lambda _:completion(raw,'length' if kind=='truncated' else 'stop','refused' if kind=='refusal' else None)))
    result=send(store,replacement,session,'Keep 40% in cash.' if kind=='cash_violation' else 'Recommend another portfolio.')
    assert result['issues'] and result['portfolio'] is None and result['raw_response']==raw
    assert store.get(session['session_id'])['current_portfolio']==previous
    record=json.loads((client.log_dir/f'{result["run_id"]}.json').read_text())
    assert record['raw_response']==raw and record['assessment']['issues']
    replacement.close()


def test_network_error_keeps_state_and_audits(setup):
    store,client=setup;session=store.create('P1')
    def fail(request): raise httpx.ConnectError('secret',request=request)
    replacement=APIClient(log_dir=client.log_dir,sdk=sdk_for(fail))
    with pytest.raises(ModelError):send(store,replacement,session,'Recommend a portfolio.')
    assert store.get(session['session_id'])['messages']==[]
    record=json.loads(next(client.log_dir.glob('*.json')).read_text())
    assert record['workflow']=='conversational_demo' and record['status']=='error'
    assert 'secret' not in json.dumps(record)
    replacement.close()


def test_api_creation_history_delete_and_validation(chat_web):
    web,store,client=chat_web
    response=web.post('/api/sessions',json={'profile_id':'P1'})
    assert response.status_code==201
    session=response.json()
    assert web.get('/api/sessions/'+session['session_id']).json()['messages']==[]
    request={'session_id':session['session_id'],'request_id':str(uuid4()),'message':'Recommend a portfolio.','profile_id':'P1'}
    result=web.post('/api/chat',json=request)
    assert result.status_code==200 and result.json()['portfolio']
    assert len(web.get('/api/sessions/'+session['session_id']).json()['messages'])==2
    assert web.delete('/api/sessions/'+session['session_id']).status_code==204
    assert web.get('/api/sessions/'+session['session_id']).status_code==404
    assert web.post('/api/chat',json=request).status_code==404
    new=web.post('/api/sessions',json={'profile_id':'P1'}).json()
    assert new['session_id']!=session['session_id'] and new['current_portfolio'] is None
    assert web.post('/api/sessions',json={'profile_id':'P9'}).status_code==422
    assert web.get('/api/sessions/not-a-uuid').status_code==422
    for message in ('',' ','x'*2001):
        assert web.post('/api/chat',json={**request,'message':message}).status_code==422
    assert web.post('/api/chat',json={**request,'session_id':'../../stocks.db'}).status_code==422
    assert web.get('/logs/conversations/'+new['session_id']+'.json').status_code==404


def test_baseline_after_chat_has_no_conversation_or_retrieval(chat_web,tmp_path):
    web,store,client=chat_web
    session=store.create('P3')
    send(store,client,session,'Recommend a portfolio with marker conversation-only-zebra.')
    captured=[]
    def handler(request):
        captured.append(json.loads(request.content))
        return completion(json.dumps({'recommended_stocks':[],'remaining_cash_usd':10000.0,'basic_purchase_steps':['Test']}))
    baseline_client=APIClient(log_dir=tmp_path/'baseline',sdk=sdk_for(handler))
    from backend.main import get_baseline
    from backend.baseline import Baseline
    app.dependency_overrides[get_baseline]=lambda:Baseline(baseline_client)
    with patch('sqlite3.connect',side_effect=AssertionError('No DB retrieval')):
        result=web.post('/recommend',json={'profile_id':'P1'})
    assert result.status_code==200
    messages=captured[0]['messages']
    assert len(messages)==2 and messages[0]['content']==PROMPT
    assert 'conversation-only-zebra' not in json.dumps(messages)
    assert 'CONVERSATIONAL_DEMO' not in json.dumps(messages)
    assert 'tools' not in captured[0]
    assert store.get(session['session_id'])['revision']==1
    baseline_client.close()


def test_original_baseline_and_tests_unchanged():
    import hashlib
    before=json.loads((ROOT/'reports/chat_refactor/before_hashes.json').read_text())
    original_test = ROOT / 'reports/project_cleanup/test_baseline.before.txt'
    assert hashlib.sha256(original_test.read_bytes()).hexdigest() == before['tests/test_baseline.py']
    for name in ('backend/baseline.py','backend/schemas.py','tests/test_api.py','baseline_manifest.json','.gitignore'):
        assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==before[name],name


def test_custom_ambiguous_risk_is_not_assumed(setup):
    store,client=setup;session=store.create(None)
    result=send(store,client,session,'I have $10000. Are high fees a problem?')
    assert 'risk_preference' not in result['custom_preferences']
    assert result['conditions'] is None and result['portfolio'] is None


def test_chat_api_errors_and_no_cache(chat_web):
    web,store,client=chat_web
    created=web.post('/api/sessions',json={'profile_id':'P1'})
    assert created.headers['cache-control']=='no-store'
    session=created.json()
    assert web.get('/api/sessions/'+session['session_id']).headers['cache-control']=='no-store'
    request={'session_id':session['session_id'],'request_id':str(uuid4()),'message':'Recommend a portfolio.'}
    with patch.object(client,'complete',side_effect=ModelError('Model timeout',504)):
        assert web.post('/api/chat',json=request).status_code==504
    with patch.object(store,'save',side_effect=OSError('private storage path')):
        response=web.post('/api/sessions',json={'profile_id':'P1'})
    assert response.status_code==503 and 'private storage' not in response.text


def test_chat_context_never_reads_prices_or_includes_stock_rationale(setup):
    store,client=setup;session=store.create('P1')
    original=Path.read_bytes
    def guarded(path):
        assert path.name not in ('historical_prices.csv','stocks.db','STOCK_SELECTION.md')
        return original(path)
    with patch.object(Path,'read_bytes',guarded),patch('sqlite3.connect',side_effect=AssertionError('No database')):
        result=send(store,client,session,'Recommend a portfolio.')
    record=json.loads((client.log_dir/f'{result["run_id"]}.json').read_text())
    assert record['messages'][0]['content']==CHAT_PROMPT
    context=json.loads(record['messages'][1]['content'])
    assert set(context)=={'profile_id','conditions','custom_preferences','cash_target_percentage','current_portfolio'}
    assert 'rationale' not in json.dumps(context) and 'prices' not in context


def test_original_baseline_frontend_assets_preserved():
    import hashlib
    before=json.loads((ROOT/'reports/chat_refactor/before_hashes.json').read_text())
    assert hashlib.sha256((ROOT/'frontend/baseline.js').read_bytes()).hexdigest()==before['frontend/app.js']
    assert hashlib.sha256((ROOT/'frontend/baseline.css').read_bytes()).hexdigest()==before['frontend/style.css']
