"""Kalman dynamic hedge ratio.

We test the properties that matter for trading, not a synthetic "recover the
exact beta" criterion (slope/intercept are underdetermined when x co-trends):
  1. With an identifiable regressor, beta tracks a step change in the true ratio.
  2. The downstream z-score is ~unit variance (so z_entry/z_exit thresholds work).
  3. A dynamic beta keeps the spread stationary when the relationship drifts,
     whereas a frozen beta would let the spread wander - the whole point.
"""

import numpy as np
import pandas as pd

from stockbot.signal.hedge import HedgeMode, build_signal
from stockbot.signal.kalman import kalman_hedge


def test_kalman_tracks_beta_step_change():
    n = 400
    rng = np.random.default_rng(0)
    x = pd.Series(100 + rng.normal(0, 15, n))  # varies each bar => identifiable
    beta = np.where(np.arange(n) < n // 2, 1.0, 2.0).astype(float)
    y = pd.Series(beta * x.to_numpy() + rng.normal(0, 0.5, n))

    df = kalman_hedge(y, x, delta=1e-3, ve=1e-3)
    assert abs(df["beta"].iloc[190] - 1.0) < 0.1  # before the step
    assert abs(df["beta"].iloc[-1] - 2.0) < 0.1  # after the step


def test_kalman_zscore_is_approximately_unit_variance():
    n = 600
    rng = np.random.default_rng(2)
    x = pd.Series(100 + rng.normal(0, 15, n))
    # stationary AR(1) spread around y = 2x + 50
    s, vals = 0.0, []
    for _ in range(n):
        s = 0.85 * s + rng.normal(0, 1.0)
        vals.append(s)
    y = 2.0 * x + 50 + pd.Series(vals)

    sig = build_signal(y, x, mode=HedgeMode.KALMAN, delta=1e-4, ve=1e-3, lookback=60)
    z = sig.zscore.dropna()
    assert abs(z.std() - 1.0) < 0.3  # rolling standardization => ~unit variance
    assert abs(z.mean()) < 0.3


def test_dynamic_beta_beats_frozen_beta_when_relationship_drifts():
    n = 600
    rng = np.random.default_rng(5)
    x = pd.Series(100 + rng.normal(0, 15, n))
    beta = np.linspace(1.0, 2.5, n)  # relationship drifts
    y = pd.Series(beta * x.to_numpy() + rng.normal(0, 1.0, n))

    # Frozen beta estimated once at the start vs Kalman tracking live.
    b0 = np.polyfit(x.to_numpy()[:60], y.to_numpy()[:60], 1)[0]
    frozen_spread = (y - b0 * x).iloc[300:]
    kalman_spread = kalman_hedge(y, x, delta=1e-3, ve=1e-3)["spread"].iloc[300:]

    # The frozen-beta spread drifts (large range); the dynamic one stays tighter.
    assert kalman_spread.std() < frozen_spread.std()


def test_build_signal_ols_constant_beta():
    n = 200
    rng = np.random.default_rng(0)
    x = pd.Series(100 + rng.normal(0, 10, n))
    y = 2.0 * x + rng.normal(0, 0.5, n)
    sig = build_signal(y, x, mode="ols", beta=2.0, intercept=0.0, lookback=30)
    assert (sig.beta == 2.0).all()
    assert sig.warmup == 30
