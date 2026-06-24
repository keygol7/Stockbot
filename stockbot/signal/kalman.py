"""Dynamic hedge-ratio estimation via a Kalman filter.

State-space model (after Chan, *Algorithmic Trading*):
    state   beta_t = [slope_t, intercept_t]   (the hedge ratio, time-varying)
    transition  beta_t = beta_{t-1} + w_t,   w_t ~ N(0, Vw)
    observation y_t = [x_t, 1] . beta_t + v_t, v_t ~ N(0, Ve)

Each bar the filter predicts beta forward, then corrects it by the observed
pricing error. The forecast error `e_t` is the (de-trended) spread; the trading
z-score is computed downstream by rolling-standardizing this spread, exactly as
in OLS mode, so the same z-entry/exit/stop thresholds apply to both modes.

Tuning (what actually controls adaptation speed is the RATIO delta/ve):
  delta -> process noise via Vw = delta/(1-delta). Larger delta lets beta move
           faster (adapts to regime change, but chases noise). 1e-5..1e-2.
  ve    -> observation noise. Larger ve smooths beta and slows adaptation.
We scale the observation noise by the regressor energy (xx') so that delta/ve
behaves consistently regardless of the pair's absolute price level - otherwise
the gain saturates and delta would have no visible effect on high-priced names.

We seed beta with an OLS fit over the first `warmup` bars so the filter starts
near the right ratio and only has to track drift, which makes it robust even on
the shorter windows the live loop replays each tick.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

DEFAULT_WARMUP = 30


def kalman_hedge(
    price_y: pd.Series,
    price_x: pd.Series,
    delta: float = 1e-4,
    ve: float = 1e-3,
    warmup: int = DEFAULT_WARMUP,
) -> pd.DataFrame:
    """Run the filter over aligned price series.

    Returns a DataFrame indexed like the inputs with columns:
      beta, intercept  - the live hedge ratio at each bar,
      spread           - forecast error e_t (the dynamic cointegrating residual,
                         rolling-standardized downstream into the z-score),
      variance         - innovation variance Q_t (diagnostic).
    """
    aligned = pd.concat([price_y, price_x], axis=1, keys=["y", "x"]).dropna()
    y = aligned["y"].to_numpy(dtype=float)
    x_obs = np.column_stack([aligned["x"].to_numpy(dtype=float), np.ones(len(aligned))])
    n = len(aligned)

    betas = np.zeros((n, 2))
    spread = np.zeros(n)
    variance = np.zeros(n)

    # Seed beta from an OLS fit over the warmup window (fall back to all data).
    w = min(max(warmup, 2), n)
    slope, intercept = np.polyfit(aligned["x"].to_numpy()[:w], y[:w], 1)
    beta = np.array([slope, intercept], dtype=float)

    vw = delta / (1.0 - delta)
    Vw = vw * np.eye(2)
    P = np.zeros((2, 2))  # tight prior: we trust the OLS seed

    for t in range(n):
        xt = x_obs[t]
        R = P + Vw
        e = y[t] - xt @ beta
        # Observation noise scaled by regressor energy -> delta/ve is price-robust.
        ve_eff = ve * float(xt @ xt)
        Q = float(xt @ R @ xt + ve_eff)
        K = (R @ xt) / Q  # Kalman gain (2-vector)
        beta = beta + K * e
        P = R - np.outer(K, xt) @ R

        betas[t] = beta
        spread[t] = e
        variance[t] = Q

    return pd.DataFrame(
        {
            "beta": betas[:, 0],
            "intercept": betas[:, 1],
            "spread": spread,
            "variance": variance,
        },
        index=aligned.index,
    )
