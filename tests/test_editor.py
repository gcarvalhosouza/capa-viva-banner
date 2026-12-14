from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from capa_viva.config import load_config
from capa_viva.editor import (
    config_to_state,
    render_preview,
    save_editor_state,
    state_to_config,
)
from capa_viva.metrics import load_metrics


def _state(tmp_path: Path) -> dict[str, Any]:
    background = tmp_path / "bg.png"
    Image.new("RGB", (64, 16), (200, 30, 30)).save(background)
    return {
        "rodape": "Rodape de teste",
        "fuso_horario": "America/Sao_Paulo",
        "perfil": {
            "nome": "Guilherme",
            "titulo": "Dados",
            "localizacao": "Brasil",
            "linkedin_slug": "guilherme",
        },
        "imagem": {
            "largura": 640,
            "altura": 160,
            "fonte": "",
            "fonte_regular": "",
            "fundo_imagem": "bg.png",
            "fundo_opacidade": 0.5,
        },
        "cores": {
            "fundo_inicio": "#0B1020",
            "fundo_fim": "#17203A",
            "acento": "#5EEAD4",
            "acento_secundario": "#818CF8",
            "texto": "#F8FAFC",
            "texto_suave": "#94A3B8",
            "positivo": "#4ADE80",
            "negativo": "#FB7185",
        },
        "metricas": [
            {
                "chave": "linhas",
                "rotulo": "linhas analisadas",
                "valor": 1000,
                "formato": "compacto",
                "sparkline": True,
                "dias_tendencia": 7,
            },
            {"chave": "meta", "rotulo": "meta", "valor": 50, "formato": "inteiro", "meta": 100},
        ],
    }


def test_editor_state_roundtrip_and_save(tmp_path: Path) -> None:
    config_path = tmp_path / "config.toml"
    metrics_path = tmp_path / "metricas.json"

    config, metrics = save_editor_state(_state(tmp_path), config_path, metrics_path)
    loaded = load_config(config_path)
    loaded_metrics = load_metrics(metrics_path)

    assert loaded.profile.nome == "Guilherme"
    assert loaded.fuso_horario == "America/Sao_Paulo"
    assert loaded.image.fundo_imagem == "bg.png"
    assert loaded.image.fundo_opacidade == 0.5
    assert loaded.colors.acento == "#5EEAD4"
    assert [metric.chave for metric in loaded_metrics] == ["linhas", "meta"]
    assert config_to_state(loaded, loaded_metrics)["imagem"]["fundo_imagem"] == "bg.png"
    assert metrics[0].valor == 1000


def test_editor_rejects_invalid_inputs(tmp_path: Path) -> None:
    state = _state(tmp_path)
    state["metricas"].append(dict(state["metricas"][0]))
    with pytest.raises(ValueError):
        state_to_config(state, tmp_path / "config.toml")

    bad_color = _state(tmp_path)
    bad_color["cores"]["acento"] = "azul"
    with pytest.raises(ValueError):
        state_to_config(bad_color, tmp_path / "config.toml")

    bad_background = _state(tmp_path)
    bad_background["imagem"]["fundo_imagem"] = "../fora.png"
    with pytest.raises(ValueError):
        state_to_config(bad_background, tmp_path / "config.toml")

    bad_opacity = _state(tmp_path)
    bad_opacity["imagem"]["fundo_opacidade"] = 1.5
    with pytest.raises(ValueError):
        state_to_config(bad_opacity, tmp_path / "config.toml")


def test_render_preview_applies_background_image(tmp_path: Path) -> None:
    config_path = tmp_path / "config.toml"
    history_path = tmp_path / "historico.json"
    output_with_bg = tmp_path / "com-fundo.png"
    state = _state(tmp_path)
    render_preview(state, config_path, history_path, output_with_bg)

    state_without_bg = _state(tmp_path)
    state_without_bg["imagem"]["fundo_imagem"] = ""
    output_without_bg = tmp_path / "sem-fundo.png"
    render_preview(state_without_bg, config_path, history_path, output_without_bg)

    with Image.open(output_with_bg) as with_bg, Image.open(output_without_bg) as without_bg:
        assert with_bg.size == (640, 160)
        assert with_bg.getpixel((4, 4)) != without_bg.getpixel((4, 4))


def test_render_preview_downscales_8k_state(tmp_path: Path) -> None:
    config_path = tmp_path / "config.toml"
    history_path = tmp_path / "historico.json"
    output = tmp_path / "preview.png"
    state = _state(tmp_path)
    state["imagem"]["largura"] = 7680
    state["imagem"]["altura"] = 1920

    render_preview(state, config_path, history_path, output)

    with Image.open(output) as preview:
        assert preview.size == (1584, 396)
