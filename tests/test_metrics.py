from __future__ import annotations

import json
from pathlib import Path

from capa_viva.metrics import Metric, format_delta, format_value, load_metrics, save_metrics
from capa_viva.storage import read_json, write_json


def test_write_json_is_atomic_and_readable(tmp_path: Path) -> None:
    target = tmp_path / "nested" / "payload.json"
    write_json(target, {"valor": 1})
    assert read_json(target) == {"valor": 1}
    assert json.loads(target.read_text(encoding="utf-8"))["valor"] == 1


def test_save_and_load_metrics_roundtrip(tmp_path: Path) -> None:
    target = tmp_path / "metricas.json"
    metrics = [
        Metric(chave="linhas", rotulo="linhas", valor=1500, formato="compacto"),
        Metric(chave="projetos", rotulo="projetos", valor=3),
    ]
    save_metrics(target, metrics)
    loaded = load_metrics(target)
    assert [metric.chave for metric in loaded] == ["linhas", "projetos"]
    assert loaded[0].valor == 1500


def test_load_metrics_missing_file_returns_empty(tmp_path: Path) -> None:
    assert load_metrics(tmp_path / "ausente.json") == []


def test_format_value_uses_compact_units() -> None:
    assert format_value(Metric(chave="a", rotulo="a", valor=1_285_000, formato="compacto")) == "1,29 mi"
    assert format_value(Metric(chave="b", rotulo="b", valor=1250, formato="compacto")) == "1,25 mil"
    assert format_value(Metric(chave="c", rotulo="c", valor=1234567, formato="inteiro")) == "1.234.567"
    assert format_value(Metric(chave="d", rotulo="d", valor=12.5, formato="decimal")) == "12,5"


def test_format_delta_uses_percentage() -> None:
    assert format_delta(50, 200) == "+25,0%"
    assert format_delta(-50, 200) == "-25,0%"
