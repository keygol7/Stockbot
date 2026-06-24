"""Shared fixtures. Sets dummy credentials so Settings construct without a .env."""

from __future__ import annotations

import os

import pytest


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    monkeypatch.setenv("ALPACA_API_KEY", "test-key")
    monkeypatch.setenv("ALPACA_API_SECRET", "test-secret")
    monkeypatch.setenv("STOCKBOT_MODE", "paper")
    monkeypatch.setenv("STOCKBOT_DATA_DIR", str(tmp_path / "data"))
    # Clear the cached settings singleton between tests.
    from stockbot.config import get_settings

    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def settings():
    from stockbot.config import get_settings

    return get_settings()
