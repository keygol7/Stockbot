"""Cointegration math on synthetic data with a known hedge ratio."""

import numpy as np
import pandas as pd
import pytest

from stockbot.research.cointegration import engle_granger_test
from stockbot.research.halflife import half_life

statsmodels = pytest.importorskip("statsmodels")


def _synthetic_cointegrated(n=500, beta=2.0, seed=0):
    rng = np.random.default_rng(seed)
    x = pd.Series(np.cumsum(rng.normal(0, 1, n)) + 100, name="x")
    # y = beta*x + stationary noise  => y and x are cointegrated with ratio beta
    noise = pd.Series(rng.normal(0, 1, n)).rolling(1).mean()
    y = beta * x + 5 + noise
    y.name = "y"
    return y, x


def test_detects_cointegration_and_recovers_beta():
    y, x = _synthetic_cointegrated(beta=2.0)
    res = engle_granger_test(y, x, "Y", "X")
    assert res.is_cointegrated
    assert res.coint_pvalue < 0.05
    assert res.beta == pytest.approx(2.0, abs=0.1)


def test_independent_random_walks_not_cointegrated():
    rng = np.random.default_rng(1)
    y = pd.Series(np.cumsum(rng.normal(0, 1, 500)))
    x = pd.Series(np.cumsum(rng.normal(0, 1, 500)))
    res = engle_granger_test(y, x)
    assert not res.is_cointegrated


def test_half_life_finite_for_mean_reverting_spread():
    y, x = _synthetic_cointegrated(beta=2.0)
    res = engle_granger_test(y, x)
    hl = half_life(res.spread)
    assert math_isfinite(hl) and hl > 0


def math_isfinite(v: float) -> bool:
    return v == v and v not in (float("inf"), float("-inf"))
