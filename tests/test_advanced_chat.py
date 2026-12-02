import json
from uuid import uuid4

from backend.chat import ChatService
from backend.chat_schemas import ChatRequest
from backend.conversations import ConversationStore


class LiveFixture:
    mode = 'live'

    def __init__(self, log_dir, drafts):
        self.log_dir = log_dir
        self.drafts = iter(drafts)
        self.requests = []

    def complete(self, messages, **kwargs):
        self.requests.append(messages)
        return {
            'run_id': str(uuid4()), 'raw_response': next(self.drafts), 'usage': None,
            'estimated_cost_usd': None, 'finish_reason': 'stop', 'refusal': None,
        }


def reply(text):
    return json.dumps({'assistant_message': text, 'portfolio': None})


def send(service, session, message='What is stock diversification?'):
    return service.send(ChatRequest(
        session_id=session['session_id'], request_id=str(uuid4()), message=message,
    ))


def test_advanced_reviews_and_corrects_before_saving(tmp_path, monkeypatch):
    monkeypatch.delenv('MONGODB_URI', raising=False)
    client = LiveFixture(tmp_path, [
        'invalid draft', reply('Here is the answer:'), reply('Diversification spreads risk across investments.'),
    ])
    store = ConversationStore(tmp_path / 'sessions')
    session = store.create('P1', 'advanced')
    result = send(ChatService(client, store), session)
    assert result['validation']['status'] == 'passed'
    assert result['assistant_message'] == 'Diversification spreads risk across investments.'
    assert len(result['validation']['attempt_run_ids']) == len(client.requests) == 3
    assert len(store.get(session['session_id'])['messages']) == 2
    correction = json.loads(client.requests[-1][-1]['content'])
    assert correction['validation_issues'] == ['The reply ends with an introduction and omits the promised details.']


def test_advanced_withholds_unvalidated_reply_and_baseline_stays_one_pass(tmp_path, monkeypatch):
    monkeypatch.delenv('MONGODB_URI', raising=False)
    draft = reply('Here is the chart:')
    store = ConversationStore(tmp_path / 'sessions')
    advanced = LiveFixture(tmp_path, [draft] * 3)
    result = send(ChatService(advanced, store), store.create('P1', 'advanced'))
    assert result['validation']['status'] == 'withheld'
    assert 'couldn’t validate' in result['assistant_message']
    assert result['portfolio'] is None

    baseline = LiveFixture(tmp_path, [draft])
    result = send(ChatService(baseline, store), store.create('P1', 'baseline'))
    assert len(baseline.requests) == 1
    assert 'validation' not in result
    assert result['assistant_message'] == 'Here is the chart:'


def test_advanced_plan_dispatches_only_supported_lookup(tmp_path, monkeypatch):
    client = LiveFixture(tmp_path, [json.dumps({
        'operation': 'daily_close', 'ticker': 'AAPL', 'year': None,
        'date': '2024-12-31', 'end_date': None, 'interval': None, 'sessions': None,
    })])
    client.plans_historical_analysis = True

    def lookup(question, history):
        assert question == 'AAPL closing price on 2024-12-31'
        return 'AAPL closed at $250.42.', {'source': 'fixture', 'status': 'available'}

    monkeypatch.setattr('backend.advanced_chat.historical_price_reply', lookup)
    store = ConversationStore(tmp_path / 'sessions')
    result = send(ChatService(client, store), store.create('P1', 'advanced'),
                  'What was the last trade in the historical dataset for Apple?')
    assert result['answer_source'] == 'historical_price_lookup'
    assert result['validation']['method'] == 'database_checks'
    assert result['validation']['plan_run_id']
    assert len(client.requests) == 1


def test_weekly_movement_request_and_confirmation_use_same_month():
    from rag.period_analysis import period_request

    question = 'What about weekly avg movement in 2024 feb? tesla'
    expected = ('TSLA', '2024-02-01', '2024-02-29', 'weekly')
    assert period_request(question, []) == expected
    assert period_request('Yes please', [
        {'role': 'user', 'content': question},
        {'role': 'assistant', 'content': 'Let me calculate it.'},
    ]) == expected
    assert period_request('Monthly average volume for Apple from 2024-01-01 to 2024-06-30', []) == (
        'AAPL', '2024-01-01', '2024-06-30', 'monthly',
    )


