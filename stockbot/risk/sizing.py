"""Position sizing for a pair.

A pair trade holds beta-weighted offsetting legs so it is (approximately) market
neutral: for every 1 share of Y we hold `beta` shares of X on the other side.
We size the Y leg so the Y notional respects the per-pair cap, then derive the X
quantity from the hedge ratio.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class PairSizing:
    qty_y: int
    qty_x: int
    notional_y: float
    notional_x: float

    @property
    def gross_notional(self) -> float:
        return self.notional_y + self.notional_x


def size_pair(
    price_y: float,
    price_x: float,
    beta: float,
    max_pair_notional: float,
) -> PairSizing | None:
    """Return integer share quantities for both legs, or None if even one share
    of Y already exceeds the per-pair notional cap.

    Quantities are whole shares (no fractional) so the math matches what most
    brokers will actually fill for shorts.
    """
    if price_y <= 0 or price_x <= 0:
        return None

    qty_y = int(max_pair_notional // price_y)
    if qty_y < 1:
        return None

    qty_x = max(1, round(qty_y * abs(beta)))

    return PairSizing(
        qty_y=qty_y,
        qty_x=qty_x,
        notional_y=qty_y * price_y,
        notional_x=qty_x * price_x,
    )
