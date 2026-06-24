"""Alpaca implementation of the Broker interface.

Wraps alpaca-py's TradingClient. Network calls are retried with exponential
backoff; anything that still fails is surfaced as BrokerError so callers handle
one exception type regardless of vendor.

Only imported by the broker factory / run scripts, so the rest of the codebase
(and the test suite) does not require alpaca-py to be installed.
"""

from __future__ import annotations

from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from stockbot.config import Settings
from stockbot.execution.broker import (
    Account,
    Broker,
    BrokerError,
    Order,
    OrderSide,
    OrderStatus,
    Position,
)

try:
    from alpaca.trading.client import TradingClient
    from alpaca.trading.enums import OrderSide as AlpacaSide
    from alpaca.trading.enums import QueryOrderStatus, TimeInForce
    from alpaca.trading.requests import (
        GetOrdersRequest,
        LimitOrderRequest,
        MarketOrderRequest,
    )
except ImportError as exc:  # pragma: no cover - exercised only without the dep
    raise ImportError(
        "alpaca-py is required for AlpacaBroker. Install with `pip install alpaca-py`."
    ) from exc


_STATUS_MAP = {
    "new": OrderStatus.NEW,
    "accepted": OrderStatus.NEW,
    "pending_new": OrderStatus.PENDING,
    "partially_filled": OrderStatus.PARTIALLY_FILLED,
    "filled": OrderStatus.FILLED,
    "canceled": OrderStatus.CANCELED,
    "expired": OrderStatus.CANCELED,
    "rejected": OrderStatus.REJECTED,
}

_retry = retry(
    retry=retry_if_exception_type(ConnectionError),
    stop=stop_after_attempt(5),
    wait=wait_exponential(multiplier=1, min=2, max=16),
    reraise=True,
)


def _to_order(raw) -> Order:
    return Order(
        id=str(raw.id),
        client_order_id=raw.client_order_id,
        symbol=raw.symbol,
        side=OrderSide(raw.side.value),
        qty=float(raw.qty),
        status=_STATUS_MAP.get(raw.status.value, OrderStatus.PENDING),
        filled_qty=float(raw.filled_qty or 0),
        filled_avg_price=float(raw.filled_avg_price) if raw.filled_avg_price else None,
        submitted_at=raw.submitted_at,
    )


class AlpacaBroker(Broker):
    def __init__(self, settings: Settings) -> None:
        self._client = TradingClient(
            api_key=settings.alpaca_api_key.get_secret_value(),
            secret_key=settings.alpaca_api_secret.get_secret_value(),
            paper=not settings.is_live,
        )

    @_retry
    def get_account(self) -> Account:
        try:
            a = self._client.get_account()
        except Exception as exc:  # noqa: BLE001 - normalize vendor errors
            raise BrokerError(f"get_account failed: {exc}") from exc
        return Account(
            equity=float(a.equity),
            cash=float(a.cash),
            buying_power=float(a.buying_power),
            daytrade_count=int(a.daytrade_count),
            pattern_day_trader=bool(a.pattern_day_trader),
        )

    @_retry
    def get_positions(self) -> list[Position]:
        try:
            raw = self._client.get_all_positions()
        except Exception as exc:  # noqa: BLE001
            raise BrokerError(f"get_positions failed: {exc}") from exc
        return [
            Position(
                symbol=p.symbol,
                qty=float(p.qty),
                avg_entry_price=float(p.avg_entry_price),
                market_value=float(p.market_value),
                unrealized_pl=float(p.unrealized_pl),
            )
            for p in raw
        ]

    @_retry
    def get_open_orders(self) -> list[Order]:
        try:
            req = GetOrdersRequest(status=QueryOrderStatus.OPEN)
            raw = self._client.get_orders(filter=req)
        except Exception as exc:  # noqa: BLE001
            raise BrokerError(f"get_open_orders failed: {exc}") from exc
        return [_to_order(o) for o in raw]

    @_retry
    def submit_market_order(
        self, symbol: str, qty: float, side: OrderSide, client_order_id: str
    ) -> Order:
        req = MarketOrderRequest(
            symbol=symbol,
            qty=qty,
            side=AlpacaSide(side.value),
            time_in_force=TimeInForce.DAY,
            client_order_id=client_order_id,
        )
        try:
            return _to_order(self._client.submit_order(order_data=req))
        except Exception as exc:  # noqa: BLE001
            raise BrokerError(f"submit_market_order failed: {exc}") from exc

    @_retry
    def submit_limit_order(
        self,
        symbol: str,
        qty: float,
        side: OrderSide,
        limit_price: float,
        client_order_id: str,
    ) -> Order:
        req = LimitOrderRequest(
            symbol=symbol,
            qty=qty,
            side=AlpacaSide(side.value),
            time_in_force=TimeInForce.DAY,
            limit_price=round(limit_price, 2),
            client_order_id=client_order_id,
        )
        try:
            return _to_order(self._client.submit_order(order_data=req))
        except Exception as exc:  # noqa: BLE001
            raise BrokerError(f"submit_limit_order failed: {exc}") from exc

    @_retry
    def cancel_order(self, order_id: str) -> None:
        try:
            self._client.cancel_order_by_id(order_id)
        except Exception as exc:  # noqa: BLE001
            raise BrokerError(f"cancel_order failed: {exc}") from exc

    @_retry
    def cancel_all_orders(self) -> None:
        try:
            self._client.cancel_orders()
        except Exception as exc:  # noqa: BLE001
            raise BrokerError(f"cancel_all_orders failed: {exc}") from exc

    @_retry
    def close_position(self, symbol: str) -> None:
        try:
            self._client.close_position(symbol)
        except Exception as exc:  # noqa: BLE001
            raise BrokerError(f"close_position failed: {exc}") from exc

    @_retry
    def is_shortable(self, symbol: str) -> bool:
        try:
            asset = self._client.get_asset(symbol)
        except Exception as exc:  # noqa: BLE001
            raise BrokerError(f"is_shortable failed: {exc}") from exc
        return bool(asset.shortable and asset.easy_to_borrow)
