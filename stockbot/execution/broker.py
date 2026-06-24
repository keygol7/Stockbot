"""Broker abstraction.

The rest of the bot talks to this interface, never to a vendor SDK directly, so
swapping Alpaca for IBKR later is contained to a single new implementation.
Domain models here are deliberately minimal and broker-agnostic.
"""

from __future__ import annotations

import abc
from dataclasses import dataclass
from datetime import datetime
from enum import Enum


class OrderSide(str, Enum):
    BUY = "buy"
    SELL = "sell"


class OrderStatus(str, Enum):
    NEW = "new"
    PARTIALLY_FILLED = "partially_filled"
    FILLED = "filled"
    CANCELED = "canceled"
    REJECTED = "rejected"
    PENDING = "pending"

    @property
    def is_terminal(self) -> bool:
        return self in (OrderStatus.FILLED, OrderStatus.CANCELED, OrderStatus.REJECTED)


class BrokerError(RuntimeError):
    """Raised for any broker-side failure (network, rejection, auth, etc.)."""


@dataclass(frozen=True)
class Account:
    equity: float
    cash: float
    buying_power: float
    # Day-trades used in the rolling 5-business-day window, as reported by the broker.
    daytrade_count: int
    # True when the broker has flagged the account as a pattern day trader.
    pattern_day_trader: bool


@dataclass(frozen=True)
class Position:
    symbol: str
    qty: float  # signed: positive long, negative short
    avg_entry_price: float
    market_value: float
    unrealized_pl: float


@dataclass(frozen=True)
class Order:
    id: str
    client_order_id: str
    symbol: str
    side: OrderSide
    qty: float
    status: OrderStatus
    filled_qty: float
    filled_avg_price: float | None
    submitted_at: datetime | None


class Broker(abc.ABC):
    """Synchronous broker interface. Implementations wrap a vendor SDK.

    `client_order_id` is the idempotency key: submitting twice with the same id
    must not create two orders. The OMS relies on this for safe retries.
    """

    @abc.abstractmethod
    def get_account(self) -> Account: ...

    @abc.abstractmethod
    def get_positions(self) -> list[Position]: ...

    @abc.abstractmethod
    def get_open_orders(self) -> list[Order]: ...

    @abc.abstractmethod
    def submit_market_order(
        self, symbol: str, qty: float, side: OrderSide, client_order_id: str
    ) -> Order: ...

    @abc.abstractmethod
    def submit_limit_order(
        self,
        symbol: str,
        qty: float,
        side: OrderSide,
        limit_price: float,
        client_order_id: str,
    ) -> Order: ...

    @abc.abstractmethod
    def cancel_order(self, order_id: str) -> None: ...

    @abc.abstractmethod
    def cancel_all_orders(self) -> None: ...

    @abc.abstractmethod
    def close_position(self, symbol: str) -> None: ...

    @abc.abstractmethod
    def is_shortable(self, symbol: str) -> bool:
        """Whether the symbol can be sold short / has borrow available."""
        ...
