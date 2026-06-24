"""In-memory simulated broker.

Fills market orders instantly at a supplied reference price. Used for unit
tests and offline dry-runs of the engine without touching a real broker.
Honors the idempotency contract on client_order_id.
"""

from __future__ import annotations

from datetime import datetime, timezone

from stockbot.execution.broker import (
    Account,
    Broker,
    Order,
    OrderSide,
    OrderStatus,
    Position,
)


class SimBroker(Broker):
    def __init__(self, starting_cash: float = 100_000.0) -> None:
        self._cash = starting_cash
        self._start_equity = starting_cash
        self._positions: dict[str, Position] = {}
        self._orders: dict[str, Order] = {}
        self._by_client_id: dict[str, str] = {}
        self._prices: dict[str, float] = {}
        self._daytrade_count = 0
        self._seq = 0

    # --- test harness helpers ---
    def set_price(self, symbol: str, price: float) -> None:
        self._prices[symbol] = price

    def _ref_price(self, symbol: str) -> float:
        if symbol not in self._prices:
            raise ValueError(f"no reference price set for {symbol}")
        return self._prices[symbol]

    # --- Broker interface ---
    def get_account(self) -> Account:
        mv = sum(p.market_value for p in self._positions.values())
        equity = self._cash + mv
        return Account(
            equity=equity,
            cash=self._cash,
            buying_power=max(self._cash, 0) * 2,
            daytrade_count=self._daytrade_count,
            pattern_day_trader=equity < 25_000,
        )

    def get_positions(self) -> list[Position]:
        return [p for p in self._positions.values() if p.qty != 0]

    def get_open_orders(self) -> list[Order]:
        return [o for o in self._orders.values() if not o.status.is_terminal]

    def submit_market_order(
        self, symbol: str, qty: float, side: OrderSide, client_order_id: str
    ) -> Order:
        # Idempotency: same client_order_id returns the existing order.
        if client_order_id in self._by_client_id:
            return self._orders[self._by_client_id[client_order_id]]

        price = self._ref_price(symbol)
        signed = qty if side is OrderSide.BUY else -qty
        self._apply_fill(symbol, signed, price)

        self._seq += 1
        order = Order(
            id=f"sim-{self._seq}",
            client_order_id=client_order_id,
            symbol=symbol,
            side=side,
            qty=qty,
            status=OrderStatus.FILLED,
            filled_qty=qty,
            filled_avg_price=price,
            submitted_at=datetime.now(timezone.utc),
        )
        self._orders[order.id] = order
        self._by_client_id[client_order_id] = order.id
        return order

    def submit_limit_order(
        self,
        symbol: str,
        qty: float,
        side: OrderSide,
        limit_price: float,
        client_order_id: str,
    ) -> Order:
        # Simplification: treat as marketable at the limit price.
        self.set_price(symbol, limit_price)
        return self.submit_market_order(symbol, qty, side, client_order_id)

    def cancel_order(self, order_id: str) -> None:
        pass  # sim fills are instantaneous; nothing to cancel

    def cancel_all_orders(self) -> None:
        pass

    def close_position(self, symbol: str) -> None:
        pos = self._positions.get(symbol)
        if pos and pos.qty != 0:
            self._apply_fill(symbol, -pos.qty, self._ref_price(symbol))

    def is_shortable(self, symbol: str) -> bool:
        return True

    def _apply_fill(self, symbol: str, signed_qty: float, price: float) -> None:
        self._cash -= signed_qty * price
        existing = self._positions.get(symbol)
        prev_qty = existing.qty if existing else 0.0
        new_qty = prev_qty + signed_qty

        # Detect a same-session round-trip (open then close) as a day trade.
        if prev_qty != 0 and (new_qty == 0 or (prev_qty > 0) != (new_qty > 0)):
            self._daytrade_count += 1

        if new_qty == 0:
            self._positions.pop(symbol, None)
            return
        # Weighted-average entry only when adding to the same direction.
        if existing and (prev_qty > 0) == (signed_qty > 0):
            avg = (existing.avg_entry_price * prev_qty + price * signed_qty) / new_qty
        else:
            avg = price
        self._positions[symbol] = Position(
            symbol=symbol,
            qty=new_qty,
            avg_entry_price=avg,
            market_value=new_qty * price,
            unrealized_pl=(price - avg) * new_qty,
        )
