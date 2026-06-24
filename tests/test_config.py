"""Config validation."""

import pytest

from stockbot.config import TradingMode, get_settings


def test_settings_load(settings):
    assert settings.mode is TradingMode.PAPER
    assert settings.alpaca_base_url.startswith("https://paper-api")


def test_threshold_ordering_enforced(monkeypatch):
    monkeypatch.setenv("STOCKBOT_Z_ENTRY", "5.0")
    monkeypatch.setenv("STOCKBOT_Z_STOP", "3.5")  # invalid: stop < entry
    get_settings.cache_clear()
    with pytest.raises(ValueError):
        get_settings()


def test_live_base_url(monkeypatch):
    monkeypatch.setenv("STOCKBOT_MODE", "live")
    get_settings.cache_clear()
    s = get_settings()
    assert s.is_live
    assert s.alpaca_base_url == "https://api.alpaca.markets"
