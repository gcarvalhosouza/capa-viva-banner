from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from PIL import Image

from capa_viva.config import Colors, Config, ImageSettings, Profile
from capa_viva.history import History
from capa_viva.projects import Project, Timeline, timeline_from_payload
from capa_viva.render import render_banner


def test_timeline_window_is_one_day_before_and_seven_after() -> None:
    today = date(2026, 12, 14)
    timeline = timeline_from_payload(
        {
            "dias_antes": 1,
            "dias_depois": 7,
            "projetos": [
                {
                    "nome": "Pipeline",
                    "etapa": "ETL",
                    "inicio_offset": -1,
                    "fim_offset": 3,
                    "progresso": 50,
                    "cor": "#5EEAD4",
                },
                {
                    "nome": "Dashboard",
                    "etapa": "BI",
                    "inicio_offset": 0,
                    "fim_offset": 6,
                    "progresso": 20,
                },
            ],
        }
    )
    days = timeline.dates(today)

    assert len(days) == 9
    assert days[0] == date(2026, 12, 13)
    assert days[1] == today
    assert days[-1] == date(2026, 12, 21)
    assert timeline.active_counts(today) == [1, 2, 2, 2, 2, 1, 1, 1, 0]


def test_project_validation_rejects_invalid_values() -> None:
    with pytest.raises(ValueError):
        Project.from_dict({"nome": "X", "progresso": 150})
    with pytest.raises(ValueError):
        Project.from_dict({"nome": "X", "cor": "azul"})
    with pytest.raises(ValueError):
        Project.from_dict({"nome": "X", "inicio_offset": 5, "fim_offset": 2})
    with pytest.raises(ValueError):
        timeline_from_payload({"projetos": "invalido"})


def _config() -> Config:
    return Config(
        profile=Profile(nome="Teste", titulo="Dados", localizacao="Brasil", linkedin_slug=""),
        colors=Colors(
            fundo_inicio="#0B1020",
            fundo_fim="#17203A",
            acento="#5EEAD4",
            acento_secundario="#818CF8",
            texto="#F8FAFC",
            texto_suave="#94A3B8",
            positivo="#4ADE80",
            negativo="#FB7185",
        ),
        image=ImageSettings(largura=640, altura=160, fonte=None, fonte_regular=None),
        rodape="Capa gerada automaticamente",
        path=Path("config.toml"),
    )


def test_render_timeline_banner(tmp_path: Path) -> None:
    timeline = Timeline(
        projetos=[
            Project(
                nome="Pipeline",
                etapa="ETL",
                inicio_offset=-1,
                fim_offset=3,
                progresso=70,
                cor="#5EEAD4",
            ),
            Project(nome="Dashboard", etapa="BI", inicio_offset=0, fim_offset=6, progresso=40),
        ],
        dias_antes=1,
        dias_depois=7,
    )
    target = tmp_path / "timeline.png"
    now = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)
    render_banner(_config(), [], History(), target, now, timeline=timeline)

    assert target.exists()
    with Image.open(target) as image:
        assert image.size == (640, 160)
        assert image.format == "PNG"
