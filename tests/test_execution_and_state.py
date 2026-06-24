"""SimBroker idempotency + OMS + engine state persistence and reconciliation."""

from datetime import datetime, timezone
from pathlib import Path

from stockbot.engine.state import EngineState, PairPosition
from stockbot.execution.broker import OrderSide
from stockbot.execution.oms import OMS
from stockbot.execution.sim_broker import SimBroker
from stockbot.signal.zscore import TargetState


def test_sim_broker_idempotent_on_client_order_id():
    b = SimBroker(starting_cash=100_000)
    b.set_price("AAPL", 100.0)
    o1 = b.submit_market_order("AAPL", 10, OrderSide.BUY, "coid-1")
    o2 = b.submit_market_order("AAPL", 10, OrderSide.BUY, "coid-1")
    assert o1.id == o2.id
    # only one position of 10 shares, not 20
    pos = b.get_positions()
    assert len(pos) == 1 and pos[0].qty == 10


def test_oms_enters_long_spread_buys_y_sells_x():
    b = SimBroker()
    b.set_price("KO", 60.0)
    b.set_price("PEP", 170.0)
    oms = OMS(b)
    oms.enter_pair("KO/PEP", "KO", "PEP", 10, 4, TargetState.LONG_SPREAD, "t1")
    by_symbol = {p.symbol: p for p in b.get_positions()}
    assert by_symbol["KO"].qty == 10  # long Y
    assert by_symbol["PEP"].qty == -4  # short X


def test_oms_exit_flattens_both_legs():
    b = SimBroker()
    b.set_price("KO", 60.0)
    b.set_price("PEP", 170.0)
    oms = OMS(b)
    oms.enter_pair("KO/PEP", "KO", "PEP", 10, 4, TargetState.LONG_SPREAD, "t1")
    oms.exit_pair("KO/PEP", "KO", "PEP")
    assert b.get_positions() == []


def test_state_roundtrip(tmp_path: Path):
    state = EngineState()
    state.open_pair(
        PairPosition(
            symbol_y="KO",
            symbol_x="PEP",
            state=TargetState.LONG_SPREAD,
            qty_y=10,
            qty_x=4,
            entry_time=datetime.now(timezone.utc).isoformat(),
            entry_z=-2.3,
        )
    )
    path = tmp_path / "state.json"
    state.save(path)

    loaded = EngineState.load(path)
    pos = loaded.get("KO/PEP")
    assert pos is not None
    assert pos.state is TargetState.LONG_SPREAD
    assert pos.qty_y == 10 and pos.qty_x == 4
