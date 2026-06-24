"""Bar-by-bar backtester for a single pair.

Deliberately event-driven (not fully vectorized) so it reuses the exact same
`decide` state machine the live engine uses - what you backtest is what trades.
Models the costs that actually erode pairs-trading edge:
  - commission (bps of notional, ~0 on Alpaca but configurable),
  - slippage (bps, applied against you on every fill),
  - short-borrow fee (annualized bps, accrued each bar on the short-leg notional).
T+1 settlement does not change realized P&L for a margin account, so it is not
modeled here; it matters for cash-account capital recycling, which is a live
concern handled by the risk layer, not the backtest.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from stockbot.signal.hedge import HedgeMode, build_signal
from stockbot.signal.zscore import SignalAction, TargetState, Thresholds, decide


@dataclass(frozen=True)
class BacktestConfig:
    beta: float
    intercept: float
    thresholds: Thresholds
    lookback: int = 60
    pair_notional: float = 1000.0
    commission_bps: float = 0.0
    slippage_bps: float = 2.0
    borrow_annual_bps: float = 50.0
    max_hold_bars: int = 0  # 0 = no max-hold exit
    bars_per_year: int = 252
    # Hedge mode: "ols" uses the static beta/intercept above; "kalman" ignores
    # them and re-estimates beta every bar.
    hedge_mode: str = "ols"
    kalman_delta: float = 1e-4
    kalman_ve: float = 1e-3


@dataclass
class Trade:
    entry_idx: int
    exit_idx: int
    state: TargetState
    pnl: float
    reason: str


@dataclass
class BacktestResult:
    equity_curve: pd.Series
    returns: pd.Series
    trades: list[Trade] = field(default_factory=list)
    config: BacktestConfig | None = None


def _slip(price: float, bps: float, buying: bool) -> float:
    """Apply slippage against the trader: pay more when buying, receive less
    when selling."""
    factor = 1 + bps / 10_000 if buying else 1 - bps / 10_000
    return price * factor


def backtest_pair(
    price_y: pd.Series,
    price_x: pd.Series,
    cfg: BacktestConfig,
) -> BacktestResult:
    aligned = pd.concat([price_y, price_x], axis=1, keys=["y", "x"]).dropna()
    py, px = aligned["y"], aligned["x"]
    signal = build_signal(
        py,
        px,
        mode=HedgeMode(cfg.hedge_mode),
        beta=cfg.beta,
        intercept=cfg.intercept,
        lookback=cfg.lookback,
        delta=cfg.kalman_delta,
        ve=cfg.kalman_ve,
    )
    z_series = signal.zscore.to_numpy()
    beta_series = signal.beta.to_numpy()
    warmup = signal.warmup
    n = len(aligned)

    equity = np.zeros(n)  # cumulative realized + mark-to-market P&L
    realized = 0.0
    state = TargetState.FLAT
    qty_y = qty_x = 0
    entry_py = entry_px = 0.0
    entry_idx = 0
    trades: list[Trade] = []

    daily_borrow = cfg.borrow_annual_bps / 10_000 / cfg.bars_per_year

    def open_position(i: int, target: TargetState) -> None:
        nonlocal state, qty_y, qty_x, entry_py, entry_px, entry_idx, realized
        qy = int(cfg.pair_notional // py.iloc[i])
        if qy < 1:
            return
        qx = max(1, round(qy * abs(beta_series[i])))
        y_buy = target is TargetState.LONG_SPREAD
        entry_py = _slip(py.iloc[i], cfg.slippage_bps, buying=y_buy)
        entry_px = _slip(px.iloc[i], cfg.slippage_bps, buying=not y_buy)
        realized -= cfg.commission_bps / 10_000 * (qy * entry_py + qx * entry_px)
        qty_y, qty_x, state, entry_idx = qy, qx, target, i

    def mark(i: int) -> float:
        if state is TargetState.FLAT:
            return 0.0
        sign_y = 1 if state is TargetState.LONG_SPREAD else -1
        pnl_y = sign_y * qty_y * (py.iloc[i] - entry_py)
        pnl_x = -sign_y * qty_x * (px.iloc[i] - entry_px)
        return pnl_y + pnl_x

    def close_position(i: int, reason: str) -> None:
        nonlocal state, realized, qty_y, qty_x
        pnl = mark(i)
        # exit slippage + commission
        sign_y = 1 if state is TargetState.LONG_SPREAD else -1
        exit_py = _slip(py.iloc[i], cfg.slippage_bps, buying=sign_y < 0)
        exit_px = _slip(px.iloc[i], cfg.slippage_bps, buying=sign_y > 0)
        cost = cfg.commission_bps / 10_000 * (qty_y * exit_py + qty_x * exit_px)
        realized += pnl - cost
        trades.append(Trade(entry_idx, i, state, pnl - cost, reason))
        state, qty_y, qty_x = TargetState.FLAT, 0, 0

    for i in range(n):
        if i < warmup:
            equity[i] = realized
            continue

        # accrue borrow cost on the short leg's notional each bar
        if state is TargetState.LONG_SPREAD:
            realized -= daily_borrow * qty_x * px.iloc[i]
        elif state is TargetState.SHORT_SPREAD:
            realized -= daily_borrow * qty_y * py.iloc[i]

        z = z_series[i]
        action = decide(z, state, cfg.thresholds)

        if action in (SignalAction.EXIT, SignalAction.STOP):
            close_position(i, action.value)
        elif action is SignalAction.ENTER_LONG:
            open_position(i, TargetState.LONG_SPREAD)
        elif action is SignalAction.ENTER_SHORT:
            open_position(i, TargetState.SHORT_SPREAD)
        elif (
            cfg.max_hold_bars
            and state is not TargetState.FLAT
            and i - entry_idx >= cfg.max_hold_bars
        ):
            close_position(i, "max_hold")

        equity[i] = realized + mark(i)

    equity_curve = pd.Series(equity, index=aligned.index, name="equity")
    returns = equity_curve.diff().fillna(0.0)
    return BacktestResult(
        equity_curve=equity_curve, returns=returns, trades=trades, config=cfg
    )
