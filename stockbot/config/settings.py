"""Central configuration, loaded from environment / .env via pydantic-settings.

All tunables live here so the rest of the code depends on a typed `Settings`
object rather than reading os.environ directly. Secrets come from .env (never
committed); see .env.example for the full list.
"""

from __future__ import annotations

from enum import Enum
from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class TradingMode(str, Enum):
    PAPER = "paper"
    LIVE = "live"


class DataFeed(str, Enum):
    IEX = "iex"
    SIP = "sip"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- Broker credentials ---
    alpaca_api_key: SecretStr = Field(..., alias="ALPACA_API_KEY")
    alpaca_api_secret: SecretStr = Field(..., alias="ALPACA_API_SECRET")

    mode: TradingMode = Field(TradingMode.PAPER, alias="STOCKBOT_MODE")
    data_feed: DataFeed = Field(DataFeed.IEX, alias="STOCKBOT_DATA_FEED")

    # --- Risk limits ---
    total_capital: float = Field(2000.0, alias="STOCKBOT_TOTAL_CAPITAL")
    max_gross_exposure: float = Field(4000.0, alias="STOCKBOT_MAX_GROSS_EXPOSURE")
    max_pair_notional: float = Field(1000.0, alias="STOCKBOT_MAX_PAIR_NOTIONAL")
    max_daily_loss: float = Field(100.0, alias="STOCKBOT_MAX_DAILY_LOSS")
    max_drawdown_pct: float = Field(0.10, alias="STOCKBOT_MAX_DRAWDOWN_PCT")
    pdt_equity_threshold: float = Field(25000.0, alias="STOCKBOT_PDT_EQUITY_THRESHOLD")

    # --- Signal thresholds ---
    z_entry: float = Field(2.0, alias="STOCKBOT_Z_ENTRY")
    z_exit: float = Field(0.5, alias="STOCKBOT_Z_EXIT")
    z_stop: float = Field(3.5, alias="STOCKBOT_Z_STOP")
    lookback_bars: int = Field(60, alias="STOCKBOT_LOOKBACK_BARS")
    max_hold_days: int = Field(10, alias="STOCKBOT_MAX_HOLD_DAYS")

    # --- Hedge ratio estimation ---
    # "ols": static beta from pairs.yaml (recomputed at research time).
    # "kalman": beta re-estimated every bar by a Kalman filter (more hands-off).
    hedge_mode: str = Field("ols", alias="STOCKBOT_HEDGE_MODE")
    # Kalman tuning (only used when hedge_mode == "kalman"):
    #   delta controls how fast beta adapts (higher = faster, noisier).
    #   ve is the observation-noise variance (higher = smoother, slower).
    kalman_delta: float = Field(1e-4, alias="STOCKBOT_KALMAN_DELTA")
    kalman_ve: float = Field(1e-3, alias="STOCKBOT_KALMAN_VE")

    # --- Pair health (auto-retire a pair whose cointegration breaks) ---
    # Recompute the rolling cointegration p-value; flatten + stop trading a pair
    # whose p-value exceeds this. Set <= 0 to disable the live health check.
    coint_health_pvalue: float = Field(0.10, alias="STOCKBOT_COINT_HEALTH_PVALUE")


    # --- Storage / logging ---
    data_dir: Path = Field(Path("./data_store"), alias="STOCKBOT_DATA_DIR")
    log_level: str = Field("INFO", alias="STOCKBOT_LOG_LEVEL")

    # --- Alerts ---
    alert_webhook: str | None = Field(None, alias="STOCKBOT_ALERT_WEBHOOK")

    @model_validator(mode="after")
    def _validate(self) -> Settings:
        if not (self.z_exit < self.z_entry < self.z_stop):
            raise ValueError(
                f"thresholds must satisfy z_exit < z_entry < z_stop "
                f"(got {self.z_exit}, {self.z_entry}, {self.z_stop})"
            )
        if self.lookback_bars < 2:
            raise ValueError("lookback_bars must be >= 2")
        if self.max_pair_notional > self.max_gross_exposure:
            raise ValueError("max_pair_notional cannot exceed max_gross_exposure")
        if self.hedge_mode not in ("ols", "kalman"):
            raise ValueError(f"hedge_mode must be 'ols' or 'kalman', got {self.hedge_mode}")
        if not (0 < self.kalman_delta < 1):
            raise ValueError("kalman_delta must be in (0, 1)")
        if self.kalman_ve <= 0:
            raise ValueError("kalman_ve must be > 0")
        self.data_dir.mkdir(parents=True, exist_ok=True)
        return self

    @property
    def is_live(self) -> bool:
        return self.mode is TradingMode.LIVE

    @property
    def alpaca_base_url(self) -> str:
        """Alpaca uses different hosts for paper vs live trading."""
        return (
            "https://api.alpaca.markets"
            if self.is_live
            else "https://paper-api.alpaca.markets"
        )


@lru_cache
def get_settings() -> Settings:
    """Cached settings singleton. Tests can clear via get_settings.cache_clear()."""
    return Settings()  # type: ignore[call-arg]
