"""Unauthenticated OpenAI network diagnostics. Never loads .env or OpenAI SDK.

Only DNS, socket/TLS, and GET https://api.openai.com/v1/models are permitted.
No Authorization, cookies, netrc, redirects, model completions or TLS bypasses.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import socket
import ssl
import subprocess
import time
from urllib.parse import urlsplit

import certifi
import httpx

HOST='api.openai.com'
URL='https://api.openai.com/v1/models'
PROXY_NAMES=('HTTP_PROXY','HTTPS_PROXY','ALL_PROXY','http_proxy','https_proxy','all_proxy')
CERT_NAMES=('SSL_CERT_FILE','SSL_CERT_DIR','REQUESTS_CA_BUNDLE','CURL_CA_BUNDLE')
SAFE_ENV_NAMES=('PATH','TMPDIR','LANG','LC_ALL','NO_PROXY','no_proxy')+PROXY_NAMES+CERT_NAMES


def sanitized_environment() -> dict:
    # Deliberately do not iterate/copy environment values and never access any Key.
    result={name:os.environ[name] for name in SAFE_ENV_NAMES if name in os.environ}
    for name in PROXY_NAMES:
        if name in result:
            parsed=urlsplit(result[name])
            if parsed.username is not None or parsed.password is not None:
                result.pop(name) # no proxy credentials transmitted in diagnostics
    return result


def cause_types(exc: BaseException) -> list[dict]:
    chain=[]
    seen=set()
    while exc is not None and id(exc) not in seen and len(chain)<10:
        seen.add(id(exc))
        item={'type':type(exc).__name__,'module':type(exc).__module__}
        for name in ('errno','verify_code'):
            value=getattr(exc,name,None)
            if isinstance(value,int): item[name]=value
        # No exception strings/traceback/URL/userinfo are serialized.
        chain.append(item)
        exc=exc.__cause__ if exc.__cause__ is not None else exc.__context__
    return chain


def classify(chain: list[dict]) -> str:
    names={row['type'] for row in chain}
    if 'gaierror' in names:return 'A_dns_failure'
    if 'SSLCertVerificationError' in names:return 'C_tls_certificate_verification'
    if 'ProxyError' in names:return 'B_proxy_failure'
    if 'ConnectTimeout' in names:return 'D_connect_timeout'
    if 'ReadTimeout' in names:return 'E_read_timeout'
    if names & {'ConnectionResetError','SSLEOFError','RemoteProtocolError','ReadError'}:return 'E_connection_interruption'
    if names & {'TimeoutError','timeout'}:return 'H_socket_or_tls_timeout_without_subphase_evidence'
    return 'H_insufficient_evidence'


def require_no_auth(request: httpx.Request) -> None:
    if request.method!='GET' or str(request.url)!=URL:
        raise ValueError('Only the fixed unauthenticated models GET is permitted.')
    forbidden={'authorization','proxy-authorization','cookie','api-key','x-api-key','openai-api-key'}
    if forbidden.intersection(name.lower() for name in request.headers):
        raise ValueError('Credential-bearing request refused before network transmission.')


def metadata() -> dict:
    proxy={name:{'present':True,'scheme':urlsplit(os.environ[name]).scheme,
                 'credentials_present':urlsplit(os.environ[name]).username is not None,
                 'loopback':urlsplit(os.environ[name]).hostname in {'localhost','127.0.0.1','::1'}}
           for name in PROXY_NAMES if name in os.environ}
    cert={name:{'present':True,'path_exists':Path(os.environ[name]).exists()} for name in CERT_NAMES if name in os.environ}
    relevant=set(PROXY_NAMES+CERT_NAMES+('OPENAI_BASE_URL','OPENAI_PROXY','NO_PROXY','no_proxy','SSLKEYLOGFILE','PYTHONHTTPSVERIFY'))
    return {'environment_names_only':sorted(name for name in os.environ if name in relevant),
            'proxy_variables':proxy,'certificate_variables':cert,'ssl_version':ssl.OPENSSL_VERSION,
            'certifi_bundle_exists':Path(certifi.where()).is_file(),
            'system_default_ca_file_exists':bool(ssl.get_default_verify_paths().cafile),
            'system_default_ca_dir_exists':bool(ssl.get_default_verify_paths().capath),
            'dotenv_loaded':False,'openai_sdk_used':False,'authorization_headers_allowed':False}


def dns() -> dict:
    start=time.monotonic()
    try:
        addresses=socket.getaddrinfo(HOST,443,type=socket.SOCK_STREAM)
        return {'status':'resolved','elapsed_seconds':time.monotonic()-start,
                'addresses':sorted({row[4][0] for row in addresses}),
                'families':sorted({socket.AddressFamily(row[0]).name for row in addresses})}
    except Exception as exc:
        chain=cause_types(exc)
        return {'status':'failed','elapsed_seconds':time.monotonic()-start,'causes':chain,'category':classify(chain)}


def tls_probe() -> dict:
    start=time.monotonic()
    phase='tcp_connect'
    try:
        context=ssl.create_default_context(cafile=certifi.where())
        with socket.create_connection((HOST,443),timeout=5) as stream:
            connected=time.monotonic()-start
            phase='tls_handshake'
            with context.wrap_socket(stream,server_hostname=HOST) as secured:
                return {'status':'verified','tcp_seconds':connected,'elapsed_seconds':time.monotonic()-start,
                        'tls_version':secured.version(),'certificate_verified':True}
    except Exception as exc:
        chain=cause_types(exc)
        return {'status':'failed','phase':phase,'elapsed_seconds':time.monotonic()-start,
                'causes':chain,'category':classify(chain),'certificate_verification_disabled':False}


def python_get(trust_env: bool) -> dict:
    if trust_env and any(urlsplit(os.environ[name]).username is not None for name in PROXY_NAMES if name in os.environ):
        return {'status':'skipped','reason':'Credential-bearing proxy environment; no credentials may be transmitted.'}
    start=time.monotonic()
    try:
        # HTTPX default transport retries=0, auth=None, no netrc; redirects explicitly off.
        with httpx.Client(timeout=httpx.Timeout(20.0,connect=5.0),verify=True,trust_env=trust_env,
                          follow_redirects=False,event_hooks={'request':[require_no_auth]}) as client:
            request=client.build_request('GET',URL,headers={'Accept':'application/json'})
            require_no_auth(request)
            response=client.send(request,stream=True)
            try:
                return {'status':'http_response','http_status':response.status_code,
                        'elapsed_seconds':time.monotonic()-start,'trust_env':trust_env,
                        'authorization_sent':False,'certificate_verified':True,
                        'interpretation':'Unauthenticated API reached, not a valid-Key/model/billing test.' if response.status_code==401 else 'HTTP response reached; no credentials/model inference.'}
            finally:response.close()
    except Exception as exc:
        chain=cause_types(exc)
        return {'status':'failed','elapsed_seconds':time.monotonic()-start,'trust_env':trust_env,
                'causes':chain,'category':classify(chain),'authorization_sent':False}


def curl_get() -> dict:
    args=['/usr/bin/curl','-q','--no-netrc','--silent','--show-error','--retry','0',
          '--connect-timeout','5','--max-time','20','--proto','=https',
          '--output','/dev/null','--write-out',
          '%{http_code} %{time_namelookup} %{time_connect} %{time_appconnect} %{time_starttransfer} %{time_total} %{ssl_verify_result}',URL]
    start=time.monotonic()
    process=subprocess.run(args,env=sanitized_environment(),capture_output=True,text=True,timeout=25)
    # Never save curl stderr (may contain proxy URL/userinfo); preserve only stable exit code/timings.
    fields=process.stdout.strip().split()
    result={'exit_code':process.returncode,'elapsed_seconds':time.monotonic()-start,
            'authorization_sent':False,'curl_config_disabled':True,'netrc_disabled':True,'tls_verification_disabled':False}
    if len(fields)==7:
        result.update(dict(zip(('http_status','dns_seconds','tcp_seconds','tls_seconds','first_byte_seconds','total_seconds','ssl_verify_result'),fields)))
    result['exit_meaning']={0:'HTTP exchange completed; 401 is expected without authentication',
                           5:'Could not resolve proxy',6:'Could not resolve host',7:'TCP connection failed',
                           28:'Operation timed out',35:'TLS handshake error',60:'TLS certificate verification failed'}.get(process.returncode,'Other curl error; no raw stderr saved')
    return result


def mac_proxy() -> dict:
    process=subprocess.run(['/usr/sbin/scutil','--proxy'],capture_output=True,text=True,timeout=5,env=sanitized_environment())
    text=process.stdout
    # Read enabled flags, not PAC URLs or proxy endpoint/user credentials.
    names=('HTTPEnable','HTTPSEnable','SOCKSEnable','ProxyAutoConfigEnable','ProxyAutoDiscoveryEnable')
    return {'exit_code':process.returncode,'enabled_flags':{name: bool(__import__('re').search(r'\b'+name+r'\s*:\s*1\b',text)) for name in names},
            'raw_configuration_saved':False}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    # Process-only: prevent TLS session-key logging; no trust/security settings are weakened.
    os.environ.pop('SSLKEYLOGFILE',None)
    result={'timestamp_utc':datetime.now(timezone.utc).isoformat(),'target':URL,'metadata':metadata(),
            'http_requests':'Only unauthenticated GET /v1/models; no redirects or retries; no SDK.'}
    for name,action in [('mac_proxy',mac_proxy),('dns',dns),('tls_direct',tls_probe),
                        ('python_environment_transport',lambda:python_get(True)),
                        ('python_direct_transport',lambda:python_get(False)),('curl',curl_get)]:
        result[name]=action()
        args.output.parent.mkdir(parents=True,exist_ok=True)
        args.output.write_text(json.dumps(result,indent=2)+'\n')
        print(json.dumps({name:result[name]}),flush=True)


if __name__=='__main__':main()
