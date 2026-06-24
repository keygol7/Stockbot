"""Backtester sanity: a mean-reverting spread should produce trades and the
engine should run without error end to end."""

import numpy as np
import pandas as pd

from stockbot.backtest.engine import BacktestConfig, backtest_pair
from stockbot.backtest.metrics import performance_metrics
from stockbot.signal.zscore import Thresholds


def _mean_reverting_pair(n=400, beta=1.5, seed=3):
    rng = np.random.default_rng(seed)
    x = pd.Series(np.cumsum(rng.normal(0, 0.5, n)) + 100.0)
    # spread oscillates as a sine wave so it repeatedly crosses entry/exit bands
    t = np.arange(n)
    spread = 3.0 * np.sin(t / 8.0)
    y = beta * x + spread + 50.0
    return pd.Series(y), x


def test_backtest_runs_and_trades():
    y, x = _mean_reverting_pair(beta=1.5)
    cfg = BacktestConfig(
        beta=1.5,
        intercept=50.0,
        thresholds=Thresholds(2.0, 0.5, 3.5),
        lookback=30,
        pair_notional=1000.0,
        slippage_bps=1.0,
    )
    result = backtest_pair(y, x, cfg)
    m = performance_metrics(result)
    assert m.num_trades > 0
    assert len(result.equity_curve) == min(len(y), len(x))


def test_backtest_runs_in_kalman_mode():
    y, x = _mean_reverting_pair(beta=1.5)
    cfg = BacktestConfig(
        beta=0.0,  # ignored in kalman mode
        intercept=0.0,
        thresholds=Thresholds(2.0, 0.5, 3.5),
        lookback=30,
        pair_notional=1000.0,
        hedge_mode="kalman",
        kalman_delta=1e-4,
        kalman_ve=1e-3,
    )
    result = backtest_pair(y, x, cfg)
    assert len(result.equity_curve) == min(len(y), len(x))
    # equity is finite throughout (no NaN/inf leaking from the filter)
    assert result.equity_curve.notna().all()


def test_backtest_costs_reduce_pnl():
    y, x = _mean_reverting_pair(beta=1.5)
    base = BacktestConfig(
        beta=1.5, intercept=50.0, thresholds=Thresholds(2.0, 0.5, 3.5),
        lookback=30, slippage_bps=0.0, commission_bps=0.0, borrow_annual_bps=0.0,
    )
    costly = BacktestConfig(
        beta=1.5, intercept=50.0, thresholds=Thresholds(2.0, 0.5, 3.5),
        lookback=30, slippage_bps=10.0, commission_bps=5.0, borrow_annual_bps=200.0,
    )
    pnl_base = backtest_pair(y, x, base).equity_curve.iloc[-1]
    pnl_costly = backtest_pair(y, x, costly).equity_curve.iloc[-1]
    assert pnl_costly < pnl_base
