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

## Deployment

See `deploy/stockbot.service` for a systemd unit (auto-restart, market-hours
operation, NTP note). Secrets live in `.env` on the server (`chmod 600`, never
committed).
