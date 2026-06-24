"""Unified signal provider: produce a per-bar (zscore, beta) series from either
the static-OLS hedge ratio or the Kalman dynamic hedge ratio.

The engine and backtester both consume `SignalSeries` so the two hedge modes are
fully interchangeable - everything downstream (decision state machine, sizing,
risk, OMS) is identical regardless of how beta was estimated.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

import pandas as pd

from stockbot.signal.kalman import DEFAULT_WARMUP, kalman_hedge
from stockbot.signal.spread import compute_spread, rolling_zscore


class HedgeMode(str, Enum):
    OLS = "ols"
    KALMAN = "kalman"


@dataclass(frozen=True)
class SignalSeries:
    zscore: pd.Series  # NaN during warmup
    beta: pd.Series  # per-bar hedge ratio (constant for OLS)
    warmup: int  # bars to skip before acting


def ols_signal(
    price_y: pd.Series,
    price_x: pd.Series,
    beta: float,
    intercept: float,
    lookback: int,
) -> SignalSeries:
    spread = compute_spread(price_y, price_x, beta, intercept)
    z = rolling_zscore(spread, lookback)
    beta_series = pd.Series(beta, index=spread.index)
    return SignalSeries(zscore=z, beta=beta_series, warmup=lookback)


def kalman_signal(
    price_y: pd.Series,
    price_x: pd.Series,
    delta: float,
    ve: float,
    lookback: int,
    warmup: int = DEFAULT_WARMUP,
) -> SignalSeries:
    df = kalman_hedge(price_y, price_x, delta=delta, ve=ve, warmup=warmup)
    # The Kalman filter supplies the DYNAMIC spread; the z-score is computed by
    # the same rolling standardization as OLS mode so the thresholds transfer.
    z = rolling_zscore(df["spread"], lookback)
    total_warmup = max(lookback, warmup)
    z.iloc[:total_warmup] = float("nan")
    return SignalSeries(zscore=z, beta=df["beta"], warmup=total_warmup)


def build_signal(
    price_y: pd.Series,
    price_x: pd.Series,
    *,
    mode: HedgeMode | str,
    beta: float = 1.0,
    intercept: float = 0.0,
    lookback: int = 60,
    delta: float = 1e-4,
    ve: float = 1e-3,
) -> SignalSeries:
    mode = HedgeMode(mode)
    if mode is HedgeMode.KALMAN:
        return kalman_signal(price_y, price_x, delta=delta, ve=ve, lookback=lookback)
    return ols_signal(price_y, price_x, beta, intercept, lookback)
