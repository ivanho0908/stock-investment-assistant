import pytest
from rag import ALLOWED_TICKERS
from rag.retriever import retrieve_stock_records


@pytest.mark.parametrize('ticker',ALLOWED_TICKERS)
def test_exact_ticker_dominates_generic_words(ticker):
    rows=retrieve_stock_records('$'+ticker+' technology banking cloud')
    assert rows[0]['ticker']==ticker and rows[0]['score']>=1000


@pytest.mark.parametrize('query,ticker',[
 ('Microsoft','MSFT'),('MICROSOFT CORPORATION','MSFT'),('Amazon.com Inc','AMZN'),
 ('jpmorgan chase','JPM'),('J.P. Morgan','JPM'),('JP Morgan Chase','JPM'),('Tesla Motors','TSLA'),('Apple Inc','AAPL')])
def test_company_names_and_variants(query,ticker):
    result=retrieve_stock_records(query)
    assert [r['ticker'] for r in result]==[ticker]


def test_multistock_query_uses_frozen_tie_order():
    rows=retrieve_stock_records('Compare Apple and Tesla')
    assert [r['ticker'] for r in rows]==['TSLA','AAPL']
    assert all(r['score']==300 for r in rows)


@pytest.mark.parametrize('query,expected',[
 ('Banking stocks',['JPM']),('Information Technology',['MSFT','AAPL']),
 ('Consumer Discretionary',['AMZN','TSLA']),('cloud',['MSFT','AMZN']),('electric vehicles',['TSLA'])])
def test_business_and_sector_keywords(query,expected):
    assert [r['ticker'] for r in retrieve_stock_records(query)]==expected


@pytest.mark.parametrize('query',['','   ','stocks portfolio investment risk return','NVDA','unicorn origami','MSFTish','!!!'])
def test_empty_generic_unknown_or_substrings_do_not_return_all_records(query):
    assert retrieve_stock_records(query)==[]


def test_hard_filter_and_explicit_ticker_conflict():
    assert retrieve_stock_records('MSFT banking',tickers=['JPM'])==[]
    assert [r['ticker'] for r in retrieve_stock_records('MSFT AAPL',tickers=['aapl'])]==['AAPL']
    assert retrieve_stock_records('Microsoft',tickers=['AAPL'])==[]
    assert retrieve_stock_records('Apple',tickers=[])==[]


def test_full_universe_requires_explicit_selection():
    rows=retrieve_stock_records('',tickers=list(ALLOWED_TICKERS),top_k=5)
    assert [r['ticker'] for r in rows]==list(ALLOWED_TICKERS)
    assert all(r['score']==0 and r['matched_keywords']==[] and r['selection_mode']=='explicit_filter_only' for r in rows)


def test_explicit_filter_normalizes_and_deduplicates():
    rows=retrieve_stock_records('',tickers=['aapl',' MSFT ','AAPL'],top_k=5)
    assert [r['ticker'] for r in rows]==['MSFT','AAPL']
    assert retrieve_stock_records('irrelevant origami',tickers=['MSFT'])==[]


@pytest.mark.parametrize('top_k',[0,6,-1,True,1.5,'3',None])
def test_invalid_top_k(top_k):
    with pytest.raises(ValueError):retrieve_stock_records('MSFT',top_k=top_k)


@pytest.mark.parametrize('tickers',[['NVDA'],[''],['MSFT',1],('MSFT',),'MSFT'])
def test_invalid_filters_not_silently_ignored(tickers):
    with pytest.raises((ValueError,TypeError)):retrieve_stock_records('Microsoft',tickers=tickers)


def test_nonstring_query_rejected():
    with pytest.raises(TypeError):retrieve_stock_records(None)


def test_stable_scores_ties_and_independent_copies():
    original=retrieve_stock_records('cloud technology',top_k=5)
    assert original==retrieve_stock_records('CLOUD TECHNOLOGY',top_k=5)
    copy=retrieve_stock_records('cloud technology',top_k=5);copy[0]['historical_statistics']['latest_close']['value']=0
    assert original==retrieve_stock_records('cloud technology',top_k=5)


def test_repeated_overlapping_aliases_do_not_boost_name_score():
    one=retrieve_stock_records('JPMorgan Chase')[0]
    repeated=retrieve_stock_records('JPMorgan Chase JPMorgan Chase & Co JPMorgan Chase')[0]
    assert one['score']==repeated['score']==300


def test_ambiguous_brand_word_is_explicitly_lexical():
    row=retrieve_stock_records('apple pie')[0]
    assert row['ticker']=='AAPL' and 'ambiguous' in row['matching_notes']


def test_top_k_is_a_real_limit_and_contract_is_complete():
    rows=retrieve_stock_records('technology',top_k=1)
    assert len(rows)==1
    required={'record_id','ticker','score','content','source','source_sha256','as_of_date','matched_keywords'}
    assert required<=rows[0].keys()
