"""Order management: translate a pair entry/exit into broker orders.

Every order carries a deterministic client_order_id so a retry after a timeout
can never double-submit. Entries place both legs; exits flatten both legs via
the broker's close-position call (simplest correct way to go flat).
"""

from __future__ import annotations

import hashlib

from stockbot.execution.broker import Broker, OrderSide
from stockbot.monitoring import get_logger
from stockbot.signal.zscore import TargetState

log = get_logger(__name__)


def _client_order_id(pair_key: str, symbol: str, action: str, stamp: str) -> str:
    """Deterministic, broker-safe (<=48 char) idempotency key."""
    raw = f"{pair_key}|{symbol}|{action}|{stamp}"
    digest = hashlib.sha1(raw.encode()).hexdigest()[:16]
    return f"sb-{symbol}-{action}-{digest}"


class OMS:
    def __init__(self, broker: Broker) -> None:
        self._broker = broker

    def enter_pair(
        self,
        pair_key: str,
        symbol_y: str,
        symbol_x: str,
        qty_y: int,
        qty_x: int,
        target: TargetState,
        stamp: str,
    ) -> None:
        """Open both legs. LONG_SPREAD = buy Y / sell X; SHORT_SPREAD = reverse."""
        if target is TargetState.LONG_SPREAD:
            side_y, side_x = OrderSide.BUY, OrderSide.SELL
        else:
            side_y, side_x = OrderSide.SELL, OrderSide.BUY

        self._broker.submit_market_order(
            symbol_y, qty_y, side_y, _client_order_id(pair_key, symbol_y, "open", stamp)
        )
        self._broker.submit_market_order(
            symbol_x, qty_x, side_x, _client_order_id(pair_key, symbol_x, "open", stamp)
        )
        log.info(
            "entered_pair", pair=pair_key, target=target.value, qty_y=qty_y, qty_x=qty_x
        )

    def exit_pair(self, pair_key: str, symbol_y: str, symbol_x: str) -> None:
        """Flatten both legs."""
        self._broker.close_position(symbol_y)
        self._broker.close_position(symbol_x)
        log.info("exited_pair", pair=pair_key)
