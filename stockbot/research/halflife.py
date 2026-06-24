"""Half-life of mean reversion for a spread series.

Model the spread as an Ornstein-Uhlenbeck / AR(1) process:
    d(spread_t) = lambda * spread_{t-1} + noise
Regress the change in spread on its lagged level; the slope `lambda` (negative
for a mean-reverting series) gives the half-life:
    half_life = -ln(2) / lambda
Interpreted in bars: how long the spread takes to revert halfway to its mean.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def half_life(spread: pd.Series) -> float:
    """Return the mean-reversion half-life in bars. inf if not mean-reverting."""
    import statsmodels.api as sm

    s = spread.dropna()
    lagged = s.shift(1)
    delta = s - lagged
    df = pd.concat([delta, lagged], axis=1).dropna()
    if len(df) < 10:
        return float("inf")

    y = df.iloc[:, 0].values
    x = sm.add_constant(df.iloc[:, 1].values)
    lam = sm.OLS(y, x).fit().params[1]

    if lam >= 0:  # not mean-reverting
        return float("inf")
    return float(-np.log(2) / lam)
