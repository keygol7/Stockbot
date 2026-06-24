"""Backtest the pairs in pairs.yaml over cached history with realistic costs,
using a train/test split so reported metrics are out-of-sample.

Run: python -m stockbot.scripts.run_backtest [--timeframe 1Day] [--years 2]
"""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone

from stockbot.backtest.engine import BacktestConfig, backtest_pair
from stockbot.backtest.metrics import performance_metrics
from stockbot.config import get_settings
from stockbot.data.historical import close_price_matrix, fetch_bars
from stockbot.monitoring import configure_logging, get_logger
from stockbot.research.select_pairs import load_pairs_yaml
from stockbot.signal.zscore import Thresholds


def main() -> int:
    parser = argparse.ArgumentParser(description="Backtest selected pairs")
    parser.add_argument("--timeframe", default="1Day", choices=["1Day", "1Hour"])
    parser.add_argument("--years", type=float, default=2.0)
    parser.add_argument("--train-frac", type=float, default=0.5)
    args = parser.parse_args()

    settings = get_settings()
    configure_logging(settings.log_level)
    log = get_logger("run_backtest")

    pairs = load_pairs_yaml(settings.data_dir / "pairs.yaml")
    if not pairs:
        log.error("no_pairs", hint="run stockbot.scripts.run_research first")
        return 1

    end = datetime.now(timezone.utc)
    start = end - timedelta(days=int(365 * args.years))
    symbols = sorted({s for p in pairs for s in (p.symbol_y, p.symbol_x)})
    bars = fetch_bars(settings, symbols, start, end, timeframe=args.timeframe)
    prices = close_price_matrix(bars)

    thresholds = Thresholds(settings.z_entry, settings.z_exit, settings.z_stop)
    bars_per_year = 252 if args.timeframe == "1Day" else 252 * 7

    for p in pairs:
        if p.symbol_y not in prices or p.symbol_x not in prices:
            continue
        py, px = prices[p.symbol_y], prices[p.symbol_x]
        split = int(len(py) * args.train_frac)
        py_test, px_test = py.iloc[split:], px.iloc[split:]  # out-of-sample

        cfg = BacktestConfig(
            beta=p.beta,
            intercept=p.intercept,
            thresholds=thresholds,
            lookback=settings.lookback_bars,
            pair_notional=settings.max_pair_notional,
            max_hold_bars=settings.max_hold_days
            * (1 if args.timeframe == "1Day" else 7),
            bars_per_year=bars_per_year,
            hedge_mode=settings.hedge_mode,
            kalman_delta=settings.kalman_delta,
            kalman_ve=settings.kalman_ve,
        )
        result = backtest_pair(py_test, px_test, cfg)
        m = performance_metrics(result, bars_per_year=bars_per_year)
        log.info(
            "oos_result",
            pair=f"{p.symbol_y}/{p.symbol_x}",
            pnl=round(m.total_pnl, 2),
            sharpe=round(m.sharpe, 2),
            max_dd=round(m.max_drawdown, 2),
            trades=m.num_trades,
            win_rate=round(m.win_rate, 2),
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
