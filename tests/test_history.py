from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from capa_viva.history import History


def test_reference_uses_snapshot_older_than_cutoff() -> None:
    now = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
    history = History()
    history.append(now - timedelta(days=20), {"linhas": 100})
    history.append(now - timedelta(days=3), {"linhas": 140})
    assert history.reference("linhas", 7, now) == 100
    assert history.delta("linhas", 7, now) == (40, 100)


def test_reference_falls_back_to_first_snapshot() -> None:
    now = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
    history = History()
    history.append(now - timedelta(hours=5), {"linhas": 50})
    assert history.reference("linhas", 7, now) == 50


def test_daily_series_keeps_last_value_per_day() -> None:
    now = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
    history = History()
    history.append(now - timedelta(days=2, hours=3), {"linhas": 10})
    history.append(now - timedelta(days=2), {"linhas": 20})
    history.append(now - timedelta(days=1), {"linhas": 30})
    series = history.daily_series("linhas", days=30, now=now)
    assert series == [20, 30]


def test_save_and_load_history(tmp_path: Path) -> None:
    now = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
    history = History()
    history.append(now, {"linhas": 10})
    target = tmp_path / "historico.json"
    history.save(target)
    loaded = History.load(target)
    assert len(loaded.snapshots) == 1
    assert loaded.snapshots[0].values["linhas"] == 10
