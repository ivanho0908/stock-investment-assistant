"""Descriptive statistics on the frozen Yahoo-reported OHLC price basis."""
from __future__ import annotations

import math
import numpy as np
import pandas as pd
from scripts.validation import iso_date
from rag import HISTORY_START, CUTOFF


class InsufficientHistoryError(ValueError):
    """The selected observations cannot support the requested measure."""


def historical_window(frame: pd.DataFrame, start: str = HISTORY_START,
                      end: str = CUTOFF) -> pd.DataFrame:
    """Reject leakage/invalid rows; select inclusively without filling or sorting."""
    iso_date(start); iso_date(end)
    if not HISTORY_START <= start <= end <= CUTOFF:
        raise ValueError('Statistics must stay within the frozen historical dates.')
    if not {'date', 'close'} <= set(frame.columns):
        raise ValueError('date and close columns are required.')
    if frame.empty:
        raise InsufficientHistoryError('No historical observations.')
    dates = frame['date'].tolist()
    for day in dates:
        iso_date(day)
        if not HISTORY_START <= day <= CUTOFF:
            raise ValueError('Input contains observations outside allowed history.')
    if dates != sorted(set(dates)):
        raise ValueError('Dates must already be sorted and unique; no repair is performed.')
    if 'ticker' in frame and frame['ticker'].nunique(dropna=False) != 1:
        raise ValueError('Provide one stock at a time.')
    close = frame['close']
    if any(isinstance(v, (bool, np.bool_)) or not isinstance(v, (int, float, np.number))
           or not math.isfinite(float(v)) or v <= 0 for v in close):
        raise ValueError('Closing prices must be finite and positive.')
    result = frame.loc[frame['date'].between(start, end)].copy()
    if result.empty:
        raise InsufficientHistoryError('No observations in requested window.')
    return result


def daily_simple_returns(frame: pd.DataFrame, start: str = HISTORY_START,
                         end: str = CUTOFF) -> pd.Series:
    data = historical_window(frame, start, end)
    if len(data) < 2:
        raise InsufficientHistoryError('Daily returns need at least two closes.')
    prices = data['close'].to_numpy(dtype=float)
    return pd.Series(prices[1:] / prices[:-1] - 1.0,
                     index=data['date'].iloc[1:].tolist(), name='simple_return')


def price_return(frame: pd.DataFrame, start: str = HISTORY_START,
                 end: str = CUTOFF) -> dict:
    data = historical_window(frame, start, end)
    if len(data) < 2:
        raise InsufficientHistoryError('Price return needs two distinct trading dates.')
    return {'value': float(data['close'].iloc[-1] / data['close'].iloc[0] - 1.0),
            'requested_start_date': start, 'requested_end_date': end,
            'actual_start_date': str(data['date'].iloc[0]), 'actual_end_date': str(data['date'].iloc[-1]),
            'start_close': float(data['close'].iloc[0]), 'end_close': float(data['close'].iloc[-1]),
            'price_observations': len(data), 'unit': 'fraction'}


def annualized_volatility(frame: pd.DataFrame, start: str = HISTORY_START,
                          end: str = CUTOFF) -> dict:
    data = historical_window(frame, start, end)
    returns = daily_simple_returns(data, start, end)
    if len(returns) < 2:
        raise InsufficientHistoryError('Sample volatility needs at least two returns / three closes.')
    return {'value': float(np.std(returns.to_numpy(), ddof=1) * np.sqrt(252)),
            'actual_start_date': str(data['date'].iloc[0]), 'actual_end_date': str(data['date'].iloc[-1]),
            'return_observations': len(returns), 'price_observations': len(data),
            'return_definition': 'close_t / close_previous_session - 1', 'ddof': 1,
            'annualization_sessions': 252, 'unit': 'annualized_fraction'}


def maximum_drawdown(frame: pd.DataFrame, start: str = HISTORY_START,
                     end: str = CUTOFF) -> dict:
    data = historical_window(frame, start, end)
    if len(data) < 2:
        raise InsufficientHistoryError('Drawdown needs at least two closes.')
    prices = data['close'].to_numpy(dtype=float)
    drawdowns = prices / np.maximum.accumulate(prices) - 1
    trough = int(np.argmin(drawdowns))
    peak = int(np.argmax(prices[:trough + 1]))
    return {'value': float(drawdowns[trough]), 'peak_date': str(data['date'].iloc[peak]),
            'trough_date': str(data['date'].iloc[trough]),
            'peak_close': float(prices[peak]), 'trough_close': float(prices[trough]),
            'actual_start_date': str(data['date'].iloc[0]), 'actual_end_date': str(data['date'].iloc[-1]),
            'price_observations': len(data), 'unit': 'fraction',
            'tie_policy': 'earliest minimum drawdown; earliest matching peak at or before trough'}


def trading_range(frame: pd.DataFrame, start: str = HISTORY_START,
                  end: str = CUTOFF) -> dict:
    data = historical_window(frame, start, end)
    if not {'low', 'high'} <= set(data.columns):
        raise ValueError('low and high columns are required for the OHLC range.')
    for column in ['low', 'high']:
        if any(isinstance(v, (bool, np.bool_)) or not isinstance(v, (int, float, np.number))
               or not math.isfinite(float(v)) or v <= 0 for v in data[column]):
            raise ValueError('High/Low must be finite positive prices.')
    if (data['low'] > data['high']).any():
        raise ValueError('Low exceeds High.')
    low_pos = int(np.argmin(data['low'].to_numpy()))
    high_pos = int(np.argmax(data['high'].to_numpy()))
    return {'lowest_daily_low': float(data['low'].iloc[low_pos]),
            'highest_daily_high': float(data['high'].iloc[high_pos]),
            'low_date': str(data['date'].iloc[low_pos]), 'high_date': str(data['date'].iloc[high_pos]),
            'actual_start_date': str(data['date'].iloc[0]), 'actual_end_date': str(data['date'].iloc[-1]),
            'price_observations': len(data), 'unit': 'USD', 'basis': 'daily Low and High, not closes'}


def summarize_stock(frame: pd.DataFrame) -> dict:
    data = historical_window(frame)
    returns = {}
    for label, years in [('one_year', 1), ('three_year', 3), ('full_window', None)]:
        boundary = HISTORY_START if years is None else (
            pd.Timestamp(CUTOFF) - pd.DateOffset(years=years)).strftime('%Y-%m-%d')
        try:
            returns[label] = {'status': 'ok', **price_return(data, boundary, CUTOFF)}
        except InsufficientHistoryError as exc:
            returns[label] = {'status': 'insufficient', 'value': None,
                              'requested_start_date': boundary, 'requested_end_date': CUTOFF,
                              'reason': str(exc)}
    return {'latest_close': {'date': str(data['date'].iloc[-1]), 'value': float(data['close'].iloc[-1]), 'unit': 'USD'},
            'price_returns': returns, 'annualized_volatility': annualized_volatility(data),
            'maximum_drawdown': maximum_drawdown(data), 'trading_range': trading_range(data)}
