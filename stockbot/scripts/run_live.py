"""Run the engine against LIVE Alpaca with real money. Requires STOCKBOT_MODE=live.

Demands an interactive confirmation before starting so it cannot be launched by
accident. Start with the smallest possible per-pair notional and conservative
limits, and only after a sustained, successful paper run.

Run: python -m stockbot.scripts.run_live [--timeframe 1Day] [--interval 3600] [--yes]
"""

from __future__ import annotations

import argparse

from stockbot.config import TradingMode, get_settings
from stockbot.scripts._runner import run


def main() -> int:
    parser = argparse.ArgumentParser(description="LIVE trading loop (real money)")
    parser.add_argument("--timeframe", default="1Day", choices=["1Day", "1Hour"])
    parser.add_argument("--interval", type=int, default=3600)
    parser.add_argument("--yes", action="store_true", help="skip confirmation prompt")
    args = parser.parse_args()

    s = get_settings()
    if not args.yes:
        print(
            f"About to trade REAL MONEY on Alpaca live.\n"
            f"  total_capital      = ${s.total_capital:,.0f}\n"
            f"  max_pair_notional  = ${s.max_pair_notional:,.0f}\n"
            f"  max_gross_exposure = ${s.max_gross_exposure:,.0f}\n"
            f"  max_daily_loss     = ${s.max_daily_loss:,.0f}\n"
        )
        if input("Type 'TRADE LIVE' to continue: ").strip() != "TRADE LIVE":
            print("Aborted.")
            return 1

    return run(TradingMode.LIVE, args.timeframe, args.interval)


if __name__ == "__main__":
    raise SystemExit(main())
