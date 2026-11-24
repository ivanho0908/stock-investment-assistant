"""Reusable official SDK client, safe mock transport, bounded retries and local audit."""
from __future__ import annotations

import json
import os
import time
from decimal import Decimal, ROUND_DOWN
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

import httpx
from dotenv import load_dotenv
from openai import APIConnectionError, APIStatusError, APITimeoutError, OpenAI

from backend.budget import BudgetGuard, BudgetError
from backend.settings import MAX_TOKENS, MODEL, ROOT, TEMPERATURE, VERSION

PRICING = {'input_per_million': 2.50, 'cached_input_per_million': 1.25,
           'output_per_million': 10.0, 'checked_on': '2026-11-15',
           'source': 'https://developers.openai.com/api/docs/models/gpt-4o'}


class ModelError(RuntimeError):
    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.status_code = status_code


def mock_completion(request: httpx.Request) -> httpx.Response:
    """Synthetic UI fixture, never an investment experiment result or real model output."""
    body = json.loads(request.content)
    if body['messages'][0]['content'].startswith('CONVERSATIONAL_DEMO_V1'):
        from backend.chat_mock import scripted_reply
        reply = scripted_reply(body['messages'])
        return httpx.Response(200, json={
            'id': 'mock-chat-completion', 'object': 'chat.completion', 'created': 0,
            'model': 'mock-gpt-4o-chat-fixture',
            'choices': [{'index': 0, 'message': {'role': 'assistant', 'content': json.dumps(reply)},
                         'finish_reason': 'stop'}],
            'usage': {'prompt_tokens': 0, 'completion_tokens': 0, 'total_tokens': 0},
        })
    conditions = json.loads(body['messages'][1]['content'])
    budget = Decimal(str(conditions['budget_usd']))
    weight = min(Decimal(str(conditions['max_single_stock_weight'])), Decimal('0.1'))
    amount = (budget * weight).quantize(Decimal('0.01'), rounding=ROUND_DOWN)
    positions = [{'ticker': ticker, 'amount_usd': float(amount),
                  'allocation_percentage': float(amount / budget * 100),
                  'reason': 'Synthetic fixture for UI testing; not a model recommendation.'}
                 for ticker in conditions['allowed_tickers']] if amount > 0 else []
    portfolio = {'recommended_stocks': positions,
                 'remaining_cash_usd': float(budget - amount * len(positions)),
                 'basic_purchase_steps': ['Mock demonstration only. No orders are submitted.',
                                          'A live model response requires explicit paid-call enablement.']}
    return httpx.Response(200, json={
        'id': 'mock-completion', 'object': 'chat.completion', 'created': 0,
        'model': 'mock-gpt-4o-fixture',
        'choices': [{'index': 0, 'message': {'role': 'assistant', 'content': json.dumps(portfolio)},
                     'finish_reason': 'stop'}],
        'usage': {'prompt_tokens': 0, 'completion_tokens': 0, 'total_tokens': 0},
    })


def write_record(directory: Path, run_id: str, record: dict) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    temporary = directory / f'.{run_id}.tmp'
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w') as stream:
        json.dump(record, stream, indent=2, ensure_ascii=False, allow_nan=False)
        stream.write('\n')
    os.replace(temporary, directory / f'{run_id}.json')


