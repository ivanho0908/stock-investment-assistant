"""Direct Poe Responses API client for the interactive app."""
from decimal import Decimal
import json
import os
from uuid import uuid4

import httpx
from openai import APIError, APITimeoutError, OpenAI

from backend.api_client import APIClient, ModelError, write_record
from backend.chat_schemas import ChatModelReply, HistoricalAnalysisPlan, PortfolioReview
from backend.poe_client import error_details
from backend.providers import POE_MODEL, POE_URL
from backend.settings import MAX_TOKENS, ROOT, TEMPERATURE, load_parameters


class PoeResponsesClient(APIClient):
    provider = 'poe'
    model = POE_MODEL
    mode = 'live'
    derives_chat_totals = True
    plans_historical_analysis = True

    def __init__(self, log_dir=None):
        key = os.getenv('POE_API_KEY', '').strip()
        if not key or key == 'your-poe-key-here':
            raise ModelError('POE_API_KEY is not configured on the server.', 503)
        self.log_dir = log_dir or ROOT / 'logs'
        self.sdk = OpenAI(
            api_key=key, base_url=POE_URL, max_retries=0,
            http_client=httpx.Client(timeout=httpx.Timeout(20, connect=5), follow_redirects=False),
        )

    def complete(self, messages, *, workflow='baseline', session_id=None):
        run_id = str(uuid4())
        settings = {'model': self.model, 'max_output_tokens': MAX_TOKENS, 'temperature': TEMPERATURE}
        if workflow == 'advanced_chat_plan':
            settings['text'] = {'format': {
                'type': 'json_schema', 'name': 'historical_analysis_plan',
                'schema': HistoricalAnalysisPlan.model_json_schema(), 'strict': True,
            }}
        elif workflow == 'advanced_portfolio_review':
            settings['text'] = {'format': {
                'type': 'json_schema', 'name': 'portfolio_review',
                'schema': PortfolioReview.model_json_schema(), 'strict': True,
            }}
        elif workflow == 'conversational_demo':
            config, _ = load_parameters()
            schema = ChatModelReply.model_json_schema()
            stock_fields = schema['$defs']['ChatStock']['properties']
            stock_fields['ticker']['enum'] = config['tickers']
            context = json.loads(messages[1]['content'])
            conditions = context['conditions']
            if conditions is not None:
                budget = Decimal(str(conditions['budget_usd']))
                cap = Decimal(str(conditions['max_single_stock_weight']))
                stock_fields['amount_usd']['maximum'] = float(budget * cap)
                stock_fields['allocation_percentage']['maximum'] = float(100 * cap)
                if context.get('portfolio_required'):
                    schema['properties']['portfolio'] = {'$ref': '#/$defs/ChatPortfolio'}
                    cash_target = Decimal(str(context.get('cash_target_percentage') or 0))
                    cash = schema['$defs']['ChatPortfolio']['properties']['remaining_cash']
                    cash.update(minimum=float(budget * cash_target / 100), maximum=float(budget))
            settings['text'] = {'format': {
                'type': 'json_schema', 'name': 'investment_chat_reply',
                'schema': schema, 'strict': True,
            }}
        record = {
            'run_id': run_id, 'provider': self.provider, 'mode': self.mode, 'workflow': workflow,
            'session_id': session_id, 'endpoint': '/v1/responses', 'base_url': POE_URL,
            'model_requested': self.model, 'messages': messages, 'generation_settings': settings,
            'status': 'started', 'estimated_cost_usd': None,
        }
        write_record(self.log_dir, run_id, record)
        try:
            instructions = '\n\n'.join(message['content'] for message in messages if message['role'] == 'system')
            conversation = [message for message in messages if message['role'] != 'system']
            response = self.sdk.responses.create(input=conversation, instructions=instructions or None, **settings)
        except APIError as exc:
            record.update(status='error', **error_details(exc))
            write_record(self.log_dir, run_id, record)
            status = 504 if isinstance(exc, APITimeoutError) else 502
            raise ModelError(f'Poe Responses request failed ({type(exc).__name__}). Run: {run_id}', status) from exc

        usage = response.usage.model_dump() if response.usage else None
        if usage:
            usage.update(prompt_tokens=usage.get('input_tokens'),
                         completion_tokens=usage.get('output_tokens'))
        refusal = next((part.refusal for item in response.output or []
                        if item.type == 'message' for part in item.content
                        if part.type == 'refusal'), None)
        finish = 'stop' if response.status == 'completed' else (response.status or 'missing_status')
        record.update(
            status=response.status, response=response.model_dump(), response_id=response.id,
            model_returned=response.model or 'unknown', usage=usage, refusal=refusal,
            finish_reason=finish, raw_response=response.output_text if response.output else '',
        )
        write_record(self.log_dir, run_id, record)
        return record
