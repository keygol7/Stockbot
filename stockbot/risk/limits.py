"""Pre-trade risk checks: exposure caps and the PDT day-trade guard.

Every proposed entry passes through RiskManager.check_entry before any order is
sent. A rejection is returned (not raised) so the engine can log it and move on.
"""

from __future__ import annotations

from dataclasses import dataclass

from stockbot.config import Settings
from stockbot.execution.broker import Account


@dataclass(frozen=True)
class RiskRejection:
    allowed: bool
    reason: str | None = None

    @classmethod
    def ok(cls) -> RiskRejection:
        return cls(allowed=True)

    @classmethod
    def no(cls, reason: str) -> RiskRejection:
        return cls(allowed=False, reason=reason)


class RiskManager:
    def __init__(self, settings: Settings) -> None:
        self._s = settings

    def check_entry(
        self,
        account: Account,
        current_gross_exposure: float,
        new_pair_gross_notional: float,
        opens_day_trade: bool = False,
    ) -> RiskRejection:
        """Validate a prospective new pair entry against all limits."""
        s = self._s

        if new_pair_gross_notional > s.max_pair_notional * 2:
            # both legs combined cap (per-leg cap is enforced at sizing time)
            return RiskRejection.no(
                f"pair gross {new_pair_gross_notional:.0f} exceeds cap "
                f"{s.max_pair_notional * 2:.0f}"
            )

        projected = current_gross_exposure + new_pair_gross_notional
        if projected > s.max_gross_exposure:
            return RiskRejection.no(
                f"gross exposure {projected:.0f} exceeds cap {s.max_gross_exposure:.0f}"
            )

        pdt = self.check_pdt(account, opens_day_trade=opens_day_trade)
        if not pdt.allowed:
            return pdt

        return RiskRejection.ok()

    def check_pdt(self, account: Account, opens_day_trade: bool) -> RiskRejection:
        """Block trades that would breach the Pattern Day Trader rule.

        Under $25k equity on a margin account, FINRA permits only 3 day-trades
        per rolling 5 business days. We only count an *opening* trade that we
        expect to also close same-session as consuming a day-trade. The strategy
        is multi-day by design, so this should rarely bind - it is a backstop.
        """
        if account.equity >= self._s.pdt_equity_threshold:
            return RiskRejection.ok()
        if not opens_day_trade:
            return RiskRejection.ok()
        if account.daytrade_count >= 3:
            return RiskRejection.no(
                f"PDT guard: daytrade_count={account.daytrade_count} at <"
                f"${self._s.pdt_equity_threshold:.0f} equity"
            )
        return RiskRejection.ok()
