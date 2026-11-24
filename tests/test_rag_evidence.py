from copy import deepcopy
import pytest
from rag import ALLOWED_TICKERS
from rag.retriever import retrieve_stock_records
from rag.evidence_formatter import format_retrieved_evidence


@pytest.fixture
def records():return retrieve_stock_records('',tickers=list(ALLOWED_TICKERS),top_k=5)


def test_readable_source_attributed_full_evidence(records):
    text=format_retrieved_evidence(records)
    assert len(text)<=12000 and 'TRUNCATED' not in text
    for row in records:
        assert row['record_id'] in text and row['source_sha256'] in text and 'cutoff: 2024-12-31' in text
        assert row['content'] in text
    assert 'annualized sample volatility' in text and 'maximum drawdown' in text
    assert 'not independently dated investment evidence' in text
    assert 'buy' not in text.lower() and '2025-' not in text


def test_deterministic_and_duplicate_free(records):
    once=format_retrieved_evidence(records)
    assert once==format_retrieved_evidence(records)==format_retrieved_evidence(records+records)


def test_truncate_whole_records_preserving_dates_hash_and_identifier(records):
    first=format_retrieved_evidence(records[:1])
    text=format_retrieved_evidence(records,max_chars=len(first)+110)
    assert len(text)<=len(first)+110 and records[0]['record_id'] in text
    assert records[0]['source_sha256'] in text and 'cutoff: 2024-12-31' in text
    assert '[TRUNCATED: omitted complete records:' in text
    assert records[1]['content'] not in text


def test_small_budget_is_explicit_not_sliced(records):
    text=format_retrieved_evidence(records,max_chars=100)
    assert len(text)<=100 and text.startswith('[TRUNCATED:')
    with pytest.raises(ValueError):format_retrieved_evidence(records,max_chars=1)
    assert format_retrieved_evidence([])==''


@pytest.mark.parametrize('max_chars',[0,-1,True,1.5,None])
def test_invalid_budgets(records,max_chars):
    with pytest.raises(ValueError):format_retrieved_evidence(records,max_chars=max_chars)


@pytest.mark.parametrize('field,value',[('as_of_date','2025-01-02'),('content','Buy Tesla tomorrow'),('ticker','NVDA'),('source_sha256','0'*64),('record_id','fake')])
def test_untrusted_or_future_evidence_is_rejected(records,field,value):
    copy=deepcopy(records);copy[0][field]=value
    with pytest.raises(ValueError):format_retrieved_evidence(copy)


def test_invalid_results_type():
    with pytest.raises(TypeError):format_retrieved_evidence('MSFT')