def test_advanced_sizes_tesla_using_data_and_respects_risk_and_cash(monkeypatch):
    from backend.advanced_allocation import advanced_allocation
    from backend.baseline import resolve_conditions
    from backend.chat import parse_reply
    from backend.schemas import RecommendRequest
    from rag.retriever import load_stock_records

    metrics = {}
    for item in load_stock_records():
        stats = item['historical_statistics']
        metrics[item['ticker']] = {
            'record_id': item['record_id'],
            'volatility': stats['annualized_volatility']['value'],
            'drawdown': stats['maximum_drawdown']['value'],
            'price_return': stats['price_returns']['full_window']['value'],
        }
    evidence = {'status': 'available', 'metrics': metrics, 'cutoff': '2024-12-31'}
    monkeypatch.setattr('backend.advanced_allocation.allocation_context', lambda *args, **kwargs: evidence)
    conditions = resolve_conditions(RecommendRequest(profile_id='P1')).model_dump()
    question = 'Can you suggest a porfolio to invest and how can I allocate if I have 10000USD'
    text, _, portfolio = advanced_allocation(question, conditions, None, None)
    assert not parse_reply(json.dumps({'assistant_message': text, 'portfolio': portfolio}), conditions, None)[1]
    previous = {'stocks': [{'ticker': 'TSLA', 'amount_usd': 400.0}]}
    text, _, revised = advanced_allocation(
        'I would invest in Tesla more. How would you change the portfolio?',
        conditions, previous, 35,
    )
    tesla = next(row for row in revised['stocks'] if row['ticker'] == 'TSLA')
    assert 400 < tesla['amount_usd'] <= 800
    assert revised['remaining_cash'] >= 3500
    assert not parse_reply(json.dumps({'assistant_message': text, 'portfolio': revised}), conditions, 35)[1]


def test_baseline_chat_uses_full_rag_for_portfolio_and_never_calls_report_tools(tmp_path, monkeypatch):
    from unittest.mock import Mock

    retrieval = Mock(return_value={'status': 'available', 'record_ids': ['fixture'], 'evidence': 'stock metrics'})
    monkeypatch.setattr('backend.chat.historical_context', retrieval)
    report = Mock(side_effect=AssertionError('Baseline must not run report tools'))
    for name in ('historical_trend_reply', 'historical_price_reply', 'planned_analysis', 'advanced_allocation'):
        monkeypatch.setattr(f'backend.chat.{name}', report)
    portfolio = {'stocks': [{
        'ticker': 'AAPL', 'amount_usd': 1500.0, 'allocation_percentage': 15.0,
        'investment_reason': 'Lower comparative downside [fixture]', 'key_risks': ['Drawdown risk'],
    }], 'remaining_cash': 8500.0}
    client = LiveFixture(tmp_path, [json.dumps({'assistant_message': 'AAPL and cash.', 'portfolio': portfolio}),
                                    reply('Baseline does not produce charts.')])
    store = ConversationStore(tmp_path / 'sessions')
    session = store.create('P1', 'baseline')
    service = ChatService(client, store)
    output = send(service, session, 'Suggest a portfolio for my budget.')
    assert output['portfolio'] == portfolio
    assert retrieval.call_args.kwargs['full_universe'] is True
    assert 'stock metrics' in client.requests[0][-1]['content']
    assert json.loads(client.requests[0][1]['content'])['portfolio_required']
    assert 'advanced-stock-rag' not in client.requests[0][0]['content']
    response = send(service, session, 'Can you plot Apple’s 2024 stock trend?')
    assert response['current_portfolio'] == portfolio and 'chart' not in response
    report.assert_not_called()
    assert len(client.requests) == 2


def test_tesla_recent_years_survives_chart_ticker_and_range_followups():
    from rag.period_analysis import period_request
    from rag.trend_analysis import historical_trend_reply

    question = 'Can you analyze the tesla recent years performance with indicators and give me a detail analysis'
    expected = ('TSLA', '2023-01-01', '2024-12-31', 'yearly')
    history = [{'role': 'user', 'content': question}]
    assert period_request(question, []) == expected
    for follow_up in ('Can you visulize your analysis?', 'Testla', '2023-2024'):
        history.append({'role': 'assistant', 'content': 'Please clarify the analysis.'})
        assert period_request(follow_up, history) == expected
        history.append({'role': 'user', 'content': follow_up})
    chart = {'png_base64': 'fixture', 'alt': 'Tesla performance chart'}
    generated = {'role': 'assistant', 'content': 'Tesla performance',
                 'historical_evidence': {'ticker': 'TSLA', 'interval': 'yearly'}, 'chart': chart}
    assert historical_trend_reply('Can you visulize your analysis?', [generated])[2] == chart


