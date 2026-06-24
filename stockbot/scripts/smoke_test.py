"""Phase 1 smoke test: connect to Alpaca (paper), fetch the account, place a
tiny limit order far from the market, then cancel it. Proves the credential,
network, and order path end-to-end without risking a fill.

Run: python -m stockbot.scripts.smoke_test
"""

from __future__ import annotations

import uuid

from stockbot.config import get_settings
from stockbot.execution import OrderSide
from stockbot.execution.factory import make_broker
from stockbot.monitoring import configure_logging, get_logger


def main() -> int:
    settings = get_settings()
    configure_logging(settings.log_level)
    log = get_logger("smoke_test")

    if settings.is_live:
        log.error("refusing_to_smoke_test_in_live_mode")
        return 1

    broker = make_broker(settings)

    account = broker.get_account()
    log.info(
        "account",
        equity=account.equity,
        cash=account.cash,
        daytrade_count=account.daytrade_count,
        pdt=account.pattern_day_trader,
    )

    # Buy 1 share of SPY at a price well below market => will rest, not fill.
    coid = f"smoke-{uuid.uuid4().hex[:12]}"
    order = broker.submit_limit_order(
        symbol="SPY",
        qty=1,
        side=OrderSide.BUY,
        limit_price=1.00,
        client_order_id=coid,
    )
    log.info("placed_order", id=order.id, status=order.status.value)

    broker.cancel_order(order.id)
    log.info("canceled_order", id=order.id)

    log.info("smoke_test_passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
