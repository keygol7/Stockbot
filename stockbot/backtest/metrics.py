"""Performance metrics for a backtest equity curve.

P&L here is in dollars (not a return stream on a fixed base), so the Sharpe is
computed on per-bar dollar P&L relative to its own volatility - a standard
proxy for a market-neutral strategy where notional is roughly constant.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from stockbot.backtest.engine import BacktestResult


@dataclass(frozen=True)
class Metrics:
    total_pnl: float
    sharpe: float
    max_drawdown: float
    num_trades: int
    win_rate: float
    avg_trade_pnl: float


def performance_metrics(result: BacktestResult, bars_per_year: int = 252) -> Metrics:
    pnl = result.returns
    total = float(result.equity_curve.iloc[-1]) if len(result.equity_curve) else 0.0

    std = pnl.std(ddof=1)
    sharpe = float(pnl.mean() / std * np.sqrt(bars_per_year)) if std and std == std else 0.0

    curve = result.equity_curve
    running_max = curve.cummax()
    drawdown = (curve - running_max).min()
    max_dd = float(drawdown) if pd.notna(drawdown) else 0.0

    wins = [t for t in result.trades if t.pnl > 0]
    num = len(result.trades)
    win_rate = len(wins) / num if num else 0.0
    avg = float(np.mean([t.pnl for t in result.trades])) if num else 0.0

    return Metrics(
        total_pnl=total,
        sharpe=sharpe,
        max_drawdown=max_dd,
        num_trades=num,
        win_rate=win_rate,
        avg_trade_pnl=avg,
    )