def test_atlas_failure_or_partial_records_never_blocks_advanced_profiles(monkeypatch):
    from backend.advanced_allocation import advanced_allocation
    from backend.baseline import resolve_conditions
    from backend.chat import parse_reply
    from backend.interactive_profiles import STARTING_CONDITIONS
    from backend.schemas import RecommendRequest
    from rag import ALLOWED_TICKERS
    from rag.mongo_store import COLLECTION
    from rag.retriever import load_stock_records

    records = load_stock_records()

    class AtlasCollection:
        def __init__(self, result):
            self.result = result

        def find(self, query, projection):
            assert query == {'ticker': {'$in': list(ALLOWED_TICKERS)}, 'as_of_date': '2024-12-31'}
            if isinstance(self.result, Exception):
                raise self.result
            return self.result

    monkeypatch.setenv('MONGODB_URI', 'fixture')
    for result, expected in ((OSError('unavailable'), 'unavailable'), (records[:2], 'partial'),
                             (records, None)):
        monkeypatch.setattr('rag.mongo_store.database', lambda uri: {COLLECTION: AtlasCollection(result)})
        for profile_id in ('P1', 'P2', 'P3'):
            profile = resolve_conditions(RecommendRequest(profile_id=profile_id))
            conditions = profile.model_copy(update=STARTING_CONDITIONS).model_dump()
            answer, evidence, portfolio = advanced_allocation(
                'Using my selected investor profile, recommend a hypothetical stock portfolio.',
                conditions, None, None,
            )
            assert evidence['status'] == 'available' and len(evidence['record_ids']) == 5
            assert evidence.get('atlas_status') == expected
            assert portfolio is not None
            _, issues = parse_reply(json.dumps({'assistant_message': answer, 'portfolio': portfolio}), conditions, None)
            assert issues == []


def test_portfolio_audit_rechecks_before_saving_verified_allocation(tmp_path, monkeypatch):
    monkeypatch.delenv('MONGODB_URI', raising=False)
    client = LiveFixture(tmp_path, [
        json.dumps({'approved': False, 'findings': ['Check the cash balance.']}),
        json.dumps({'approved': True, 'findings': ['Cash balance reconciles.']}),
    ])
    store = ConversationStore(tmp_path / 'sessions')
    result = send(ChatService(client, store), store.create('P1', 'advanced'),
                  'Recommend a portfolio for my profile.')
    first, second = [json.loads(messages[-1]['content']) for messages in client.requests]
    assert first['draft'] == second['draft']
    assert second['recheck']['prior_findings'] == ['Check the cash balance.']
    assert result['portfolio'] == first['draft']['portfolio']
    assert result['historical_evidence']['allocation_selection']['validation_years'] == [2022, 2023, 2024]
    assert result['validation']['portfolio_review'] == 'approved'
    assert len(result['validation']['attempt_run_ids']) == 3


def test_portfolio_audit_withholds_rejected_allocation(tmp_path, monkeypatch):
    monkeypatch.delenv('MONGODB_URI', raising=False)
    verdict = json.dumps({'approved': False, 'findings': ['Unresolved stock sizing discrepancy.']})
    client = LiveFixture(tmp_path, [verdict, verdict])
    store = ConversationStore(tmp_path / 'sessions')
    output = send(ChatService(client, store), store.create('P2', 'advanced'),
                  'Recommend a portfolio for my profile.')
    assert output['validation']['status'] == 'withheld'
    assert output['validation']['portfolio_review'] == 'rejected'
    assert output['current_portfolio'] is None
    assert 'portfolio_id' not in output


def test_apple_reports_and_chart_work_without_atlas(monkeypatch):
    from rag.period_analysis import period_report
    from rag.trend_analysis import historical_trend_reply

    monkeypatch.delenv('MONGODB_URI', raising=False)
    answer, evidence, chart = historical_trend_reply('Can you analyse 2024 Apple performance', [])
    assert evidence['status'] == 'available'
    assert evidence['observations'] == 252
    assert '34.90%' in answer and 'historical_prices.csv' in answer
    assert chart['png_base64']

    answer, evidence, chart = period_report('AAPL', '2024-01-01', '2024-12-31', 'monthly')
    assert evidence['status'] == 'available'
    assert 'historical_prices.csv' in answer
    assert chart['png_base64']
