"""Download history for the universe, screen for cointegrated pairs, write
pairs.yaml.

Run: python -m stockbot.scripts.run_research [--timeframe 1Day] [--years 2]
"""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone

from stockbot.config import get_settings
from stockbot.data.historical import close_price_matrix, fetch_bars
from stockbot.monitoring import configure_logging, get_logger
from stockbot.research.select_pairs import screen_pairs, write_pairs_yaml
from stockbot.research.universe import all_symbols, candidate_pairs


def main() -> int:
    parser = argparse.ArgumentParser(description="Screen for cointegrated pairs")
    parser.add_argument("--timeframe", default="1Day", choices=["1Day", "1Hour"])
    parser.add_argument("--years", type=float, default=2.0)
    parser.add_argument("--no-cache", action="store_true")
    args = parser.parse_args()

    settings = get_settings()
    configure_logging(settings.log_level)
    log = get_logger("run_research")

    end = datetime.now(timezone.utc)
    start = end - timedelta(days=int(365 * args.years))

    bars = fetch_bars(
        settings,
        all_symbols(),
        start=start,
        end=end,
        timeframe=args.timeframe,
        use_cache=not args.no_cache,
    )
    prices = close_price_matrix(bars)
    log.info("price_matrix", rows=len(prices), symbols=list(prices.columns))

    pairs = screen_pairs(prices, candidate_pairs())
    for p in pairs:
        log.info(
            "selected",
            pair=f"{p.symbol_y}/{p.symbol_x}",
            beta=round(p.beta, 4),
            half_life=round(p.half_life_bars, 1),
            coint_p=round(p.coint_pvalue, 4),
        )

    out_path = settings.data_dir / "pairs.yaml"
    write_pairs_yaml(pairs, out_path)
    log.info("done", selected=len(pairs), output=str(out_path))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