class APIClient:
    def __init__(self, mode: str = 'mock', sdk: OpenAI | None = None,
                 log_dir: Path | None = None, *, output_limit: int = MAX_TOKENS,
                 max_retries: int = 2):
        if mode not in ('mock', 'live'):
            raise ValueError('LLM_MODE must be mock or live')
        if not 1 <= output_limit <= MAX_TOKENS or not 0 <= max_retries <= 2:
            raise ValueError('Unsupported output or retry limit')
        self.output_limit = output_limit
        self.mode = mode
        self.log_dir = log_dir or ROOT / 'logs'
        if sdk is not None:
            self.sdk = sdk
        elif mode == 'mock':
            self.sdk = OpenAI(api_key='mock-not-a-secret', max_retries=max_retries, timeout=20,
                              http_client=httpx.Client(transport=httpx.MockTransport(mock_completion)))
        else:
            if os.getenv('ALLOW_PAID_API_CALLS', '').lower() != 'true':
                raise ModelError('Paid calls are disabled. Set ALLOW_PAID_API_CALLS=true only after approval.', 503)
            key = os.getenv('OPENAI_API_KEY', '').strip()
            if not key or key == 'your-api-key-here':
                raise ModelError('OPENAI_API_KEY is not configured on the server.', 503)
            if PRICING['checked_on'] != datetime.now(ZoneInfo('Asia/Shanghai')).date().isoformat():
                raise ModelError('The pricing snapshot must be reverified for today before live calls.', 503)
            self.sdk = OpenAI(api_key=key, base_url='https://api.openai.com/v1',
                              max_retries=max_retries, timeout=httpx.Timeout(20.0, connect=5.0))

        self.budget = BudgetGuard(self.log_dir) if mode == 'live' else None

    @classmethod
    def from_environment(cls) -> 'APIClient':
        load_dotenv(ROOT / '.env', override=False)
        return cls(os.getenv('LLM_MODE', 'mock'))

    def complete(self, messages: list[dict[str, str]], *, workflow: str = 'baseline',
                 session_id: str | None = None) -> dict:
        run_id = str(uuid4())
        record = {'run_id': run_id, 'mode': self.mode, 'workflow': workflow,
                  'baseline_version': VERSION if workflow == 'baseline' else None,
                  'session_id': session_id,
                  'timestamp_utc': datetime.now(timezone.utc).isoformat(),
                  'model_requested': MODEL, 'temperature': TEMPERATURE,
                  'max_completion_tokens': self.output_limit, 'messages': messages,
                  'pricing': PRICING, 'status': 'started', 'usage': None,
                  'estimated_cost_usd': None}
        # Fail before a billable call if audit storage is unavailable.
        if self.budget is not None:
            try:
                record['budget_reservation'] = self.budget.reserve(
                    run_id, messages, self.output_limit, self.sdk.max_retries, PRICING)
            except BudgetError as exc:
                raise ModelError(str(exc), 503) from exc
        try:
            write_record(self.log_dir, run_id, record)
        except OSError:
            if self.budget is not None:
                self.budget.finish(run_id, None, not_sent=True)
            raise
        started = time.monotonic()
        try:
            response = self.sdk.chat.completions.create(
                model=MODEL, messages=messages, temperature=TEMPERATURE,
                max_completion_tokens=self.output_limit, response_format={'type': 'json_object'},
                store=False,
            )
        except (APIConnectionError, APIStatusError) as exc:
            code = 504 if isinstance(exc, APITimeoutError) else 502
            if isinstance(exc, APIStatusError) and exc.status_code == 429:
                code = 503
            record.update(status='error', elapsed_seconds=time.monotonic() - started, error_type=type(exc).__name__,
                          http_status=getattr(exc, 'status_code', None))
            if self.budget is not None:
                self.budget.finish(run_id, None)
            write_record(self.log_dir, run_id, record)
            raise ModelError(f'Model request failed ({type(exc).__name__}). Run: {run_id}', code) from exc
        usage = response.usage.model_dump() if response.usage else None
        cost = None
        if self.mode == 'mock':
            cost = 0.0
        elif usage:
            cached = (usage.get('prompt_tokens_details') or {}).get('cached_tokens') or 0
            cost = ((usage['prompt_tokens'] - cached) * PRICING['input_per_million']
                    + cached * PRICING['cached_input_per_million']
                    + usage['completion_tokens'] * PRICING['output_per_million']) / 1_000_000
        choice = response.choices[0] if response.choices else None
        record.update(status='completed', elapsed_seconds=time.monotonic() - started,
                      response_id=response.id, response=response.model_dump(), usage=usage,
                      model_returned=response.model, system_fingerprint=response.system_fingerprint,
                      raw_response=choice.message.content or '' if choice else '',
                      finish_reason=choice.finish_reason if choice else 'missing_choice',
                      refusal=choice.message.refusal if choice else None,
                      estimated_cost_usd=cost,
                      completed_at_utc=datetime.now(timezone.utc).isoformat())
        if self.budget is not None:
            self.budget.finish(run_id, cost)
        write_record(self.log_dir, run_id, record)
        return record

    def close(self) -> None:
        self.sdk.close()
