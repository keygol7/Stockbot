"""Screen candidate pairs and write the tradable set to pairs.yaml.

Pipeline per candidate pair:
  1. Returns-correlation pre-filter (cheap, discards obviously unrelated pairs).
  2. Engle-Granger cointegration test (coint p-value < threshold).
  3. Half-life filter: reject pairs that revert too slowly (capital tied up) or
     implausibly fast (noise / dominated by costs).
Survivors are ranked by cointegration strength and written to pairs.yaml, which
the live engine consumes. Re-run periodically (e.g. weekly) as relationships
drift.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import yaml

from stockbot.monitoring import get_logger
from stockbot.research.cointegration import correlation, engle_granger_test
from stockbot.research.halflife import half_life

log = get_logger(__name__)


@dataclass
class SelectedPair:
    symbol_y: str
    symbol_x: str
    beta: float
    intercept: float
    half_life_bars: float
    coint_pvalue: float
    correlation: float


def screen_pairs(
    prices: pd.DataFrame,
    candidate_pairs: list[tuple[str, str]],
    *,
    min_correlation: float = 0.7,
    max_coint_pvalue: float = 0.05,
    min_half_life: float = 1.0,
    max_half_life: float = 60.0,
) -> list[SelectedPair]:
    """Return cointegrated, sensibly mean-reverting pairs, best first."""
    selected: list[SelectedPair] = []

    for sym_a, sym_b in candidate_pairs:
        if sym_a not in prices.columns or sym_b not in prices.columns:
            continue
        y, x = prices[sym_a], prices[sym_b]

        corr = correlation(y, x)
        if not (corr == corr) or abs(corr) < min_correlation:  # NaN-safe
            continue

        try:
            res = engle_granger_test(y, x, sym_a, sym_b)
        except ValueError as exc:
            log.debug("skip_pair", pair=(sym_a, sym_b), reason=str(exc))
            continue

        if res.coint_pvalue >= max_coint_pvalue:
            continue

        hl = half_life(res.spread)
        if not (min_half_life <= hl <= max_half_life):
            log.debug("reject_half_life", pair=(sym_a, sym_b), half_life=hl)
            continue

        selected.append(
            SelectedPair(
                symbol_y=sym_a,
                symbol_x=sym_b,
                beta=res.beta,
                intercept=res.intercept,
                half_life_bars=hl,
                coint_pvalue=res.coint_pvalue,
                correlation=corr,
            )
        )

    selected.sort(key=lambda p: p.coint_pvalue)
    return selected


def write_pairs_yaml(pairs: list[SelectedPair], path: Path) -> None:
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "pairs": [asdict(p) for p in pairs],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as fh:
        yaml.safe_dump(payload, fh, sort_keys=False)
    log.info("wrote_pairs", path=str(path), count=len(pairs))


def load_pairs_yaml(path: Path) -> list[SelectedPair]:
    with open(path) as fh:
        payload = yaml.safe_load(fh)
    return [SelectedPair(**p) for p in payload.get("pairs", [])]
