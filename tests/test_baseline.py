import builtins
import json
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
from openai import OpenAI

from backend.api_client import APIClient, ModelError
from backend.baseline import Baseline, PROMPT, parse_output, resolve_conditions
from backend.schemas import RecommendRequest
from backend.settings import MODEL, ROOT, load_parameters


def sdk_for(handler, retries=0):
    return OpenAI(api_key='test-not-a-real-key', max_retries=retries,
                  http_client=httpx.Client(transport=httpx.MockTransport(handler)))


def completion(raw, finish='stop', refusal=None):
    return httpx.Response(200, json={'id':'test','object':'chat.completion','created':0,
        'model':'gpt-4o-test-snapshot', 'system_fingerprint':'fp_test',
        'choices':[{'index':0,'message':{'role':'assistant','content':raw,'refusal':refusal},'finish_reason':finish}],
        'usage':{'prompt_tokens':100,'completion_tokens':50,'total_tokens':150,
                 'prompt_tokens_details':{'cached_tokens':20}}})


def portfolio():
    return {'recommended_stocks':[{'ticker':'MSFT','amount_usd':1000.0,
                                  'allocation_percentage':10.0,'reason':'Test reason'}],
            'remaining_cash_usd':9000.0,'basic_purchase_steps':['Educational steps only.']}


@pytest.mark.parametrize('profile_id',['P1','P2','P3'])
def test_mock_roundtrip_preserves_profiles_and_audit(profile_id,tmp_path):
    client = APIClient(log_dir=tmp_path)
    result = Baseline(client).recommend(RecommendRequest(profile_id=profile_id))
    original = next(p for p in load_parameters()[1]['profiles'] if p['profile_id']==profile_id)
    for field in ('budget_usd','risk_preference','investment_horizon_months','max_single_stock_weight'):
        assert getattr(result.conditions,field)==original[field]
    assert result.issues == []
    assert result.mode=='mock' and result.estimated_cost_usd==0
    record=json.loads((tmp_path/f'{result.run_id}.json').read_text())
    assert record['raw_response']==result.raw_response
    assert record['messages'][0]['content']==PROMPT
    assert record['assessment']['profile_id']==profile_id
    assert record['model_requested']==MODEL
    assert record['usage']['total_tokens']==0
    assert record['timestamp_utc'] and record['prompt_sha256']
    assert (tmp_path/f'{result.run_id}.json').stat().st_mode & 0o777 == 0o600
    client.close()


def test_payload_has_only_conditions_no_data_access(tmp_path):
    captured=[]
    def handler(request):
        captured.append(json.loads(request.content))
        return completion(json.dumps(portfolio()))
    client=APIClient(sdk=sdk_for(handler),log_dir=tmp_path)
    original_read=Path.read_bytes
    def guarded_read(path):
        if path.name not in {'experiment_lock.json','experiment_config.json','profiles.json'}:
            raise AssertionError(f'Unexpected data read: {path}')
        return original_read(path)
    with patch.object(Path,'read_bytes',guarded_read), patch('sqlite3.connect',side_effect=AssertionError('No DB access')):
        result=Baseline(client).recommend(RecommendRequest(profile_id='P1'))
    assert result.issues==[] and len(captured)==1
    payload=captured[0]
    assert payload['model']=='gpt-4o' and payload['temperature']==0
    assert payload['max_completion_tokens']==2000
    assert 'tools' not in payload
    fields=json.loads(payload['messages'][1]['content'])
    assert set(fields)=={'budget_usd','risk_preference','investment_horizon_months','max_single_stock_weight','allowed_tickers'}
    for forbidden in ('rationale','historical_prices','2025','RAG','reflection'):
        assert forbidden not in json.dumps(payload)
    assert client.sdk.max_retries==0
    client.close()


@pytest.mark.parametrize('raw', ['not JSON','```json\n{}\n```','{"remaining_cash_usd":NaN}',
                                  '{"recommended_stocks":[],"recommended_stocks":[]}',
                                  '{"recommended_stocks":[],"remaining_cash_usd":"10000","basic_purchase_steps":["x"]}'])
def test_bad_format_is_preserved_without_retry(raw,tmp_path):
    calls=[]
    def handler(request):
        calls.append(request)
        return completion(raw)
    client=APIClient(sdk=sdk_for(handler),log_dir=tmp_path)
    result=Baseline(client).recommend(RecommendRequest(profile_id='P1'))
    assert result.raw_response==raw and result.recommendation is None and result.issues
    assert len(calls)==1
    client.close()


def test_allocation_issues_never_repaired(tmp_path):
    data=portfolio()
    data['recommended_stocks']=[{'ticker':'UNKNOWN','amount_usd':11000.0,'allocation_percentage':3.0,'reason':'x'},
                                {'ticker':'UNKNOWN','amount_usd':1.0,'allocation_percentage':0.01,'reason':'x'}]
    raw=json.dumps(data)
    client=APIClient(sdk=sdk_for(lambda _:completion(raw)),log_dir=tmp_path)
    result=Baseline(client).recommend(RecommendRequest(profile_id='P1'))
    assert result.raw_response==raw and result.recommendation.recommended_stocks[0].amount_usd==11000
    assert any('cap' in x for x in result.issues)
    assert any('Duplicate' in x for x in result.issues)
    assert any('universe' in x for x in result.issues)
    assert any('percentage' in x for x in result.issues)
    assert any('budget' in x for x in result.issues)
    client.close()


