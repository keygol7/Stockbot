"""Crash-safe engine state, persisted as JSON.

Holds the bot's view of which pairs are open and at what target state. On
startup the engine reconciles this against the broker's actual positions - the
broker is the source of truth - so a crash mid-session can never leave the bot
acting on stale beliefs. Writes are atomic (temp file + os.replace).
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from stockbot.signal.zscore import TargetState


@dataclass
class PairPosition:
    symbol_y: str
    symbol_x: str
    state: TargetState
    qty_y: int
    qty_x: int
    entry_time: str  # ISO8601
    entry_z: float

    @property
    def key(self) -> str:
        return f"{self.symbol_y}/{self.symbol_x}"

    def holding_days(self, now: datetime | None = None) -> float:
        now = now or datetime.now(timezone.utc)
        entered = datetime.fromisoformat(self.entry_time)
        return (now - entered).total_seconds() / 86_400


@dataclass
class EngineState:
    positions: dict[str, PairPosition] = field(default_factory=dict)
    updated_at: str = ""

    def open_pair(self, pos: PairPosition) -> None:
        self.positions[pos.key] = pos

    def close_pair(self, key: str) -> None:
        self.positions.pop(key, None)

    def get(self, key: str) -> PairPosition | None:
        return self.positions.get(key)

    # --- persistence ---
    def save(self, path: Path) -> None:
        self.updated_at = datetime.now(timezone.utc).isoformat()
        payload = {
            "updated_at": self.updated_at,
            "positions": {
                k: {**asdict(v), "state": v.state.value}
                for k, v in self.positions.items()
            },
        }
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        with open(tmp, "w") as fh:
            json.dump(payload, fh, indent=2)
        os.replace(tmp, path)  # atomic

    @classmethod
    def load(cls, path: Path) -> EngineState:
        if not path.exists():
            return cls()
        with open(path) as fh:
            payload = json.load(fh)
        positions = {
            k: PairPosition(
                symbol_y=v["symbol_y"],
                symbol_x=v["symbol_x"],
                state=TargetState(v["state"]),
                qty_y=v["qty_y"],
                qty_x=v["qty_x"],
                entry_time=v["entry_time"],
                entry_z=v["entry_z"],
            )
            for k, v in payload.get("positions", {}).items()
        }
        return cls(positions=positions, updated_at=payload.get("updated_at", ""))
