"""Read-only balance preparation, entirely with synthetic credentials/transports."""
import json
from pathlib import Path
from unittest.mock import patch
import httpx
import pytest
from backend.poe_balance import BALANCE_URL,key_state,prepare,query_once


@pytest.fixture
def environment(monkeypatch,tmp_path):
    monkeypatch.delenv('POE_API_KEY',raising=False)
    file=tmp_path/'.env';file.write_text('POE_API_KEY=fixture-balance-secret\n');file.chmod(0o600)
    return file,tmp_path/'run'


def test_prepare_never_uses_network_or_prints_key(environment):
    file,directory=environment
    with patch('backend.poe_balance.httpx.Client',side_effect=AssertionError('No network')):
        record=prepare(directory,file)
    assert record['key_state']['configured'] and record['key_state']['env_file_private']
    assert record['authenticated_requests_sent']==0 and record['current_point_balance'] is None
    assert 'fixture-balance-secret' not in json.dumps(record)


def test_missing_key_is_not_validated(environment):
    file,_=environment;file.write_text('POE_API_KEY=\n')
    assert key_state(file)['configured'] is False


def test_no_approval_means_no_request(environment):
    file,directory=environment;prepare(directory,file)
    with patch('backend.poe_balance.httpx.Client',side_effect=AssertionError('No network')):
        with pytest.raises(PermissionError):query_once(directory,env_file=file)
    assert not (directory/'balance_intent.json').exists()


def test_one_fixed_get_only_and_no_account_response_leak(environment):
    file,directory=environment;prepare(directory,file);calls=[]
    def handler(request):
        calls.append(request)
        assert request.method=='GET' and str(request.url)==BALANCE_URL
        assert request.headers['Authorization']=='Bearer fixture-balance-secret'
        return httpx.Response(200,json={'current_point_balance':1234,'sensitive_extra':'NEVER_SAVE'})
    result=query_once(directory,approved=True,env_file=file,transport=httpx.MockTransport(handler))
    assert len(calls)==1 and result['current_point_balance']==1234 and result['model_permission_verified'] is False
    assert 'NEVER_SAVE' not in json.dumps(result) and 'fixture-balance-secret' not in json.dumps(result)
    with pytest.raises(FileExistsError):query_once(directory,approved=True,env_file=file,transport=httpx.MockTransport(handler))
    assert len(calls)==1


@pytest.mark.parametrize('scenario',['redirect','401','403','429','500','timeout','malformed','negative','bool'])
def test_error_stops_no_retry_or_redirect(environment,scenario):
    file,directory=environment;prepare(directory,file);calls=[]
    def handler(request):
        calls.append(request)
        if scenario=='timeout':raise httpx.ReadTimeout('fixture-balance-secret',request=request)
        if scenario=='redirect':return httpx.Response(302,headers={'Location':'https://other.example/'})
        if scenario.isdigit():return httpx.Response(int(scenario),json={'message':'fixture-balance-secret'})
        if scenario=='malformed':return httpx.Response(200,text='fixture-balance-secret')
        return httpx.Response(200,json={'current_point_balance':-1 if scenario=='negative' else True})
    result=query_once(directory,approved=True,env_file=file,transport=httpx.MockTransport(handler))
    assert len(calls)==1 and result['status']=='error' and result['current_point_balance'] is None
    assert 'fixture-balance-secret' not in json.dumps(result)


def test_insecure_env_blocks_before_intent(environment):
    file,directory=environment;prepare(directory,file);file.chmod(0o644)
    with pytest.raises(ValueError):query_once(directory,approved=True,env_file=file)
    assert not (directory/'balance_intent.json').exists()
