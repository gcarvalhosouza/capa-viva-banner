from __future__ import annotations

from dataclasses import asdict, dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

from .storage import read_json, write_json

VALID_FORMATS = ("inteiro", "compacto", "decimal", "percentual")


@dataclass
class Metric:
    chave: str
    rotulo: str
    valor: float
    formato: str = "inteiro"
    cor: str | None = None
    meta: float | None = None
    sparkline: bool = False
    dias_tendencia: int = 7
    tags: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> Metric:
        chave = str(payload.get("chave", "")).strip()
        if not chave:
            raise ValueError("Metrica sem 'chave'")
        formato = str(payload.get("formato", "inteiro"))
        if formato not in VALID_FORMATS:
            raise ValueError(f"Formato invalido em '{chave}': {formato}")
        meta_raw = payload.get("meta")
        return cls(
            chave=chave,
            rotulo=str(payload.get("rotulo", chave)),
            valor=float(payload.get("valor", 0)),
            formato=formato,
            cor=payload.get("cor"),
            meta=float(meta_raw) if meta_raw is not None else None,
            sparkline=bool(payload.get("sparkline", False)),
            dias_tendencia=int(payload.get("dias_tendencia", 7)),
            tags=list(payload.get("tags", [])),
        )

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        if payload["cor"] is None:
            payload.pop("cor")
        if payload["meta"] is None:
            payload.pop("meta")
        return payload


def load_metrics(path: Path) -> list[Metric]:
    payload = read_json(path)
    if payload is None:
        return []
    items = payload.get("metricas", []) if isinstance(payload, dict) else payload
    if not isinstance(items, list):
        raise ValueError(f"Estrutura invalida em {path}")
    metrics = [Metric.from_dict(item) for item in items]
    seen: set[str] = set()
    for metric in metrics:
        if metric.chave in seen:
            raise ValueError(f"Metrica duplicada: {metric.chave}")
        seen.add(metric.chave)
    return metrics


def save_metrics(path: Path, metrics: list[Metric]) -> None:
    write_json(path, {"metricas": [metric.to_dict() for metric in metrics]})


def find_metric(metrics: list[Metric], chave: str) -> Metric | None:
    for metric in metrics:
        if metric.chave == chave:
            return metric
    return None


def _format_compact(value: float) -> str:
    units = ((1_000_000_000, "bi"), (1_000_000, "mi"), (1_000, "mil"))
    absolute = abs(value)
    for factor, suffix in units:
        if absolute >= factor:
            scaled = Decimal(str(value)) / Decimal(factor)
            text = str(scaled.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
            if "." in text:
                text = text.rstrip("0").rstrip(".")
            return f"{text.replace('.', ',')} {suffix}"
    return f"{value:.0f}".replace(".", ",")


def format_value(metric: Metric) -> str:
    if metric.formato == "compacto":
        return _format_compact(metric.valor)
    if metric.formato == "decimal":
        return f"{metric.valor:.1f}".replace(".", ",")
    if metric.formato == "percentual":
        return f"{metric.valor:.1f}%".replace(".", ",")
    return f"{int(round(metric.valor)):,}".replace(",", ".")


def format_delta(delta: float, reference: float) -> str:
    if reference == 0:
        return "+" if delta > 0 else ""
    percentage = (delta / abs(reference)) * 100
    sign = "+" if percentage >= 0 else ""
    return f"{sign}{percentage:.1f}%".replace(".", ",")
