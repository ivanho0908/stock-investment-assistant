"""Independent synthetic calculations; no model or external market data."""
import math
import pandas as pd
import pytest
from rag.historical_stats import (InsufficientHistoryError, historical_window,
    daily_simple_returns, price_return, annualized_volatility, maximum_drawdown,
    trading_range, summarize_stock)


@pytest.fixture
def prices():
    return pd.DataFrame({'date':['2020-01-02','2020-01-03','2020-01-06','2020-01-07'],
                         'close':[100.,120.,90.,108.], 'low':[99.,119.,89.,107.],
                         'high':[101.,122.,95.,110.]})


def test_price_return_and_endpoints(prices):
    measure=price_return(prices)
    assert measure['value']==pytest.approx(.08)
    assert measure['actual_start_date']=='2020-01-02' and measure['actual_end_date']=='2020-01-07'
    assert measure['start_close']==100 and measure['end_close']==108


def test_daily_returns_are_simple_not_log(prices):
    values=daily_simple_returns(prices)
    assert values.tolist()==pytest.approx([.2,-.25,.2])
    assert values.index.tolist()==['2020-01-03','2020-01-06','2020-01-07']


def test_sample_std_and_252_convention(prices):
    # Returns [.2,-.25,.2], mean .05, squared deviations total .135.
    measure=annualized_volatility(prices)
    assert measure['value']==pytest.approx(math.sqrt(.135/2)*math.sqrt(252))
    assert measure['ddof']==1 and measure['return_observations']==3 and measure['annualization_sessions']==252


def test_drawdown_uses_running_close_peak(prices):
    measure=maximum_drawdown(prices)
    assert measure['value']==pytest.approx(-.25)
    assert measure['peak_date']=='2020-01-03' and measure['trough_date']=='2020-01-06'


def test_zero_drawdown_and_earliest_ties(prices):
    data=prices.copy();data['close']=[100.,100.,110.,120.]
    result=maximum_drawdown(data)
    assert result['value']==0 and result['peak_date']==result['trough_date']=='2020-01-02'


def test_drawdown_repeated_peak_earliest(prices):
    data=prices.copy();data['close']=[100.,120.,120.,90.]
    result=maximum_drawdown(data)
    assert result['peak_date']=='2020-01-03' and result['trough_date']=='2020-01-07'


def test_low_high_range_is_not_close_range(prices):
    result=trading_range(prices)
    assert result['lowest_daily_low']==89 and result['highest_daily_high']==122
    assert result['low_date']=='2020-01-06' and result['high_date']=='2020-01-03'


def test_calendar_boundary_first_on_after_holiday():
    data=pd.DataFrame({'date':['2023-12-29','2024-01-02','2024-12-31'],
                       'close':[80.,100.,120.],'low':[79.,99.,119.],'high':[81.,101.,121.]})
    result=summarize_stock(data)
    one=result['price_returns']['one_year']
    assert one['requested_start_date']=='2023-12-31' and one['actual_start_date']=='2024-01-02'
    assert one['value']==pytest.approx(.2) and result['price_returns']['full_window']['value']==pytest.approx(.5)


def test_end_on_weekend_uses_last_observed_session(prices):
    value=price_return(prices,'2020-01-01','2020-01-05')
    assert value['actual_end_date']=='2020-01-03' and value['value']==pytest.approx(.2)


@pytest.mark.parametrize('function',[daily_simple_returns,price_return,annualized_volatility,maximum_drawdown])
def test_insufficient_observations_raise(function,prices):
    with pytest.raises(InsufficientHistoryError):function(prices.iloc[:1])


def test_sample_volatility_needs_two_returns(prices):
    with pytest.raises(InsufficientHistoryError):annualized_volatility(prices.iloc[:2])


def test_unavailable_horizons_not_invented(prices):
    result=summarize_stock(prices)
    assert result['price_returns']['one_year']['status']=='insufficient'
    assert result['price_returns']['one_year']['value'] is None


@pytest.mark.parametrize('function',[historical_window,daily_simple_returns,price_return,annualized_volatility,maximum_drawdown,trading_range])
def test_post_cutoff_row_rejected_even_when_selected_window_earlier(function,prices):
    data=prices.copy();data.loc[len(data)]=['2025-01-02',200.,199.,201.]
    with pytest.raises(ValueError,match='outside'):function(data)


@pytest.mark.parametrize('start,end',[('2024-12-31','2025-01-02'),('2019-12-31','2024-12-31'),('2024-01-01','2020-01-01')])
def test_requested_window_cannot_cross_frozen_boundaries(prices,start,end):
    with pytest.raises(ValueError):price_return(prices,start,end)


@pytest.mark.parametrize('value',[float('nan'),float('inf'),0.,-1.,True])
def test_invalid_prices_are_not_repaired(prices,value):
    data=prices.copy();data['close']=data['close'].astype(object);data.loc[0,'close']=value
    with pytest.raises(ValueError):price_return(data)


@pytest.mark.parametrize('kind',['duplicate','unsorted','mixed_ticker','empty','bad_date'])
def test_invalid_input_structure(prices,kind):
    data=prices.copy()
    if kind=='duplicate':data.loc[1,'date']=data.loc[0,'date']
    if kind=='unsorted':data=data.iloc[::-1]
    if kind=='mixed_ticker':data['ticker']=['MSFT','AAPL','MSFT','MSFT']
    if kind=='empty':data=data.iloc[:0]
    if kind=='bad_date':data.loc[0,'date']='2020-02-30'
    with pytest.raises(ValueError):price_return(data)


def test_no_input_mutation(prices):
    original=prices.copy(deep=True);summarize_stock(prices)
    pd.testing.assert_frame_equal(original,prices)


def test_invalid_ohlc_range_rejected(prices):
    prices.loc[0,'low']=200
    with pytest.raises(ValueError):trading_range(prices)
