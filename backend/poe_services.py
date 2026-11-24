"""Poe-specific parsing for the Baseline and conversational services."""
from decimal import Decimal
import json
from backend.api_client import write_record
from backend.baseline import Baseline,PROMPT,PROMPT_SHA256,resolve_conditions,parse_output
from backend.chat import ChatService
from backend.chat_schemas import ChatModelReply
from backend.schemas import RecommendRequest,RecommendationResult,Portfolio
from backend.settings import VERSION
from backend.poe_parsing import prepare_json


class PoeBaseline(Baseline):
    def recommend(self,request: RecommendRequest):
        conditions=resolve_conditions(request)
        messages=[{'role':'system','content':PROMPT},
                  {'role':'user','content':json.dumps(conditions.model_dump(),sort_keys=True)}]
        record=self.client.complete(messages)
        candidate,parsing=prepare_json(record['raw_response'],Portfolio)
        portfolio,issues=parse_output(candidate,conditions)
        constraint_issues=list(issues)
        if record['finish_reason']!='stop':issues.append(f"Completion finish reason: {record['finish_reason']}")
        if record['refusal']:issues.append('Model refused the request')
        issues+=parsing['format_issues']
        result=RecommendationResult(run_id=record['run_id'],mode=self.client.mode,baseline_version=VERSION,
            model_requested=record['model_requested'],model_returned=record['model_returned'],
            profile_id=request.profile_id,conditions=conditions,raw_response=record['raw_response'],
            recommendation=portfolio,issues=issues,usage=record['usage'],estimated_cost_usd=record['estimated_cost_usd'])
        record.update(prompt_sha256=PROMPT_SHA256,assessment=result.model_dump(),parsing=parsing,
                      constraint_issues=constraint_issues,constraints_valid=portfolio is not None and not constraint_issues)
        write_record(self.client.log_dir,record['run_id'],record)
        return result


class PoeChatService(ChatService):
    def prepare_reply(self, raw: str, conditions: dict | None) -> tuple[str, dict | None]:
        candidate, parsing = prepare_json(raw, ChatModelReply)
        if not (getattr(self.client, 'derives_chat_totals', False) and conditions and parsing['schema_valid']):
            return candidate, parsing
        reply = json.loads(candidate)
        portfolio = reply['portfolio']
        if portfolio is None:
            return candidate, parsing
        budget = Decimal(str(conditions['budget_usd']))
        stocks = portfolio['stocks']
        amounts = [Decimal(str(stock['amount_usd'])) for stock in stocks]
        for stock, amount in zip(stocks, amounts):
            stock['allocation_percentage'] = float(amount * 100 / budget)
        portfolio['remaining_cash'] = float(budget - sum(amounts))
        parsing.update(parsing_policy='poe-live-chat; derive totals from proposed amounts',
                       derived_portfolio_fields=['allocation_percentage', 'remaining_cash'])
        return json.dumps(reply), parsing
