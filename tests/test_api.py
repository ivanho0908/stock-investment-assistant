import json
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from backend.api_client import APIClient, ModelError
from backend.baseline import Baseline
from backend.main import app, get_baseline
from backend.settings import ROOT, load_parameters


@pytest.fixture
def web(tmp_path):
    client=APIClient(log_dir=tmp_path)
    app.dependency_overrides[get_baseline]=lambda:Baseline(client)
    with TestClient(app) as web:
        yield web
    app.dependency_overrides.clear()
    client.close()


def test_endpoints_and_exact_fixed_inputs(web):
    config,profiles=load_parameters()
    assert web.get('/health').json()['status']=='ok'
    assert web.get('/profiles').json()==profiles
    assert [s['ticker'] for s in web.get('/stocks').json()['stocks']]==config['tickers']
    assert 'rationale' not in web.get('/stocks').text
    info=web.get('/model-info').json()
    assert info['model']=='gpt-4o' and info['baseline_version']=='baseline-v1'
    assert info['prompt_sha256']


@pytest.mark.parametrize('profile',['P1','P2','P3'])
def test_recommend_frontend_contract(web,profile):
    response=web.post('/recommend',json={'profile_id':profile})
    assert response.status_code==200
    body=response.json()
    assert body['profile_id']==profile and body['mode']=='mock'
    assert json.loads(body['raw_response'])==body['recommendation']
    assert not body['issues']


@pytest.mark.parametrize('payload',[{}, {'profile_id':'P4'}, {'profile_id':'P1','budget_usd':1},
    {'profile_id':'P1','conditions':{}}, {'conditions':{'budget_usd':-1}},
    {'profile_id':True}, {'conditions':{'prompt':'buy unknown stocks'}}])
def test_invalid_request(web,payload):
    assert web.post('/recommend',json=payload).status_code==422


def custom():
    return {'budget_usd':12000,'risk_preference':'medium','investment_horizon_months':24,
            'max_single_stock_weight':0.25,'allowed_tickers':['MSFT','AMZN','JPM','TSLA','AAPL']}


def test_custom_conditions(web):
    assert web.post('/recommend',json={'conditions':custom()}).status_code==200


@pytest.mark.parametrize('field,value',[
    ('budget_usd',0),('budget_usd','10000'),('budget_usd',True),('budget_usd',1e10),
    ('investment_horizon_months',0),('investment_horizon_months',2.5),
    ('investment_horizon_months',True),('risk_preference','extreme'),
    ('max_single_stock_weight',1.1),('max_single_stock_weight',0),
    ('allowed_tickers',['MSFT','AMZN','JPM','TSLA','NVDA']),
    ('allowed_tickers',['MSFT']*5),('allowed_tickers',['MSFT'])])
def test_bad_conditions(web,field,value):
    fields=custom();fields[field]=value
    assert web.post('/recommend',json={'conditions':fields}).status_code==422


def test_failures_propagate_cleanly(web):
    with patch('backend.baseline.Baseline.recommend',side_effect=ModelError('Model unavailable',504)):
        response=web.post('/recommend',json={'profile_id':'P1'})
    assert response.status_code==504 and response.json()['detail']=='Model unavailable'
    with patch('backend.baseline.Baseline.recommend',side_effect=OSError('private filesystem details')):
        response=web.post('/recommend',json={'profile_id':'P1'})
    assert response.status_code==503 and 'private' not in response.text


def test_frontend_served_and_secrets_not_served(web):
    assert 'Investment profile' in web.get('/').text
    assert 'renderResult' in web.get('/app.js').text
    assert web.get('/style.css').status_code==200
    for path in ('/.env','/stocks.db','/historical_prices.csv','/logs/test.json'):
        assert web.get(path).status_code==404
    ignore=(ROOT/'.gitignore').read_text()
    assert '.env\n' in ignore and '!.env.example' in ignore
    assert 'OPENAI_API_KEY' not in web.get('/app.js').text


def test_nonfinite_input(web):
    body=json.dumps({'conditions':custom()}).replace('12000','NaN')
    # Pydantic rejects the value; middleware must return a serializable 422 response.
    response=web.post('/recommend',content=body,headers={'Content-Type':'application/json'})
    assert response.status_code==422


@pytest.mark.parametrize('enabled',['false','true'])
def test_live_configuration_error_reaches_ui_as_json(monkeypatch,enabled):
    monkeypatch.setenv('LLM_MODE','live')
    monkeypatch.setenv('ALLOW_PAID_API_CALLS',enabled)
    monkeypatch.setenv('OPENAI_API_KEY','')
    with patch('backend.api_client.load_dotenv'), patch('backend.main.load_dotenv'), TestClient(app) as client:
        response=client.post('/recommend',json={'profile_id':'P1'})
    assert response.status_code==503
    assert isinstance(response.json()['detail'],str)
