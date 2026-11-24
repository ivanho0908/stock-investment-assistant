"""Provider selection. No credentials or network access in configuration helpers."""
from __future__ import annotations
import os
from backend.settings import MODEL

OPENROUTER_MODEL='openai/gpt-4o-2024-11-20'
OPENROUTER_URL='https://openrouter.ai/api/v1'
OPENROUTER_PRICING={
    'provider':'openrouter','model':OPENROUTER_MODEL,
    'input_per_million':2.50,'cached_input_per_million':1.25,'output_per_million':10.0,
    'checked_on':'2026-11-18',
    'source':'https://openrouter.ai/api/v1/models/openai/gpt-4o-2024-11-20/endpoints',
}
ROUTING={'only':['openai'],'order':['openai'],'allow_fallbacks':False,'require_parameters':True,
         'max_price':{'prompt':2.50,'completion':10.0}}

POE_MODEL='gpt-4o'
POE_URL='https://api.poe.com/v1'
POE_TRACK='poe-gpt4o-v1'
POE_ACTIVE_TRACK='poe-gpt4o-json-accounting-v2'
POE_LIMITATIONS=[
    'Poe documents gpt-4o-2024-11-20 as the backing model; this is not a returned snapshot attestation.',
    'Chat Completions ignores response_format and store; JSON is prompt-guided and validated without repair.',
    'Poe does not expose an upstream routing pin; temperature passing is best effort.',
    'Points and USD are separate accounting units. Public GPT-4o catalog pricing is null; no rate is assumed.',
]


def selected_provider() -> str:
    provider=os.getenv('LLM_PROVIDER','openai').strip().lower()
    if provider not in {'openai','openrouter','poe'}:
        raise ValueError('LLM_PROVIDER must be openai, openrouter or poe; automatic fallback is disabled.')
    return provider


def public_provider_info(provider: str | None = None) -> dict:
    provider=provider or selected_provider()
    if provider not in {'openai','openrouter','poe'}:
        raise ValueError('Unknown provider; no fallback is allowed.')
    if provider=='openai':
        return {'provider':'openai','model':MODEL,'base_url':'https://api.openai.com/v1',
                'sdk_max_retries':0,'automatic_provider_fallback':False}
    if provider=='poe':
        return {'provider':'poe','model':POE_MODEL,'base_url':POE_URL,
                'sdk_max_retries':0,'automatic_provider_fallback':False,
                'experiment_track':POE_ACTIVE_TRACK,'documented_backing_model':'gpt-4o-2024-11-20',
                'credits_verified':False,'api_access_verified':False,
                'json_mode_enforced':False,'store_flag_supported':False,
                'limitations':POE_LIMITATIONS}
    return {'provider':'openrouter','model':OPENROUTER_MODEL,'base_url':OPENROUTER_URL,
            'sdk_max_retries':0,'automatic_provider_fallback':False,'upstream_routing':ROUTING,
            'credit_check_required':True,'credits_verified':False,
            'experiment_track':'openrouter-candidate-v1','max_output_parameter':'max_tokens',
            'limitations':'Separate provider/snapshot track. Upstream pin is requested, not proof of hardware/region identity. OpenRouter retention is governed separately from OpenAI store=False.'}
