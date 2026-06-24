"""Historical bar fetching from Alpaca for research and backtesting.

Returns tidy pandas frames indexed by timestamp. Caches through BarStore so a
universe is only downloaded once. alpaca-py is imported lazily so the module can
be imported (and the cache read) without the dependency installed.
"""

from __future__ import annotations

from datetime import datetime

import pandas as pd

from stockbot.config import Settings
from stockbot.data.store import BarStore
from stockbot.monitoring import get_logger

log = get_logger(__name__)

# Map our timeframe strings to Alpaca TimeFrame objects lazily.
_VALID_TIMEFRAMES = {"1Day", "1Hour", "1Min"}


def _alpaca_timeframe(timeframe: str):
    from alpaca.data.timeframe import TimeFrame, TimeFrameUnit

    return {
        "1Day": TimeFrame.Day,
        "1Hour": TimeFrame.Hour,
        "1Min": TimeFrame(1, TimeFrameUnit.Minute),
    }[timeframe]


def fetch_bars(
    settings: Settings,
    symbols: list[str],
    start: datetime,
    end: datetime,
    timeframe: str = "1Day",
    use_cache: bool = True,
) -> dict[str, pd.DataFrame]:
    """Fetch OHLCV bars for each symbol. Returns {symbol: DataFrame}.

    DataFrame index is a tz-aware timestamp; columns: open, high, low, close,
    volume. Adjusted for splits so price series are continuous.
    """
    if timeframe not in _VALID_TIMEFRAMES:
        raise ValueError(f"timeframe must be one of {_VALID_TIMEFRAMES}")

    store = BarStore(settings.data_dir)
    result: dict[str, pd.DataFrame] = {}
    to_download: list[str] = []

    for sym in symbols:
        cached = store.load(sym, timeframe) if use_cache else None
        if cached is not None:
            result[sym] = cached
        else:
            to_download.append(sym)

    if to_download:
        downloaded = _download(settings, to_download, start, end, timeframe)
        for sym, df in downloaded.items():
            store.save(sym, timeframe, df)
            result[sym] = df

    return result


def _download(
    settings: Settings,
    symbols: list[str],
    start: datetime,
    end: datetime,
    timeframe: str,
) -> dict[str, pd.DataFrame]:
    from alpaca.data.enums import Adjustment
    from alpaca.data.historical import StockHistoricalDataClient
    from alpaca.data.requests import StockBarsRequest

    client = StockHistoricalDataClient(
        api_key=settings.alpaca_api_key.get_secret_value(),
        secret_key=settings.alpaca_api_secret.get_secret_value(),
    )
    req = StockBarsRequest(
        symbol_or_symbols=symbols,
        timeframe=_alpaca_timeframe(timeframe),
        start=start,
        end=end,
        adjustment=Adjustment.SPLIT,
        feed=settings.data_feed.value,
    )
    log.info("downloading_bars", symbols=symbols, timeframe=timeframe)
    bars = client.get_stock_bars(req).df  # MultiIndex (symbol, timestamp)

    out: dict[str, pd.DataFrame] = {}
    for sym in symbols:
        if sym not in bars.index.get_level_values(0):
            log.warning("no_data", symbol=sym)
            continue
        df = bars.xs(sym, level=0)[["open", "high", "low", "close", "volume"]].copy()
        out[sym] = df
    return out


def close_price_matrix(bars: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Align per-symbol bars into a single close-price matrix (columns=symbols),
    dropping timestamps where any symbol is missing so pairs are comparable."""
    closes = {sym: df["close"] for sym, df in bars.items()}
    matrix = pd.DataFrame(closes).dropna(how="any")
    return matrix
