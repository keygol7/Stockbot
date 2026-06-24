"""Broker factory: pick a concrete Broker from settings without callers needing
to know which vendor is active."""

from __future__ import annotations

from stockbot.config import Settings
from stockbot.execution.broker import Broker


def make_broker(settings: Settings) -> Broker:
    """Return a live/paper Alpaca broker. To add IBKR later, branch on a new
    `settings.broker` field and import the relevant implementation here."""
    from stockbot.execution.alpaca_broker import AlpacaBroker

    return AlpacaBroker(settings)
