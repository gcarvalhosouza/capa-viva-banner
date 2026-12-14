from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from .storage import read_json, write_json

COLOR_PATTERN = re.compile(r"^#[0-9a-fA-F]{6}$")


def _parse_int(value: Any, label: str, minimum: int, maximum: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{label} deve ser um numero inteiro") from error
    if number < minimum or number > maximum:
        raise ValueError(f"{label} deve estar entre {minimum} e {maximum}")
    return number


def _parse_offset(value: Any, label: str) -> int:
    return _parse_int(value, label, -365, 365)


def _parse_iso_date(value: str, label: str) -> str:
    if not value:
        return ""
    try:
        date.fromisoformat(value)
    except ValueError as error:
        raise ValueError(f"{label} invalida (use AAAA-MM-DD): {value}") from error
    return value


@dataclass
class Project:
    nome: str
    etapa: str = ""
    inicio: str = ""
    fim: str = ""
    inicio_offset: int = 0
    fim_offset: int = 0
    progresso: float = 0.0
    cor: str | None = None

    @classmethod
    def from_dict(cls, payload: Any) -> Project:
        if not isinstance(payload, dict):
            raise ValueError("Projeto invalido: esperado um objeto JSON")
        nome = str(payload.get("nome", "")).strip()
        if not nome:
            raise ValueError("Projeto sem nome")
        etapa = str(payload.get("etapa", "") or "").strip()
        inicio = _parse_iso_date(str(payload.get("inicio", "") or "").strip(), f"Data de inicio ({nome})")
        fim = _parse_iso_date(str(payload.get("fim", "") or "").strip(), f"Data de fim ({nome})")
        inicio_offset = _parse_offset(payload.get("inicio_offset", 0), f"Inicio em dias ({nome})")
        fim_offset = _parse_offset(payload.get("fim_offset", 0), f"Fim em dias ({nome})")
        try:
            progresso = float(payload.get("progresso", 0))
        except (TypeError, ValueError) as error:
            raise ValueError(f"Progresso invalido ({nome})") from error
        if progresso < 0 or progresso > 100:
            raise ValueError(f"Progresso de '{nome}' deve estar entre 0 e 100")
        cor_raw = payload.get("cor")
        cor: str | None = None
        if isinstance(cor_raw, str) and cor_raw.strip():
            cleaned = cor_raw.strip()
            if not COLOR_PATTERN.match(cleaned):
                raise ValueError(f"Cor invalida em '{nome}': use #RRGGBB")
            cor = cleaned.upper()
        project = cls(
            nome=nome,
            etapa=etapa,
            inicio=inicio,
            fim=fim,
            inicio_offset=inicio_offset,
            fim_offset=fim_offset,
            progresso=progresso,
            cor=cor,
        )
        today = date.today()
        if project.start_date(today) > project.end_date(today):
            raise ValueError(f"Projeto '{nome}': fim anterior ao inicio")
        return project

    def start_date(self, today: date) -> date:
        return date.fromisoformat(self.inicio) if self.inicio else today + timedelta(days=self.inicio_offset)

    def end_date(self, today: date) -> date:
        return date.fromisoformat(self.fim) if self.fim else today + timedelta(days=self.fim_offset)

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "nome": self.nome,
            "etapa": self.etapa,
            "inicio_offset": self.inicio_offset,
            "fim_offset": self.fim_offset,
            "progresso": round(self.progresso, 2),
        }
        if self.inicio:
            payload["inicio"] = self.inicio
        if self.fim:
            payload["fim"] = self.fim
        if self.cor:
            payload["cor"] = self.cor
        return payload


@dataclass
class Timeline:
    projetos: list[Project] = field(default_factory=list)
    dias_antes: int = 1
    dias_depois: int = 7

    def dates(self, today: date) -> list[date]:
        start = today - timedelta(days=self.dias_antes)
        total = self.dias_antes + self.dias_depois + 1
        return [start + timedelta(days=index) for index in range(total)]

    def active_counts(self, today: date) -> list[int]:
        days = self.dates(today)
        counts: list[int] = []
        for day in days:
            counts.append(
                sum(
                    1
                    for project in self.projetos
                    if project.start_date(today) <= day <= project.end_date(today)
                )
            )
        return counts

    def to_payload(self) -> dict[str, Any]:
        return {
            "dias_antes": self.dias_antes,
            "dias_depois": self.dias_depois,
            "projetos": [project.to_dict() for project in self.projetos],
        }


def timeline_from_payload(payload: Any) -> Timeline:
    if not isinstance(payload, dict):
        raise ValueError("Arquivo de projetos invalido: esperado um objeto JSON")
    dias_antes = _parse_int(payload.get("dias_antes", 1), "dias_antes", 0, 30)
    dias_depois = _parse_int(payload.get("dias_depois", 7), "dias_depois", 1, 60)
    raw_projects = payload.get("projetos", [])
    if not isinstance(raw_projects, list):
        raise ValueError("'projetos' deve ser uma lista")
    if len(raw_projects) > 12:
        raise ValueError("Limite de 12 projetos cadastrados")
    projects = [Project.from_dict(item) for item in raw_projects]
    return Timeline(projetos=projects, dias_antes=dias_antes, dias_depois=dias_depois)


def load_timeline(path: Path) -> Timeline:
    payload = read_json(path)
    if payload is None:
        return Timeline()
    return timeline_from_payload(payload)


def save_timeline(path: Path, timeline: Timeline) -> None:
    write_json(path, timeline.to_payload())
