"""Spread construction and z-score.

The spread is the cointegrating combination from research:
    spread = price_y - beta * price_x - intercept
Its rolling z-score measures how many standard deviations the spread currently
sits from its recent mean - the core signal for entries and exits.
"""

from __future__ import annotations

import pandas as pd


def compute_spread(
    price_y: pd.Series, price_x: pd.Series, beta: float, intercept: float
) -> pd.Series:
    return price_y - beta * price_x - intercept


def rolling_zscore(spread: pd.Series, lookback: int) -> pd.Series:
    """Rolling z-score using a trailing window. Uses sample std (ddof=1)."""
    mean = spread.rolling(lookback).mean()
    std = spread.rolling(lookback).std(ddof=1)
    return (spread - mean) / std


def latest_zscore(spread: pd.Series, lookback: int) -> float:
    """Z-score of the most recent spread observation against the trailing window.

    Cheaper than computing the full rolling series when only the live value is
    needed. Returns NaN if there is insufficient history.
    """
    if len(spread) < lookback:
        return float("nan")
    window = spread.iloc[-lookback:]
    std = window.std(ddof=1)
    if std == 0 or std != std:
        return float("nan")
    return float((spread.iloc[-1] - window.mean()) / std)
