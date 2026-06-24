"""Risk layer: PDT guard, exposure limits, kill switch."""

from stockbot.execution.broker import Account
from stockbot.risk.killswitch import KillSwitch
from stockbot.risk.limits import RiskManager
from stockbot.risk.sizing import size_pair


def _account(equity, daytrades=0):
    return Account(
        equity=equity,
        cash=equity,
        buying_power=equity * 2,
        daytrade_count=daytrades,
        pattern_day_trader=equity < 25_000,
    )


def test_pdt_blocks_fourth_daytrade_under_threshold(settings):
    rm = RiskManager(settings)
    acct = _account(equity=10_000, daytrades=3)
    res = rm.check_pdt(acct, opens_day_trade=True)
    assert not res.allowed
    assert "PDT" in res.reason


def test_pdt_allows_when_above_threshold(settings):
    rm = RiskManager(settings)
    acct = _account(equity=30_000, daytrades=5)
    assert rm.check_pdt(acct, opens_day_trade=True).allowed


def test_pdt_allows_non_daytrade(settings):
    rm = RiskManager(settings)
    acct = _account(equity=10_000, daytrades=3)
    assert rm.check_pdt(acct, opens_day_trade=False).allowed


def test_gross_exposure_cap(settings):
    rm = RiskManager(settings)
    acct = _account(equity=30_000)
    # already near the cap; a new pair pushes over
    res = rm.check_entry(
        acct,
        current_gross_exposure=settings.max_gross_exposure - 100,
        new_pair_gross_notional=500,
    )
    assert not res.allowed


def test_killswitch_trips_on_daily_loss(settings):
    ks = KillSwitch(settings)
    ks.start_session(equity=10_000)
    tripped = ks.update_equity(10_000 - settings.max_daily_loss - 1)
    assert tripped and ks.is_tripped


def test_killswitch_trips_on_drawdown(settings):
    ks = KillSwitch(settings)
    ks.start_session(equity=10_000)
    ks.update_equity(12_000)  # new peak
    tripped = ks.update_equity(12_000 * (1 - settings.max_drawdown_pct) - 1)
    assert tripped


def test_killswitch_stays_tripped_until_reset(settings):
    ks = KillSwitch(settings)
    ks.start_session(equity=10_000)
    ks.trip("manual")
    ks.update_equity(10_000)  # recovery should not clear it
    assert ks.is_tripped
    ks.reset()
    assert not ks.is_tripped


def test_size_pair_respects_notional_cap():
    s = size_pair(price_y=100.0, price_x=50.0, beta=2.0, max_pair_notional=1000.0)
    assert s is not None
    assert s.qty_y == 10  # 1000 // 100
    assert s.qty_x == 20  # round(10 * 2.0)
    assert s.notional_y <= 1000.0


def test_size_pair_returns_none_when_too_expensive():
    assert size_pair(price_y=5000.0, price_x=10.0, beta=1.0, max_pair_notional=1000.0) is None
