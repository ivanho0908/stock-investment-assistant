"""Synthetic complete-round tests; no real .env, credential or network access."""
from pathlib import Path
from unittest.mock import patch
import json
import httpx
from openai import OpenAI
import pytest

from backend.api_client import mock_completion
from backend.poe_acceptance import AcceptanceRound
from backend.poe_balance import save_once


def round_fixture(monkeypatch,tmp_path,failure=None):
    import backend.poe_acceptance as module
    monkeypatch.setattr(module,'ROOT',tmp_path)
    monkeypatch.setattr('backend.poe_client.ROOT',tmp_path)
    monkeypatch.setattr(module,'key_state',lambda:{'configured':True,'env_file_private':True})
    monkeypatch.setattr(module,'load_dotenv',lambda *a,**k:None)
    monkeypatch.setenv('POE_API_KEY','fixture-not-real')
    for name in ['LLM_PROVIDER','LLM_MODE','ALLOW_PAID_API_CALLS','ALLOW_POE_USAGE_API_CALLS']:monkeypatch.setenv(name,'mock')
    path=tmp_path/'round';path.mkdir()
    save_once(path/'balance_result.json',{'status':'success','current_point_balance':960969})
    save_once(path/'official_rate_card.json',{'eight_request_max_points_reserve':38400})
    calls=[];ordinal=0
    def handler(request):
        nonlocal ordinal
        calls.append(request.url.path)
        if request.url.path=='/usage/points_history':
            if failure=='history':return httpx.Response(500,json={'error':{'message':'SECRET'}})
            return httpx.Response(200,json={'data':[{'query_id':f'query-{ordinal}','bot_name':'gpt-4o','usage_type':'API','cost_points':1,'cost_usd':'0.0001'}]})
        assert request.url.path=='/v1/chat/completions'
        ordinal+=1;body=json.loads(request.content)
        if failure=='connection':raise httpx.ConnectError('SECRET',request=request)
        if len(body['messages'])==1:
            assert body['max_completion_tokens']==64
            response={'choices':[{'index':0,'message':{'role':'assistant','content':'{"status":"ok"}'},'finish_reason':'stop'}]}
        else:
            assert body['max_completion_tokens']==2000
            response=mock_completion(request).json()
        response.update(id=f'query-{ordinal}',model='gpt-4o',object='chat.completion',created=0,
                        usage={'prompt_tokens':100,'completion_tokens':50,'total_tokens':150})
        return httpx.Response(200,json=response)
    sdk=OpenAI(api_key='fixture-not-real',base_url='https://api.poe.com/v1',max_retries=0,
               http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    monkeypatch.setattr(module,'OpenAI',lambda **kwargs:sdk)
    return path,calls


def test_complete_eight_call_round_and_no_extra_balance(monkeypatch,tmp_path):
    path,calls=round_fixture(monkeypatch,tmp_path)
    result=AcceptanceRound(path).execute()
    assert result['status']=='completed' and result['main_call_attempts']==8
    assert result['connection_passed'] and result['chat_passed']
    assert len(result['baselines'])==3 and result['verified_points_consumed']==8
    assert calls.count('/v1/chat/completions')==8 and calls.count('/usage/points_history')==8
    assert '/usage/current_balance' not in calls
    assert len(list((path/'raw').glob('*.json')))==8
    count=len(calls)
    with pytest.raises(FileExistsError):AcceptanceRound(path).execute()
    assert len(calls)==count


@pytest.mark.parametrize('failure',['connection','history'])
def test_error_stops_immediately_with_immutable_raw(monkeypatch,tmp_path,failure):
    path,calls=round_fixture(monkeypatch,tmp_path,failure)
    result=AcceptanceRound(path).execute()
    assert result['status']=='stopped' and result['main_call_attempts']==1
    assert calls.count('/v1/chat/completions')==1
    assert not (path/'baselines').exists()
    raw=json.loads((path/'raw/connection.json').read_text())
    assert raw['status']=='error' and 'SECRET' not in json.dumps(raw)
    if failure=='history':assert raw['raw_response']=='{"status":"ok"}'
    assert result['safe_process_defaults_restored']