def test_refusal_and_truncation_reported(tmp_path):
    client=APIClient(sdk=sdk_for(lambda _:completion(json.dumps(portfolio()),'length','refused')),log_dir=tmp_path)
    result=Baseline(client).recommend(RecommendRequest(profile_id='P1'))
    assert len(result.issues)==2
    client.close()


def test_live_cost_estimate_with_mock_transport(tmp_path):
    # Injected transport never uses the network; exercises accounting only.
    client=APIClient(mode='live',sdk=sdk_for(lambda _:completion(json.dumps(portfolio()))),log_dir=tmp_path)
    record=client.complete([{'role':'user','content':'test'}])
    assert record['estimated_cost_usd']==pytest.approx((80*2.5+20*1.25+50*10)/1e6)
    assert record['model_returned']=='gpt-4o-test-snapshot'
    client.close()


@pytest.mark.parametrize('failure',['timeout','connection','rate_limit','server','auth'])
def test_network_errors_are_bounded_and_sanitized(failure,tmp_path):
    calls=[]
    def handler(request):
        calls.append(request)
        if failure=='timeout': raise httpx.ReadTimeout('secret must not appear',request=request)
        if failure=='connection': raise httpx.ConnectError('secret must not appear',request=request)
        return httpx.Response({'rate_limit':429,'server':500,'auth':401}[failure],json={'error':{'message':'secret must not appear'}})
    client=APIClient(sdk=sdk_for(handler,retries=2),log_dir=tmp_path)
    with patch('time.sleep'), pytest.raises(ModelError) as exc:
        client.complete([{'role':'user','content':'test'}])
    assert len(calls)==(1 if failure=='auth' else 3)
    assert exc.value.status_code==(504 if failure=='timeout' else 503 if failure=='rate_limit' else 502)
    record=json.loads(next(tmp_path.glob('*.json')).read_text())
    assert record['status']=='error' and record['estimated_cost_usd'] is None
    assert 'secret must not appear' not in json.dumps(record)+str(exc.value)
    client.close()


def test_no_billable_call_without_writable_audit(tmp_path):
    calls=[]
    client=APIClient(sdk=sdk_for(lambda r:calls.append(r)),log_dir=tmp_path)
    with patch('backend.api_client.write_record',side_effect=OSError('disk full')),pytest.raises(OSError):
        client.complete([])
    assert not calls
    client.close()


def test_paid_gate_and_missing_key(monkeypatch):
    monkeypatch.delenv('ALLOW_PAID_API_CALLS',raising=False)
    with pytest.raises(ModelError,match='disabled'): APIClient('live')
    monkeypatch.setenv('ALLOW_PAID_API_CALLS','true')
    monkeypatch.delenv('OPENAI_API_KEY',raising=False)
    with pytest.raises(ModelError,match='not configured'): APIClient('live')


def test_missing_usage_is_unknown_not_free(tmp_path):
    def handler(request):
        response=completion(json.dumps(portfolio()))
        data=response.json(); data.pop('usage')
        return httpx.Response(200,json=data)
    client=APIClient(mode='live',sdk=sdk_for(handler),log_dir=tmp_path)
    assert client.complete([])['estimated_cost_usd'] is None
    client.close()


def test_original_files_preserved():
    manifest=json.loads((ROOT/'reports/original_manifest.json').read_text())
    from localization.integrity import MOVED_ROOT_SCRIPTS, protected_file_state
    for name, digest in manifest.items():
        if name == '.gitignore':
            continue
        state = protected_file_state(name, digest)
        expected = {'byte_identical', 'verified_archived_readme'} if name == 'README.md' else {'byte_identical'}
        if name in MOVED_ROOT_SCRIPTS:
            expected.add('verified_archived_script')
        assert state in expected, name


def test_frozen_b_manifest_matches_implementation():
    from backend.baseline import PROMPT_SHA256
    from backend.settings import TEMPERATURE,MAX_TOKENS,VERSION
    manifest=json.loads((ROOT/'baseline_manifest.json').read_text())
    assert manifest['prompt']==PROMPT and manifest['prompt_sha256']==PROMPT_SHA256
    assert manifest['model']==MODEL and manifest['baseline_version']==VERSION
    assert manifest['temperature']==TEMPERATURE and manifest['max_completion_tokens']==MAX_TOKENS


def test_cost_report_does_not_treat_unknown_cost_as_zero(tmp_path):
    from backend.cost_report import summarize
    for i,row in enumerate([{'mode':'mock','estimated_cost_usd':0},
                            {'mode':'live','estimated_cost_usd':0.001},
                            {'mode':'live','estimated_cost_usd':None}]):
        (tmp_path/f'{i}.json').write_text(json.dumps(row))
    result=summarize(tmp_path)
    assert result['live_runs_with_unknown_cost']==1
    assert result['known_live_estimated_cost_usd']==0.001
    assert result['mock_runs']==1 and result['live_runs']==2
