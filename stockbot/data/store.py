"""Local persistence for historical bars as parquet, keyed by (symbol, timeframe).

Keeps research reproducible and avoids re-hitting the data API on every run.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd


class BarStore:
    def __init__(self, data_dir: Path) -> None:
        self._dir = Path(data_dir) / "bars"
        self._dir.mkdir(parents=True, exist_ok=True)

    def _path(self, symbol: str, timeframe: str) -> Path:
        return self._dir / f"{symbol.upper()}_{timeframe}.parquet"

    def save(self, symbol: str, timeframe: str, df: pd.DataFrame) -> None:
        df.to_parquet(self._path(symbol, timeframe))

    def load(self, symbol: str, timeframe: str) -> pd.DataFrame | None:
        path = self._path(symbol, timeframe)
        if not path.exists():
            return None
        return pd.read_parquet(path)

    def has(self, symbol: str, timeframe: str) -> bool:
        return self._path(symbol, timeframe).exists()
