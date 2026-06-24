#!/usr/bin/env bash
# Weekly re-research: rebuild pairs.yaml, then restart the trading service so it
# reloads the new pairs (the engine's safe-reload flattens any open position
# whose pair was retired). Driven by stockbot-research.timer.
#
# Run as root (the timer service runs as root); research runs as the stockbot
# user, then we restart the trading unit.
set -euo pipefail

APP_DIR="${STOCKBOT_DIR:-/opt/stockbot}"
TIMEFRAME="${STOCKBOT_RESEARCH_TIMEFRAME:-1Day}"
YEARS="${STOCKBOT_RESEARCH_YEARS:-2}"

echo "[weekly_research] rebuilding pairs.yaml ($TIMEFRAME, ${YEARS}y)"
sudo -u stockbot "$APP_DIR/.venv/bin/python" -m stockbot.scripts.run_research \
    --timeframe "$TIMEFRAME" --years "$YEARS"

echo "[weekly_research] restarting stockbot to reload pairs"
systemctl restart stockbot
echo "[weekly_research] done"
