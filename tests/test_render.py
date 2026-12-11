from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from PIL import Image

from capa_viva.config import Colors, Config, ImageSettings, Profile
from capa_viva.history import History
from capa_viva.metrics import Metric
from capa_viva.render import render_banner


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
