#!/usr/bin/env bash
# One-shot setup for an Ubuntu server: installs the bot into /opt/stockbot under
# a dedicated unprivileged user, creates a venv, and installs the systemd units
# (trading service + weekly research timer). Idempotent: safe to re-run.
#
# Usage (from a clone of the repo, as a sudo-capable user):
#   sudo bash deploy/bootstrap.sh
#
# Afterwards:
#   1. sudo -u stockbot nano /opt/stockbot/.env   # add Alpaca paper keys
#   2. sudo chmod 600 /opt/stockbot/.env
#   3. sudo -u stockbot /opt/stockbot/.venv/bin/python -m stockbot.scripts.smoke_test
#   4. sudo -u stockbot /opt/stockbot/.venv/bin/python -m stockbot.scripts.run_research
#   5. sudo systemctl enable --now stockbot stockbot-research.timer
set -euo pipefail

APP_DIR=/opt/stockbot
SRC_DIR="$(cd "$(dirname "$0")/.." && pwd)"

if [[ $EUID -ne 0 ]]; then
  echo "Run with sudo: sudo bash deploy/bootstrap.sh" >&2
  exit 1
fi

echo "[bootstrap] installing system packages"
apt-get update -qq
apt-get install -y -qq git python3-venv python3-pip rsync chrony >/dev/null
timedatectl set-ntp true || true

echo "[bootstrap] creating stockbot user"
id -u stockbot >/dev/null 2>&1 || useradd --system --home "$APP_DIR" --shell /usr/sbin/nologin stockbot

echo "[bootstrap] syncing code to $APP_DIR"
mkdir -p "$APP_DIR"
rsync -a --exclude .venv --exclude data_store --exclude .git "$SRC_DIR"/ "$APP_DIR"/
[[ -f "$APP_DIR/.env" ]] || cp "$APP_DIR/.env.example" "$APP_DIR/.env"
chown -R stockbot:stockbot "$APP_DIR"

echo "[bootstrap] creating venv + installing package"
sudo -u stockbot python3 -m venv "$APP_DIR/.venv"
sudo -u stockbot "$APP_DIR/.venv/bin/pip" install --upgrade pip -q
sudo -u stockbot "$APP_DIR/.venv/bin/pip" install -e "$APP_DIR" -q

echo "[bootstrap] installing systemd units"
install -m 0755 "$APP_DIR/deploy/weekly_research.sh" "$APP_DIR/deploy/weekly_research.sh"
cp "$APP_DIR/deploy/stockbot.service" /etc/systemd/system/
cp "$APP_DIR/deploy/stockbot-research.service" /etc/systemd/system/
cp "$APP_DIR/deploy/stockbot-research.timer" /etc/systemd/system/
systemctl daemon-reload

cat <<'EOF'

[bootstrap] done. Next steps:
  1. sudo -u stockbot nano /opt/stockbot/.env     # add ALPACA_API_KEY / SECRET
  2. sudo chmod 600 /opt/stockbot/.env
  3. sudo -u stockbot /opt/stockbot/.venv/bin/python -m stockbot.scripts.smoke_test
  4. sudo -u stockbot /opt/stockbot/.venv/bin/python -m stockbot.scripts.run_research
  5. sudo systemctl enable --now stockbot stockbot-research.timer
     journalctl -u stockbot -f
EOF
