"""Shared run loop for paper and live trading.

Polls recent bars once per interval, runs one engine tick, sleeps. A polling
loop (not a websocket hot path) is the right design for a multi-day-hold
strategy and keeps the engine trivially restartable.
"""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone

import pandas as pd

from stockbot.config import Settings, TradingMode
from stockbot.data.historical import fetch_bars
from stockbot.engine.live import Engine
from stockbot.execution.factory import make_broker
from stockbot.monitoring import configure_logging, get_logger
from stockbot.research.select_pairs import load_pairs_yaml


def _recent_closes(
    settings: Settings, symbols: list[str], timeframe: str, lookback: int
) -> dict[str, pd.Series]:
    # Pull a generous window so the rolling z-score has enough history.
    span_days = max(10, lookback) * (2 if timeframe == "1Day" else 1)
    end = datetime.now(timezone.utc)
    start = end - timedelta(days=span_days * 2)
    bars = fetch_bars(
        settings, symbols, start, end, timeframe=timeframe, use_cache=False
    )
    return {sym: df["close"] for sym, df in bars.items()}


def run(mode: TradingMode, timeframe: str, interval_seconds: int) -> int:
    settings = get_settings()
    if settings.mode is not mode:
        raise SystemExit(
            f"settings mode is {settings.mode.value}, expected {mode.value}; "
            f"set STOCKBOT_MODE={mode.value}"
        )
    configure_logging(settings.log_level)
    log = get_logger(f"run_{mode.value}")

    if mode is TradingMode.LIVE:
        log.warning(
            "LIVE_TRADING_ENABLED",
            note="real money at risk; limits and kill switch are active",
        )

    pairs = load_pairs_yaml(settings.data_dir / "pairs.yaml")
    if not pairs:
        log.error("no_pairs", hint="run stockbot.scripts.run_research first")
        return 1

    symbols = sorted({s for p in pairs for s in (p.symbol_y, p.symbol_x)})
    broker = make_broker(settings)
    engine = Engine(settings, broker, pairs)
    engine.start()

    log.info("loop_start", interval_s=interval_seconds, pairs=len(pairs))
    try:
        while True:
            closes = _recent_closes(settings, symbols, timeframe, settings.lookback_bars)
            engine.tick(closes)
            time.sleep(interval_seconds)
    except KeyboardInterrupt:
        log.info("loop_stopped")
        return 0
