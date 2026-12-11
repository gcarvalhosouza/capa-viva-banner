from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from .storage import read_json, write_json

MAX_SNAPSHOTS = 400


@dataclass
class Snapshot:
    timestamp: datetime
    values: dict[str, float]

    def to_dict(self) -> dict[str, Any]:
        return {
            "timestamp": self.timestamp.isoformat(),
            "values": {key: round(value, 4) for key, value in self.values.items()},
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> Snapshot:
        timestamp = datetime.fromisoformat(str(payload["timestamp"]))
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=UTC)
        values = {str(key): float(value) for key, value in payload.get("values", {}).items()}
        return cls(timestamp=timestamp, values=values)


class History:
    def __init__(self, snapshots: list[Snapshot] | None = None) -> None:
        self.snapshots = sorted(snapshots or [], key=lambda item: item.timestamp)

    @classmethod
    def load(cls, path: Path) -> History:
        payload = read_json(path)
        if payload is None:
            return cls([])
        items = payload.get("snapshots", []) if isinstance(payload, dict) else payload
        return cls([Snapshot.from_dict(item) for item in items])

    def save(self, path: Path) -> None:
        write_json(path, {"snapshots": [item.to_dict() for item in self.snapshots[-MAX_SNAPSHOTS:]]})

    def append(self, timestamp: datetime, values: dict[str, float]) -> None:
        self.snapshots.append(Snapshot(timestamp=timestamp, values=dict(values)))
        self.snapshots.sort(key=lambda item: item.timestamp)
        if len(self.snapshots) > MAX_SNAPSHOTS:
            del self.snapshots[: len(self.snapshots) - MAX_SNAPSHOTS]

    def reference(self, key: str, days_back: int, now: datetime) -> float | None:
        if not self.snapshots:
            return None
        cutoff = now - timedelta(days=days_back)
        earlier = [item for item in self.snapshots if item.timestamp <= cutoff and key in item.values]
        if earlier:
            return earlier[-1].values[key]
        first = next((item for item in self.snapshots if key in item.values), None)
        if first is None:
            return None
        return first.values[key]

    def delta(self, key: str, days_back: int, now: datetime) -> tuple[float, float] | None:
        reference = self.reference(key, days_back, now)
        if reference is None:
            return None
        latest = next((item for item in reversed(self.snapshots) if key in item.values), None)
        if latest is None:
            return None
        current = latest.values[key]
        return current - reference, reference

    def daily_series(self, key: str, days: int = 30, now: datetime | None = None) -> list[float]:
        if not self.snapshots:
            return []
        end = now or self.snapshots[-1].timestamp
        start = end - timedelta(days=days)
        buckets: dict[str, float] = {}
        for snapshot in self.snapshots:
            if snapshot.timestamp < start or key not in snapshot.values:
                continue
            buckets[snapshot.timestamp.astimezone(UTC).strftime("%Y-%m-%d")] = snapshot.values[key]
        return [buckets[key_day] for key_day in sorted(buckets)]
