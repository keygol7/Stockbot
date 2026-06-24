# Stockbot — Statistical-Arbitrage (Pairs Trading) Bot

An automated pairs-trading bot for US equities, designed to run on your own
server. It finds **cointegrated** pairs of stocks/ETFs, trades the mean-reverting
spread between them, and competes on *modeling* rather than *speed* — so it runs
comfortably from anywhere (e.g. a Denver fiber connection) without colocation.

> ⚠️ **This is not investment advice.** Trading involves substantial risk of
> loss. Pairs trading loses money when a relationship breaks down. Run on paper
> for weeks before risking real money, and start with capital you can afford to
> lose.

## Why pairs trading (and not "latency arbitrage")

True cross-exchange/HFT arbitrage is **not winnable** from a normal server: US
equity matching engines live in New Jersey and Chicago, and HFT firms colocate
there and compete in nanoseconds. The speed of light alone makes a remote server
tens of milliseconds too slow. Statistical arbitrage sidesteps that race — edge
comes from the model, and a once-per-bar evaluation loop is plenty.

## How it works

1. **Research** (`run_research`) — download history, screen the universe for
   cointegrated pairs (Engle-Granger), estimate the hedge ratio β and the
   mean-reversion half-life, and write the tradable set to `pairs.yaml`.
2. **Backtest** (`run_backtest`) — replay each pair *out-of-sample* with
   realistic costs (slippage, commission, short-borrow) before trusting it.
3. **Trade** (`run_paper` / `run_live`) — once per bar, compute each spread's
   rolling z-score and:
   - enter when `|z| > z_entry` (short the rich leg, long the cheap leg),
   - exit when the spread reverts (`|z| < z_exit`),
   - stop out when it diverges past `z_stop` or a max-hold timer fires.

All trades pass a **risk layer** first: per-pair and portfolio exposure caps, a
**PDT day-trade guard**, and a **kill switch** (daily-loss / drawdown / data
fault) that halts and flattens.

## Architecture

```
stockbot/
  config/      typed settings from .env (pydantic-settings)
  data/        historical fetch + parquet cache
  research/    cointegration, half-life, pair selection -> pairs.yaml
  signal/      spread + rolling z-score + pure decision state machine
  backtest/    bar-by-bar engine (reuses the live decision logic) + metrics
  risk/        sizing, exposure limits + PDT guard, kill switch
  execution/   Broker interface, Alpaca impl, sim broker, OMS
  engine/      crash-safe state + the live tick loop
  monitoring/  structured logging + alerts
  scripts/     run_research / run_backtest / run_paper / run_live / smoke_test
```

The **`Broker`** interface (`stockbot/execution/broker.py`) keeps the bot
vendor-agnostic; **Alpaca** is the default implementation and IBKR can be added
later without touching the engine.

## Setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"          # add ".[dev,kalman]" for the Kalman hedge ratio
cp .env.example .env             # then fill in Alpaca keys; chmod 600 .env
```

Get **paper** API keys at https://app.alpaca.markets/. Keep `STOCKBOT_MODE=paper`.

## Usage

```bash
# 1. Validate connectivity (places + cancels a resting paper order)
python -m stockbot.scripts.smoke_test

# 2. Find cointegrated pairs -> data_store/pairs.yaml
python -m stockbot.scripts.run_research --timeframe 1Day --years 2

# 3. Out-of-sample backtest of the selected pairs
python -m stockbot.scripts.run_backtest --timeframe 1Day

# 4. Paper trade (poll once per hour by default)
python -m stockbot.scripts.run_paper --timeframe 1Day --interval 3600

