"""Pure signal state machine mapping a spread z-score to a desired target state.

Conventions:
  - "Long the spread"  = long Y, short X  (entered when z is very negative;
    the spread is unusually low and expected to rise).
  - "Short the spread" = short Y, long X  (entered when z is very positive;
    the spread is unusually high and expected to fall).

This module is intentionally side-effect free so it can be unit-tested and
reused identically by the backtester and the live engine.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum


class TargetState(str, Enum):
    FLAT = "flat"
    LONG_SPREAD = "long_spread"  # long Y / short X
    SHORT_SPREAD = "short_spread"  # short Y / long X


class SignalAction(str, Enum):
    HOLD = "hold"  # no change to current state
    ENTER_LONG = "enter_long"  # go to LONG_SPREAD
    ENTER_SHORT = "enter_short"  # go to SHORT_SPREAD
    EXIT = "exit"  # close back to FLAT (mean reverted)
    STOP = "stop"  # close back to FLAT (diverged past stop)


@dataclass(frozen=True)
class Thresholds:
    z_entry: float
    z_exit: float
    z_stop: float


def decide(z: float, current: TargetState, t: Thresholds) -> SignalAction:
    """Decide the action given the live z-score and current position state."""
    if math.isnan(z):
        return SignalAction.HOLD

    if current is TargetState.FLAT:
        if z >= t.z_entry:
            return SignalAction.ENTER_SHORT
        if z <= -t.z_entry:
            return SignalAction.ENTER_LONG
        return SignalAction.HOLD

    if current is TargetState.LONG_SPREAD:
        # Entered when z was very negative; profit as z rises toward 0.
        if z <= -t.z_stop:
            return SignalAction.STOP
        if z >= -t.z_exit:
            return SignalAction.EXIT
        return SignalAction.HOLD

    if current is TargetState.SHORT_SPREAD:
        # Entered when z was very positive; profit as z falls toward 0.
        if z >= t.z_stop:
            return SignalAction.STOP
        if z <= t.z_exit:
            return SignalAction.EXIT
        return SignalAction.HOLD

    return SignalAction.HOLD
