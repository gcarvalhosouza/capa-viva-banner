from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

from PIL import Image

from capa_viva.config import Colors, Config, ImageSettings, Profile
from capa_viva.history import History
from capa_viva.metrics import Metric
from capa_viva.projects import Project, Timeline
from capa_viva.render import _is_light_background, render_banner


def _config() -> Config:
    return Config(
        profile=Profile(nome="Teste", titulo="Analise de Dados", localizacao="Brasil", linkedin_slug="teste"),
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


def test_render_banner_creates_png_with_expected_size(tmp_path: Path) -> None:
    metrics = [
        Metric(chave="linhas", rotulo="linhas analisadas", valor=1200, formato="compacto", sparkline=True),
        Metric(chave="projetos", rotulo="projetos", valor=4),
    ]
    history = History()
    now = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
    history.append(now, {"linhas": 1000, "projetos": 3})

    target = tmp_path / "banner.png"
    render_banner(_config(), metrics, history, target, now)

    assert target.exists()
    with Image.open(target) as image:
        assert image.size == (640, 160)
        assert image.format == "PNG"


def test_render_banner_uses_goal_progress(tmp_path: Path) -> None:
    metrics = [Metric(chave="meta", rotulo="meta anual", valor=50, formato="inteiro", meta=100)]
    target = tmp_path / "banner-meta.png"
    render_banner(_config(), metrics, History(), target)
    assert target.exists()


def test_render_timeline_light_theme(tmp_path: Path) -> None:
    config = replace(
        _config(),
        colors=Colors(
            fundo_inicio="#FFFFFF",
            fundo_fim="#F4F6F8",
            acento="#111111",
            acento_secundario="#6B7280",
            texto="#0A0A0A",
            texto_suave="#525252",
            positivo="#0F9D58",
            negativo="#D93025",
        ),
        image=ImageSettings(largura=1584, altura=396, fonte=None, fonte_regular=None),
    )
    timeline = Timeline(
        projetos=[
            Project(
                nome="Projeto A", etapa="ETL", inicio_offset=-1, fim_offset=3, progresso=72, cor="#111111"
            ),
            Project(nome="Projeto B", etapa="BI", inicio_offset=0, fim_offset=7, progresso=48, cor="#9CA3AF"),
        ]
    )
    target = tmp_path / "banner-timeline-light.png"
    now = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)

    render_banner(config, [], History(), target, now=now, timeline=timeline)

    assert _is_light_background(config)
    with Image.open(target) as image:
        assert image.size == (1584, 396)
        assert image.format == "PNG"
