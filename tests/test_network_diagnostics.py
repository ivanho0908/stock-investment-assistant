"""Offline checks: no credential files, no network or paid requests."""
from unittest.mock import patch
import socket
import ssl

import httpx
import pytest

from scripts import diagnose_network as diag


@pytest.mark.parametrize('header',['Authorization','Proxy-Authorization','Cookie','api-key','x-api-key','openai-api-key'])
def test_rejects_credentials_before_transmission(header):
    request=httpx.Request('GET',diag.URL,headers={header:'synthetic-never-sent'})
    with pytest.raises(ValueError,match='Credential'):
        diag.require_no_auth(request)


@pytest.mark.parametrize('method,url',[('POST',diag.URL),('GET','https://api.openai.com/v1/chat/completions'),
                                      ('GET','https://third-party.invalid/v1/models'),('GET','http://api.openai.com/v1/models')])
def test_only_fixed_unauthenticated_get_permitted(method,url):
    with pytest.raises(ValueError):diag.require_no_auth(httpx.Request(method,url))


def test_environment_whitelist_never_reads_key_or_copies_proxy_credentials():
    class NoKeyRead(dict):
        def __getitem__(self,key):
            if key=='OPENAI_API_KEY':raise AssertionError('Never read a Key')
            return super().__getitem__(key)
    environment=NoKeyRead({'OPENAI_API_KEY':'not-accessible','PATH':'/usr/bin','HTTPS_PROXY':'http://user:password@localhost:1234'})
    with patch.object(diag.os,'environ',environment):
        copied=diag.sanitized_environment()
    assert copied=={'PATH':'/usr/bin'}


def test_certificate_and_dns_cause_classification_without_message_leak():
    tls=ssl.SSLCertVerificationError(1,'synthetic message must not be saved')
    outer=httpx.ConnectError('synthetic secret must not be saved');outer.__cause__=tls
    chain=diag.cause_types(outer)
    assert diag.classify(chain)=='C_tls_certificate_verification'
    assert 'synthetic' not in str(chain)
    assert diag.classify(diag.cause_types(socket.gaierror(8,'redacted')))== 'A_dns_failure'
    assert diag.classify(diag.cause_types(httpx.ConnectTimeout('redacted')))== 'D_connect_timeout'
    assert diag.classify(diag.cause_types(httpx.ReadTimeout('redacted')))== 'E_read_timeout'


def test_raw_ssl_error_is_not_assumed_certificate_verification():
    chain=diag.cause_types(ssl.SSLError(1,'redacted'))
    assert diag.classify(chain)=='H_insufficient_evidence'


def test_python_401_is_successful_unauthenticated_reachability():
    real=httpx.Client
    captured=[]
    def handler(request):
        captured.append(request)
        assert 'authorization' not in request.headers
        return httpx.Response(401,json={'error':'not authenticated'})
    def factory(**kwargs):
        assert kwargs['verify'] is True and kwargs['follow_redirects'] is False
        return real(**kwargs,transport=httpx.MockTransport(handler))
    with patch.object(diag.httpx,'Client',side_effect=factory):
        result=diag.python_get(False)
    assert result['http_status']==401 and result['status']=='http_response'
    assert len(captured)==1 and not result['authorization_sent']


def test_authenticated_proxy_environment_skips_probe_without_client():
    with patch.dict(diag.os.environ,{'HTTPS_PROXY':'http://user:password@localhost:1234'}),patch.object(diag.httpx,'Client',side_effect=AssertionError('No client')):
        result=diag.python_get(True)
    assert result['status']=='skipped'


def test_curl_ignores_config_netrc_and_has_no_auth_or_tls_bypass():
    from types import SimpleNamespace
    process=SimpleNamespace(returncode=0,stdout='401 0.001 0.002 0.003 0.004 0.005 0',stderr='not serialized')
    with patch.object(diag.subprocess,'run',return_value=process) as call:
        result=diag.curl_get()
    args=call.call_args.args[0]
    assert args[1]=='-q' and '--no-netrc' in args
    assert '--insecure' not in args and '-k' not in args
    assert '--header' not in args and '--user' not in args
    assert args[-1]==diag.URL and result['http_status']=='401'
    assert 'not serialized' not in str(result)


def test_api_initialization_in_mock_is_offline_and_retries_zero(tmp_path):
    from backend.api_client import APIClient
    client=APIClient('mock',log_dir=tmp_path,max_retries=0)
    assert client.sdk.max_retries==0
    assert str(client.sdk.base_url)=='https://api.openai.com/v1/'
    assert client.sdk.timeout==20
    client.close()
