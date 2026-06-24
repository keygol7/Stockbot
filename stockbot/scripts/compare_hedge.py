"""Backtest each selected pair under BOTH hedge modes (static OLS vs Kalman) and
print the out-of-sample results side by side, so you can see whether the dynamic
hedge ratio actually helps on your pairs before trusting it live.

Run: python -m stockbot.scripts.compare_hedge [--timeframe 1Day] [--years 2]
            [--delta 1e-4] [--ve 1e-3]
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
    parser = argparse.ArgumentParser(description="Compare OLS vs Kalman hedge modes")
    parser.add_argument("--timeframe", default="1Day", choices=["1Day", "1Hour"])
    parser.add_argument("--years", type=float, default=2.0)
    parser.add_argument("--train-frac", type=float, default=0.5)
    parser.add_argument("--delta", type=float, default=1e-4)
    parser.add_argument("--ve", type=float, default=1e-3)
    args = parser.parse_args()

    settings = get_settings()
    configure_logging(settings.log_level)
    log = get_logger("compare_hedge")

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

    def run(py, px, mode):
        cfg = BacktestConfig(
            beta=0.0,  # ignored in kalman mode; overwritten below for ols
            intercept=0.0,
            thresholds=thresholds,
            lookback=settings.lookback_bars,
            pair_notional=settings.max_pair_notional,
            max_hold_bars=settings.max_hold_days * (1 if args.timeframe == "1Day" else 7),
            bars_per_year=bars_per_year,
            hedge_mode=mode,
            kalman_delta=args.delta,
            kalman_ve=args.ve,
        )
        return performance_metrics(backtest_pair(py, px, cfg), bars_per_year=bars_per_year)

    header = f"{'pair':<14} {'mode':<7} {'pnl':>10} {'sharpe':>8} {'maxDD':>10} {'trades':>7} {'win%':>6}"
    print(header)
    print("-" * len(header))

    for p in pairs:
        if p.symbol_y not in prices or p.symbol_x not in prices:
            continue
        py, px = prices[p.symbol_y], prices[p.symbol_x]
        split = int(len(py) * args.train_frac)
        py_t, px_t = py.iloc[split:], px.iloc[split:]  # out-of-sample

        for mode, m in (
            ("ols", _ols(py_t, px_t, p, thresholds, settings, args, bars_per_year)),
            ("kalman", run(py_t, px_t, "kalman")),
        ):
            print(
                f"{p.symbol_y + '/' + p.symbol_x:<14} {mode:<7} "
                f"{m.total_pnl:>10.2f} {m.sharpe:>8.2f} {m.max_drawdown:>10.2f} "
                f"{m.num_trades:>7d} {m.win_rate * 100:>5.0f}%"
            )
    return 0


def _ols(py, px, pair, thresholds, settings, args, bars_per_year):
    cfg = BacktestConfig(
        beta=pair.beta,
        intercept=pair.intercept,
        thresholds=thresholds,
        lookback=settings.lookback_bars,
        pair_notional=settings.max_pair_notional,
        max_hold_bars=settings.max_hold_days * (1 if args.timeframe == "1Day" else 7),
        bars_per_year=bars_per_year,
        hedge_mode="ols",
    )
    return performance_metrics(backtest_pair(py, px, cfg), bars_per_year=bars_per_year)


if __name__ == "__main__":
    raise SystemExit(main())
