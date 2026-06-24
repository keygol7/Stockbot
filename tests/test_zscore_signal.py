"""Tests for the pure signal state machine."""

import math

from stockbot.signal.zscore import SignalAction, TargetState, Thresholds, decide

T = Thresholds(z_entry=2.0, z_exit=0.5, z_stop=3.5)


def test_flat_enters_short_when_spread_high():
    assert decide(2.5, TargetState.FLAT, T) is SignalAction.ENTER_SHORT


def test_flat_enters_long_when_spread_low():
    assert decide(-2.5, TargetState.FLAT, T) is SignalAction.ENTER_LONG


def test_flat_holds_inside_band():
    assert decide(1.0, TargetState.FLAT, T) is SignalAction.HOLD
    assert decide(-1.0, TargetState.FLAT, T) is SignalAction.HOLD


def test_long_spread_exits_on_reversion():
    # entered when very negative; exit once z climbs back near zero
    assert decide(-0.4, TargetState.LONG_SPREAD, T) is SignalAction.EXIT


def test_long_spread_stops_on_further_divergence():
    assert decide(-4.0, TargetState.LONG_SPREAD, T) is SignalAction.STOP


def test_long_spread_holds_in_between():
    assert decide(-1.5, TargetState.LONG_SPREAD, T) is SignalAction.HOLD


def test_short_spread_exits_on_reversion():
    assert decide(0.4, TargetState.SHORT_SPREAD, T) is SignalAction.EXIT


def test_short_spread_stops_on_further_divergence():
    assert decide(4.0, TargetState.SHORT_SPREAD, T) is SignalAction.STOP


def test_nan_zscore_holds():
    assert decide(math.nan, TargetState.FLAT, T) is SignalAction.HOLD
    assert decide(math.nan, TargetState.LONG_SPREAD, T) is SignalAction.HOLD