# 5. ONLY after a long, successful paper run: live with tiny size
STOCKBOT_MODE=live python -m stockbot.scripts.run_live   # interactive confirm
```

## Hedge ratio: static (OLS) vs dynamic (Kalman)

The hedge ratio β decides how many shares of one leg you trade per share of the
other to stay market-neutral. Two modes (`STOCKBOT_HEDGE_MODE`):

- **`ols`** (default): β is fixed at research time and written into `pairs.yaml`.
  Simple and transparent, but β goes stale between research runs — so re-run
  research **weekly**.
- **`kalman`**: a Kalman filter re-estimates β **every bar**, so it tracks drift
  live. More hands-off — you only need to refresh the *pair list* **monthly**.
  The filter provides the dynamic spread; the z-score is computed with the same
  rolling standardization as OLS mode, so `z_entry/z_exit/z_stop` mean the same
  thing in both modes.

Compare them out-of-sample on your own pairs before switching:

```bash
python -m stockbot.scripts.compare_hedge --timeframe 1Day --delta 1e-4 --ve 1e-3
```

### Tuning the Kalman filter

What controls how fast β adapts is the **ratio `delta / ve`**, not either alone:

| Knob | Effect | If too high | If too low |
|---|---|---|---|
| `STOCKBOT_KALMAN_DELTA` | process noise — how much β is allowed to move per bar | β chases noise; whipsaw trades | β lags real drift (acts stale, like OLS) |
| `STOCKBOT_KALMAN_VE` | observation noise — how much you smooth each new bar | over-smooths; β reacts slowly | β jumps on every tick |

Practical recipe:
1. Start at `delta=1e-4`, `ve=1e-3` (the defaults).
2. Sweep **delta** by orders of magnitude (`1e-5 → 1e-2`) with `compare_hedge`
   and pick the value with the best **out-of-sample Sharpe**, not the best β
   chart — the goal is a profitable, stationary spread, not a pretty β.
3. Sanity-check the resulting z-score is ~unit variance (the thresholds assume
   it); the test suite asserts this for the defaults.
4. Higher-frequency bars (`1Hour`) generally want a smaller `delta` (less drift
   per bar). Re-tune if you change timeframe.

> Note: `ve` is internally scaled by the regressor magnitude, so the same
> `delta`/`ve` behave consistently across cheap and expensive stocks.

## Going live safely

- **Paper first, for weeks.** Compare live fills/P&L to backtest expectations.
- **PDT rule:** under **$25,000** equity, a margin account is capped at 3
  day-trades per rolling 5 business days. The strategy holds positions for days
  by design, and the risk layer refuses opens that would breach the limit.
- **Start tiny.** Set `STOCKBOT_MAX_PAIR_NOTIONAL` and `STOCKBOT_MAX_DAILY_LOSS`
  small; scale only after live matches paper.
- **Kill switch + alerts.** Configure `STOCKBOT_ALERT_WEBHOOK` so halts page you.

## Tests

```bash
pytest -q
```

Covers the signal state machine, cointegration on synthetic data, risk/PDT/kill
switch, sizing, OMS + sim-broker idempotency, state persistence, and the
backtester.

## Deployment (hands-off)

One-shot setup on a fresh Ubuntu server (installs to `/opt/stockbot` under a
dedicated user, creates the venv, installs the systemd units):

```bash
sudo bash deploy/bootstrap.sh
# then: add Alpaca keys to /opt/stockbot/.env, smoke_test, run_research,
# sudo systemctl enable --now stockbot stockbot-research.timer
```

What keeps it hands-off:

- **`stockbot.service`** — the trading loop (auto-restart, hardening, NTP note).
- **`stockbot-research.timer`** — re-runs research weekly (Sun 18:00 ET) and
  restarts the bot so it reloads the fresh `pairs.yaml`. Driven by
  `weekly_research.sh`.
- **Safe reload** — on restart, the engine flattens any open position whose pair
  was dropped from the new `pairs.yaml`, so re-research can never orphan a trade.
- **Live cointegration health check** — each tick, a pair whose relationship has
  broken (rolling Engle-Granger p-value > `STOCKBOT_COINT_HEALTH_PVALUE`) is
  flattened and retired until the next research run, rather than waiting for the
  z-stop. Set the threshold to `0` to disable.

Secrets live in `.env` on the server (`chmod 600`, never committed).
