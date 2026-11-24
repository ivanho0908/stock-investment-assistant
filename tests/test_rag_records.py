import hashlib,json,math,re
from pathlib import Path
from unittest.mock import patch
import pytest
from rag import ALLOWED_TICKERS,CUTOFF
from rag.prepare_records import build_records,serialize_records,write_records,RECORDS_PATH
from rag.retriever import load_stock_records
from scripts.database import query_prices
from scripts.validation import ROOT


@pytest.fixture(scope='module')
def document():return build_records()


def test_exact_five_records_and_stable_ids(document):
    records=document['records']
    assert len(records)==5 and [r['ticker'] for r in records]==list(ALLOWED_TICKERS)
    assert len({r['record_id'] for r in records})==5
    assert all(r['record_id'].endswith(':'+r['ticker']+':'+CUTOFF) for r in records)


def test_repeated_build_is_identical_to_generated_artifact(document):
    assert serialize_records(document)==serialize_records(build_records())==RECORDS_PATH.read_bytes()


def test_provenance_methodology_and_observation_counts(document):
    source_hash=hashlib.sha256((ROOT/'historical_prices.csv').read_bytes()).hexdigest()
    for row in document['records']:
        assert row['source_sha256']==source_hash and row['source_file']=='historical_prices.csv'
        assert row['source']=='Yahoo Finance via yfinance' and row['as_of_date']==CUTOFF
        assert row['historical_window']['observations']==1258
        assert row['historical_window']['actual_start_date']=='2020-01-02'
        assert row['historical_window']['actual_end_date']==CUTOFF
        assert row['historical_statistics']['annualized_volatility']['return_observations']==1257
        assert row['methodology'] and row['price_basis'] and row['limitations']
        assert 'Selection metadata only' in row['historical_description']


@pytest.mark.parametrize('ticker',ALLOWED_TICKERS)
def test_generated_prices_match_original_readonly_sqlite(document,ticker):
    original=query_prices(ticker)
    row=next(r for r in document['records'] if r['ticker']==ticker)
    stats=row['historical_statistics']
    assert stats['latest_close']['value']==original['close'].iloc[-1]
    assert stats['price_returns']['full_window']['value']==pytest.approx(original['close'].iloc[-1]/original['close'].iloc[0]-1)
    assert stats['trading_range']['lowest_daily_low']==original['low'].min()
    assert stats['trading_range']['highest_daily_high']==original['high'].max()


def test_all_numeric_values_finite_and_dates_historical(document):
    def walk(value):
        if isinstance(value,dict):
            for v in value.values():walk(v)
        elif isinstance(value,list):
            for v in value:walk(v)
        elif isinstance(value,float):assert math.isfinite(value)
        elif isinstance(value,str):
            for day in re.findall(r'\b\d{4}-\d{2}-\d{2}\b',value):assert '2020-01-01'<=day<=CUTOFF
    walk(document)


def test_record_generation_has_no_network_or_backend_dependency(document):
    with patch('socket.create_connection',side_effect=AssertionError('Offline only')):
        assert build_records()==document
    for name in ['historical_stats.py','prepare_records.py','retriever.py','evidence_formatter.py']:
        text=(ROOT/'rag'/name).read_text()
        assert not any(word in text for word in ['import openai','import httpx','import requests','load_dotenv','import backend'])


def test_custom_output_and_existing_protected_file_refused(tmp_path):
    target=tmp_path/'records.json'
    result=write_records(target)
    assert result['record_count']==5 and json.loads(target.read_text())['records']
    with pytest.raises(FileExistsError):write_records(target)
    with pytest.raises(FileExistsError):write_records(ROOT/'profiles.json')


def test_generated_record_tampering_rejected(tmp_path,monkeypatch):
    import rag.retriever as retriever
    target=tmp_path/'tampered.json';target.write_text(RECORDS_PATH.read_text().replace('Historical','Altered',1)+' ')
    monkeypatch.setattr(retriever,'RECORDS_PATH',target)
    with pytest.raises(ValueError,match='hash mismatch'):load_stock_records()


def test_injected_future_price_cannot_generate_records(monkeypatch):
    from scripts.validation import read_prices_csv
    data=read_prices_csv(ROOT/'historical_prices.csv');data.loc[0,'date']='2025-01-02'
    monkeypatch.setattr('rag.prepare_records.read_prices_csv',lambda path:data)
    with pytest.raises(ValueError,match='outside historical'):build_records()


def test_protected_project_snapshot_or_verified_document_translation():
    before=json.loads((ROOT/'reports/rag_person_a_20261118/protected_before.json').read_text())
    for name,digest in before.items():
        from localization.integrity import protected_hash_matches
        assert protected_hash_matches(name,digest),name


def test_build_results_do_not_share_mutable_taxonomy_or_methodology(document):
    copy=build_records();copy['records'][0]['keywords']['business'].append('invented')
    copy['records'][0]['methodology']['return']='changed'
    copy['records'][0]['limitations'].clear()
    assert build_records()==document
