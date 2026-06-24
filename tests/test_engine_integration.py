"""End-to-end: drive the live Engine with the in-memory SimBroker and confirm a
divergent spread opens a pair and a reverted spread closes it."""

from datetime import datetime, timezone

import numpy as np
import pandas as pd
import pytest

from stockbot.config import get_settings
from stockbot.engine.live import Engine
from stockbot.engine.state import EngineState, PairPosition
from stockbot.execution.broker import OrderSide
from stockbot.execution.sim_broker import SimBroker
from stockbot.research.select_pairs import SelectedPair
from stockbot.signal.zscore import TargetState


@pytest.fixture
def small_lookback(monkeypatch):
    monkeypatch.setenv("STOCKBOT_LOOKBACK_BARS", "20")
    monkeypatch.setenv("STOCKBOT_MAX_PAIR_NOTIONAL", "1000")
    monkeypatch.setenv("STOCKBOT_MAX_GROSS_EXPOSURE", "10000")
    get_settings.cache_clear()
    return get_settings()


def _closes(spread_last: float, py_last: float, px_last: float, n=40):
    """Build histories whose spread = y - 1*x sits at `spread_last` on the last
    bar but ~0 over the window, so the z-score is large."""
    rng = np.random.default_rng(0)
    x = pd.Series(np.full(n, px_last) + rng.normal(0, 0.01, n))
    y = x.copy()  # spread ~ 0 historically (beta=1, intercept=0)
    y.iloc[-1] = px_last + spread_last
    return {"AAA": y, "BBB": x}


def test_engine_opens_then_closes_pair(small_lookback):
    settings = small_lookback
    broker = SimBroker(starting_cash=100_000)
    broker.set_price("AAA", 100.0)
    broker.set_price("BBB", 100.0)

    pair = SelectedPair(
        symbol_y="AAA", symbol_x="BBB", beta=1.0, intercept=0.0,
        half_life_bars=5.0, coint_pvalue=0.01, correlation=0.95,
    )
    engine = Engine(settings, broker, [pair])
    engine.start()

    # Spread spikes high on the last bar -> z >> z_entry -> SHORT_SPREAD
    # (short AAA, long BBB). Set the entry execution prices on the sim broker.
    broker.set_price("AAA", 110.0)
    broker.set_price("BBB", 100.0)
    engine.tick(_closes(spread_last=10.0, py_last=110.0, px_last=100.0))

    positions = {p.symbol: p for p in broker.get_positions()}
    assert "AAA" in positions and "BBB" in positions
    assert positions["AAA"].qty < 0  # short the rich leg
    assert positions["BBB"].qty > 0  # long the cheap leg

    # Spread reverts to ~0 -> EXIT -> flat
    broker.set_price("AAA", 100.0)
    broker.set_price("BBB", 100.0)
    engine.tick(_closes(spread_last=0.0, py_last=100.0, px_last=100.0))
    assert broker.get_positions() == []


def test_start_flattens_orphan_pair_not_in_pairs_yaml(settings):
    """Safe reload: a held position whose pair is no longer configured must be
    flattened on startup, not silently abandoned."""
    broker = SimBroker(starting_cash=100_000)
    broker.set_price("ORPHY", 50.0)
    broker.set_price("ORPHX", 50.0)
    # Broker is actually holding both legs of the orphan pair.
    broker.submit_market_order("ORPHY", 10, OrderSide.SELL, "o1")
    broker.submit_market_order("ORPHX", 10, OrderSide.BUY, "o2")

    # Persist engine state that tracks this pair...
    state = EngineState()
    state.open_pair(
        PairPosition(
            symbol_y="ORPHY", symbol_x="ORPHX", state=TargetState.SHORT_SPREAD,
            qty_y=10, qty_x=10,
            entry_time=datetime.now(timezone.utc).isoformat(), entry_z=2.5,
        )
    )
    state.save(settings.data_dir / "engine_state.json")

    # ...but the engine is configured with a DIFFERENT (empty) pair set.
    engine = Engine(settings, broker, pairs=[])
    engine.start()

    assert broker.get_positions() == []  # orphan flattened


def test_cointegration_health_check_flags_broken_pair(settings):
    engine = Engine(settings, SimBroker(), pairs=[])
    rng = np.random.default_rng(0)
    n = 250

    # Cointegrated: y tracks x with stationary noise -> healthy.
    x = pd.Series(np.cumsum(rng.normal(0, 1, n)) + 100)
    y_coint = x + rng.normal(0, 1, n)
    assert engine._cointegration_broke(y_coint, x) is False

    # Independent random walks -> not cointegrated -> broken.
    y_indep = pd.Series(np.cumsum(rng.normal(0, 1, n)) + 100)
    assert engine._cointegration_broke(y_indep, x) is True
