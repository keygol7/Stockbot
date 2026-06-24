"""Lightweight alerting. Posts a message to a configured webhook (Slack/Discord/
generic). No-op when no webhook is set, so it is always safe to call."""

from __future__ import annotations

import json
import urllib.request

from stockbot.monitoring.logging import get_logger

log = get_logger(__name__)


def send_alert(message: str, webhook: str | None) -> None:
    log.warning("alert", message=message)
    if not webhook:
        return
    try:
        data = json.dumps({"text": message}).encode("utf-8")
        req = urllib.request.Request(
            webhook, data=data, headers={"Content-Type": "application/json"}
        )
        urllib.request.urlopen(req, timeout=5)  # noqa: S310 - trusted config URL
    except Exception as exc:  # noqa: BLE001 - alerting must never crash the bot
        log.error("alert_failed", error=str(exc))
