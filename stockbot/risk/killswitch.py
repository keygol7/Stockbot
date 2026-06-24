"""Global kill switch.

Trips on max daily loss, peak-to-trough drawdown, or an explicit operational
fault (data staleness, broker disconnect). Once tripped it stays tripped until
manually reset, so a flapping condition cannot resume trading on its own. The
engine checks `is_tripped` every loop and, when tripped, cancels open orders and
(optionally) flattens positions.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from stockbot.config import Settings


@dataclass
class KillSwitchState:
    tripped: bool = False
    reason: str | None = None
    peak_equity: float = field(default=0.0)
    day_start_equity: float = field(default=0.0)


class KillSwitch:
    def __init__(self, settings: Settings) -> None:
        self._s = settings
        self.state = KillSwitchState()

    def start_session(self, equity: float) -> None:
        """Call at the start of each trading day to baseline daily loss."""
        self.state.day_start_equity = equity
        self.state.peak_equity = max(self.state.peak_equity, equity)

    @property
    def is_tripped(self) -> bool:
        return self.state.tripped

    def trip(self, reason: str) -> None:
        if not self.state.tripped:
            self.state.tripped = True
            self.state.reason = reason

    def reset(self) -> None:
        self.state.tripped = False
        self.state.reason = None

    def update_equity(self, equity: float) -> bool:
        """Feed the latest equity. Returns True if this update trips the switch."""
        self.state.peak_equity = max(self.state.peak_equity, equity)

        daily_loss = self.state.day_start_equity - equity
        if self.state.day_start_equity > 0 and daily_loss >= self._s.max_daily_loss:
            self.trip(f"daily loss {daily_loss:.2f} >= {self._s.max_daily_loss:.2f}")
            return True

        if self.state.peak_equity > 0:
            drawdown = (self.state.peak_equity - equity) / self.state.peak_equity
            if drawdown >= self._s.max_drawdown_pct:
                self.trip(
                    f"drawdown {drawdown:.1%} >= {self._s.max_drawdown_pct:.1%}"
                )
                return True

        return False

    def trip_on_fault(self, fault: str) -> None:
        """Operational faults (stale data, disconnect) trip immediately."""
        self.trip(f"operational fault: {fault}")
