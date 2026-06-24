"""Live trading engine.

One `tick()` evaluates every configured pair against the latest bars and acts.
For a multi-day-hold daily/hourly strategy this is invoked once per bar (e.g.
shortly before the close) rather than on a microsecond hot path - latency is a
non-issue, which is the whole reason this strategy suits a Denver server.

Control flow each tick:
  1. Refresh account + kill-switch (halt everything if tripped).
  2. For each open pair: re-evaluate z-score; EXIT/STOP or max-hold -> flatten.
  3. For each flat pair: if z crosses entry and risk checks pass -> open.
  4. Persist state.

The broker is always the source of truth; reconcile() rebuilds internal state
from it on startup.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pandas as pd

from stockbot.config import Settings
from stockbot.engine.state import EngineState, PairPosition
from stockbot.execution.broker import Broker
from stockbot.execution.oms import OMS
from stockbot.monitoring import get_logger
from stockbot.monitoring.alerts import send_alert
from stockbot.research.cointegration import engle_granger_test
from stockbot.research.select_pairs import SelectedPair
from stockbot.risk.killswitch import KillSwitch
from stockbot.risk.limits import RiskManager
from stockbot.risk.sizing import size_pair
from stockbot.signal.hedge import build_signal
from stockbot.signal.zscore import SignalAction, TargetState, Thresholds, decide

log = get_logger(__name__)


class Engine:
    def __init__(
        self,
        settings: Settings,
        broker: Broker,
        pairs: list[SelectedPair],
        state: EngineState | None = None,
    ) -> None:
        self._s = settings
        self._broker = broker
        self._pairs = {f"{p.symbol_y}/{p.symbol_x}": p for p in pairs}
        self._oms = OMS(broker)
        self._risk = RiskManager(settings)
        self._kill = KillSwitch(settings)
        self._state = state or EngineState()
        self._thresholds = Thresholds(settings.z_entry, settings.z_exit, settings.z_stop)
        self._state_path = settings.data_dir / "engine_state.json"
        # Pairs whose cointegration broke this session; no re-entry until restart
        # (a fresh pairs.yaml from the weekly research run clears the slate).
        self._retired: set[str] = set()

    # --- lifecycle ---
    def start(self) -> None:
        self._state = EngineState.load(self._state_path)
        self.reconcile()
        self._flatten_orphans()
        account = self._broker.get_account()
        self._kill.start_session(account.equity)
        log.info("engine_started", equity=account.equity, pairs=len(self._pairs))

    def reconcile(self) -> None:
        """Drop any tracked pair whose legs are not actually held at the broker."""
        held = {p.symbol for p in self._broker.get_positions() if p.qty != 0}
        for key, pos in list(self._state.positions.items()):
            if pos.symbol_y not in held or pos.symbol_x not in held:
                log.warning("reconcile_drop", pair=key, reason="legs not held at broker")
                self._state.close_pair(key)
        self._state.save(self._state_path)

    def _flatten_orphans(self) -> None:
        """Safe reload: flatten any open position whose pair was dropped from the
        current pairs.yaml. Without this, a weekly re-research that retires a
        pair would orphan its open position - the engine would stop managing it
        and never close it."""
        for key, pos in list(self._state.positions.items()):
            if key not in self._pairs:
                log.warning("flatten_orphan", pair=key, reason="not in current pairs.yaml")
                self._oms.exit_pair(key, pos.symbol_y, pos.symbol_x)
                self._state.close_pair(key)
        self._state.save(self._state_path)

    # --- main tick ---
    def tick(self, recent_closes: dict[str, pd.Series]) -> None:
        """Evaluate all pairs against recent close-price history."""
        account = self._broker.get_account()

        if self._kill.update_equity(account.equity) or self._kill.is_tripped:
            self._handle_halt()
            return

        gross = sum(abs(p.market_value) for p in self._broker.get_positions())
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M")

        for key, pair in self._pairs.items():
            sy, sx = pair.symbol_y, pair.symbol_x
            if sy not in recent_closes or sx not in recent_closes:
                continue

            z, beta = self._signal_for(pair, recent_closes[sy], recent_closes[sx])
            if z != z:  # NaN: not enough history / warming up
                continue

            pos = self._state.get(key)
            current = pos.state if pos else TargetState.FLAT
            action = decide(z, current, self._thresholds)

            if pos is not None:
                broke = self._cointegration_broke(recent_closes[sy], recent_closes[sx])
                hit_max_hold = pos.holding_days() >= self._s.max_hold_days
                if action in (SignalAction.EXIT, SignalAction.STOP) or hit_max_hold or broke:
                    reason = (
                        action.value
                        if action in (SignalAction.EXIT, SignalAction.STOP)
                        else ("coint_broke" if broke else "max_hold")
                    )
                    self._oms.exit_pair(key, sy, sx)
                    self._state.close_pair(key)
                    if broke:
                        self._retired.add(key)  # no re-entry until restart
                    log.info("closed", pair=key, z=round(z, 2), reason=reason)
                continue

            if key in self._retired:
                continue

            if action in (SignalAction.ENTER_LONG, SignalAction.ENTER_SHORT):
                py = float(recent_closes[sy].iloc[-1])
                px = float(recent_closes[sx].iloc[-1])
                gross = self._try_open(key, pair, z, beta, py, px, account, gross, stamp)

        self._state.save(self._state_path)

    def _signal_for(self, pair, py: pd.Series, px: pd.Series) -> tuple[float, float]:
        """Latest z-score and hedge ratio for a pair under the configured mode."""
        sig = build_signal(
            py,
            px,
            mode=self._s.hedge_mode,
            beta=pair.beta,
            intercept=pair.intercept,
            lookback=self._s.lookback_bars,
            delta=self._s.kalman_delta,
            ve=self._s.kalman_ve,
        )
        if len(sig.zscore) == 0:
            return float("nan"), pair.beta
        z = float(sig.zscore.iloc[-1])
        beta = float(sig.beta.iloc[-1])
        return z, beta

    def _cointegration_broke(self, py: pd.Series, px: pd.Series) -> bool:
        """Health check: has the pair's cointegration degraded past the limit?
        Disabled when coint_health_pvalue <= 0."""
        if self._s.coint_health_pvalue <= 0:
            return False
        try:
            res = engle_granger_test(py, px)
        except ValueError:
            return False  # not enough data to judge; leave the position alone
        return res.coint_pvalue > self._s.coint_health_pvalue

    def _try_open(
        self, key, pair, z, beta, py, px, account, gross, stamp
    ) -> float:
        sy, sx = pair.symbol_y, pair.symbol_x
        sizing = size_pair(py, px, beta, self._s.max_pair_notional)
        if sizing is None:
            log.info("skip_unsizable", pair=key)
            return gross

        target = (
            TargetState.LONG_SPREAD if z <= -self._s.z_entry else TargetState.SHORT_SPREAD
        )
        # Confirm the leg we must short is actually shortable.
        short_symbol = sx if target is TargetState.LONG_SPREAD else sy
        if not self._broker.is_shortable(short_symbol):
            log.info("skip_not_shortable", pair=key, symbol=short_symbol)
            return gross

        decision = self._risk.check_entry(
            account, gross, sizing.gross_notional, opens_day_trade=False
        )
        if not decision.allowed:
            log.info("risk_reject", pair=key, reason=decision.reason)
            return gross

        self._oms.enter_pair(
            key, sy, sx, sizing.qty_y, sizing.qty_x, target, stamp
        )
        self._state.open_pair(
            PairPosition(
                symbol_y=sy,
                symbol_x=sx,
                state=target,
                qty_y=sizing.qty_y,
                qty_x=sizing.qty_x,
                entry_time=datetime.now(timezone.utc).isoformat(),
                entry_z=z,
            )
        )
        return gross + sizing.gross_notional

    def _handle_halt(self) -> None:
        reason = self._kill.state.reason or "unknown"
        send_alert(f"KILL SWITCH TRIPPED: {reason}. Flattening.", self._s.alert_webhook)
        log.error("kill_switch", reason=reason)
        self._broker.cancel_all_orders()
        for key, pos in list(self._state.positions.items()):
            self._oms.exit_pair(key, pos.symbol_y, pos.symbol_x)
            self._state.close_pair(key)
        self._state.save(self._state_path)
