"""Run the engine against Alpaca PAPER. Requires STOCKBOT_MODE=paper.

Run: python -m stockbot.scripts.run_paper [--timeframe 1Day] [--interval 3600]
"""

from __future__ import annotations

import argparse

from stockbot.config import TradingMode
from stockbot.scripts._runner import run


def main() -> int:
    parser = argparse.ArgumentParser(description="Paper trading loop")
    parser.add_argument("--timeframe", default="1Day", choices=["1Day", "1Hour"])
    parser.add_argument("--interval", type=int, default=3600, help="seconds between ticks")
    args = parser.parse_args()
    return run(TradingMode.PAPER, args.timeframe, args.interval)


if __name__ == "__main__":
    raise SystemExit(main())
