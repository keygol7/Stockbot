"""Engle-Granger cointegration testing and hedge-ratio estimation.

Two price series are *cointegrated* if a linear combination of them is
stationary (mean-reverting) even though each series alone wanders. That
stationary combination is exactly the spread a pairs strategy trades.

Procedure:
  1. Regress y on x (OLS, with intercept) -> hedge ratio beta and intercept.
  2. Form residual spread = y - beta*x - intercept.
  3. Test the residual for a unit root (ADF). Low p-value => stationary =>
     cointegrated. We also report statsmodels' direct `coint` p-value.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class CointegrationResult:
    symbol_y: str
    symbol_x: str
    beta: float  # hedge ratio: spread = y - beta*x - intercept
    intercept: float
    adf_pvalue: float  # ADF on the spread residual
    coint_pvalue: float  # statsmodels Engle-Granger p-value
    spread: pd.Series

    @property
    def is_cointegrated(self) -> bool:
        return self.coint_pvalue < 0.05


def hedge_ratio(y: pd.Series, x: pd.Series) -> tuple[float, float]:
    """OLS of y on x with intercept. Returns (beta, intercept)."""
    import statsmodels.api as sm

    x_const = sm.add_constant(x.values)
    model = sm.OLS(y.values, x_const).fit()
    intercept, beta = model.params[0], model.params[1]
    return float(beta), float(intercept)


def engle_granger_test(
    y: pd.Series, x: pd.Series, symbol_y: str = "Y", symbol_x: str = "X"
) -> CointegrationResult:
    """Run the Engle-Granger test on two aligned price series."""
    from statsmodels.tsa.stattools import adfuller, coint

    aligned = pd.concat([y, x], axis=1, keys=["y", "x"]).dropna()
    if len(aligned) < 30:
        raise ValueError("need at least 30 overlapping observations")
    y_a, x_a = aligned["y"], aligned["x"]

    beta, intercept = hedge_ratio(y_a, x_a)
    spread = y_a - beta * x_a - intercept

    adf_p = float(adfuller(spread, autolag="AIC")[1])
    coint_p = float(coint(y_a, x_a)[1])

    return CointegrationResult(
        symbol_y=symbol_y,
        symbol_x=symbol_x,
        beta=beta,
        intercept=intercept,
        adf_pvalue=adf_p,
        coint_pvalue=coint_p,
        spread=spread,
    )


def correlation(y: pd.Series, x: pd.Series) -> float:
    """Pearson correlation of returns (cheap pre-filter before cointegration)."""
    ry, rx = y.pct_change().dropna(), x.pct_change().dropna()
    aligned = pd.concat([ry, rx], axis=1).dropna()
    if len(aligned) < 2:
        return float("nan")
    return float(np.corrcoef(aligned.iloc[:, 0], aligned.iloc[:, 1])[0, 1])
