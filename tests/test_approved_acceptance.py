"""Safety gates for the owner-approved run; no SDK/network construction here."""
import hashlib
import json
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from backend import approved_acceptance as accepted


def bare_client(used=0, retries=0):
    client=object.__new__(accepted.ApprovedClient)
    client.calls=0
    client.sdk=SimpleNamespace(max_retries=retries)
    client.output_limit=64
    client.approval={'opening_project_charged_or_reserved_usd':0}
    client.budget=SimpleNamespace(status=lambda:{'charged_or_reserved_usd':used})
    return client


def test_round_budget_checked_before_sdk():
    with patch('backend.api_client.APIClient.complete',side_effect=AssertionError('must not call SDK')):
        with pytest.raises(RuntimeError,match='1.20'):
            bare_client(1.20).complete([{'role':'user','content':'test'}])


def test_retry_configuration_rejected_before_sdk():
    with pytest.raises(RuntimeError,match='zero retries'):
        bare_client(retries=1).complete([])


def test_one_completion_per_stage():
    response={'model_returned':'gpt-4o-2024-08-06','usage':{'total_tokens':1},'estimated_cost_usd':.00001}
    client=bare_client()
    with patch('backend.api_client.APIClient.complete',return_value=response) as sdk:
        assert client.complete([])==response
        with pytest.raises(RuntimeError,match='one SDK'):client.complete([])
        assert sdk.call_count==1


@pytest.mark.parametrize('change',[{'model_returned':'other-model'},{'usage':None},{'estimated_cost_usd':None}])
def test_anomalous_response_stops_without_regeneration(change):
    response={'model_returned':'gpt-4o','usage':{'total_tokens':1},'estimated_cost_usd':.00001,**change}
    with patch('backend.api_client.APIClient.complete',return_value=response) as sdk,pytest.raises(RuntimeError):
        bare_client().complete([])
    assert sdk.call_count==1


def test_original_freeze_still_verified():
    freeze=accepted.verify_originals()
    assert freeze['prompt_sha256']==accepted.PROMPT_SHA256
    assert hashlib.sha256((accepted.BASE/'baseline/baseline_prompt.txt').read_bytes()).hexdigest()==accepted.PROMPT_SHA256
