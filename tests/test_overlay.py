from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from PIL import Image

from capa_viva.config import Colors, Config, ImageSettings, Profile
from capa_viva.library import LibraryImage, scan_library, select_background
from capa_viva.metrics import Metric
from capa_viva.overlay import (
    BackgroundSettings,
    BannerLayout,
    available_fields,
    build_context,
    load_layout,
    render_overlay_banner,
    resolve_text,
    save_layout,
)
from capa_viva.projects import Project, Timeline


def _config(root: Path) -> Config:
    return Config(
        profile=Profile(
            nome="Guilherme",
            titulo="Engenharia de Dados",
            localizacao="Brasil",
            linkedin_slug="guilherme",
        ),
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
        image=ImageSettings(largura=640, altura=160, fonte=None, fonte_regular=None),
        rodape="Capa gerada automaticamente",
        path=root / "config.toml",
        fuso_horario="America/Sao_Paulo",
    )


def _layout_payload() -> dict[str, object]:
    return {
        "versao": 1,
        "fundo": {
            "modo": "pasta",
            "imagem": "assets/imagens/a.png",
            "pasta": "assets/imagens",
            "ajuste": "cover",
            "posicao": "center",
            "desfoque": 0,
            "escurecer": 0.2,
            "gradiente": 0.3,
        },
        "camadas": [
            {
                "id": "titulo",
                "tipo": "texto",
                "rotulo": "Titulo",
                "texto": "{{nome}} — {{projetos.ativos}} ativos",
                "x": 0.06,
                "y": 0.2,
                "largura": 0.6,
                "tamanho": 0.18,
                "peso": "bold",
                "cor": "#FFFFFF",
                "alinhamento": "left",
                "sombra": True,
            },
            {
                "id": "marca",
                "tipo": "imagem",
                "rotulo": "Marca",
                "arquivo": "assets/elementos/marca.png",
                "x": 0.9,
                "y": 0.1,
                "largura": 0.05,
                "altura": 0.2,
            },
        ],
    }


def test_layout_validation_and_roundtrip(tmp_path: Path) -> None:
    layout = BannerLayout.from_payload(_layout_payload())
    target = tmp_path / "banner.json"
    save_layout(target, layout)
    loaded = load_layout(target)

    assert loaded.to_dict() == layout.to_dict()
    assert len(loaded.camadas) == 2
    assert loaded.fundo.modo == "pasta"

    invalid_examples = [
        {**_layout_payload(), "camadas": [{"id": "a", "tipo": "video"}]},
        {**_layout_payload(), "camadas": [{"id": "a", "tipo": "texto", "cor": "azul"}]},
        {**_layout_payload(), "camadas": [{"id": "a", "tipo": "texto", "x": 3}]},
        {
            **_layout_payload(),
            "camadas": [
                {"id": "a", "tipo": "texto", "texto": "um"},
                {"id": "a", "tipo": "texto", "texto": "dois"},
            ],
        },
        {**_layout_payload(), "camadas": [{"id": "a", "tipo": "imagem", "arquivo": "../fora.png"}]},
        {**_layout_payload(), "fundo": {"modo": "aleatorio"}},
    ]
    for payload in invalid_examples:
        with pytest.raises(ValueError):
            BannerLayout.from_payload(payload)


def test_resolve_dynamic_fields() -> None:
    config = _config(Path("/tmp"))
    metrics = [Metric(chave="linhas", rotulo="linhas analisadas", valor=1285000, formato="compacto")]
    timeline = Timeline(
        projetos=[
            Project(nome="Pipeline", etapa="ETL", inicio_offset=-1, fim_offset=3, progresso=70),
            Project(nome="Futuro", etapa="BI", inicio_offset=5, fim_offset=7, progresso=40),
        ]
    )
    now = datetime(2026, 12, 16, 14, 30, tzinfo=UTC)
    image = LibraryImage(arquivo="assets/imagens/a.png", titulo="Rede de Dados", descricao="Conexões")
    context = build_context(config, metrics, timeline, now, image, image_index=0, image_total=3)

    assert context["saudacao"] == "Boa tarde"
    assert context["data_hora"] == "16 dez 2026, 14:30"
    assert context["hora"] == "14:30"
    assert context["metricas.linhas"] == "1,29 mi"
    assert context["projetos.ativos"] == "1"
    assert context["projetos.total"] == "2"
    assert context["projetos.progresso_medio"] == "55"
    assert context["projetos.1.nome"] == "Pipeline"
    assert context["imagem.titulo"] == "Rede de Dados"
    assert context["imagem.indice"] == "1"
    assert resolve_text("{{nome}} — {{projetos.ativos}} ativos — {{desconhecido}}", context) == (
        "Guilherme — 1 ativos — "
    )
    keys = {item["chave"] for item in available_fields(context)}
    assert {"nome", "data_hora", "metricas.linhas", "projetos.ativos", "imagem.titulo"} <= keys


def test_scan_library_and_rotation(tmp_path: Path) -> None:
    images_dir = tmp_path / "assets" / "imagens"
    images_dir.mkdir(parents=True)
    for name in ("b.png", "a.png", "c.jpg"):
        Image.new("RGB", (32, 8), (10, 20, 30)).save(images_dir / name)
    catalog = tmp_path / "data" / "imagens.json"
    catalog.parent.mkdir(parents=True)
    catalog.write_text(
        '{"imagens": [{"arquivo": "assets/imagens/c.jpg", "titulo": "Primeira", "descricao": "d"}]}',
        encoding="utf-8",
    )

    library = scan_library(tmp_path, "assets/imagens", catalog)
    assert [item.arquivo for item in library] == [
        "assets/imagens/c.jpg",
        "assets/imagens/a.png",
        "assets/imagens/b.png",
    ]
    assert library[0].titulo == "Primeira"

    state = tmp_path / "banner-state.json"
    first, index, total = select_background("pasta", "", library, state, advance=True)
    assert first is not None and index == 0 and total == 3
    second, index, _ = select_background("pasta", "", library, state, advance=True)
    assert second is not None and second.arquivo == "assets/imagens/a.png" and index == 1
    third, index, _ = select_background("pasta", "", library, state, advance=True)
    assert third is not None and third.arquivo == "assets/imagens/b.png" and index == 2
    wrapped, index, _ = select_background("pasta", "", library, state, advance=True)
    assert wrapped is not None and wrapped.arquivo == "assets/imagens/c.jpg" and index == 0

    preview, index, _ = select_background("pasta", "", library, state, advance=False)
    assert preview is not None and preview.arquivo == "assets/imagens/a.png" and index == 1

    fixed, index, _ = select_background("fixa", "assets/imagens/b.png", library, state, advance=True)
    assert fixed is not None and fixed.arquivo == "assets/imagens/b.png" and index == 2


def test_render_overlay_banner_uses_image_and_layers(tmp_path: Path) -> None:
    assets = tmp_path / "assets"
    (assets / "imagens").mkdir(parents=True)
    (assets / "elementos").mkdir(parents=True)
    red = assets / "imagens" / "vermelha.png"
    blue = assets / "imagens" / "azul.png"
    Image.new("RGB", (320, 80), (200, 10, 10)).save(red)
    Image.new("RGB", (320, 80), (10, 10, 200)).save(blue)
    Image.new("RGBA", (20, 20), (255, 220, 0, 255)).save(assets / "elementos" / "marca.png")

    payload = _layout_payload()
    payload["fundo"] = {**payload["fundo"], "escurecer": 0, "gradiente": 0}  # type: ignore[dict-item]
    layout = BannerLayout.from_payload(payload)
    config = _config(tmp_path)
    context = {"nome": "Guilherme", "projetos.ativos": "2"}
    output_red = tmp_path / "red.png"
    output_blue = tmp_path / "blue.png"

    render_overlay_banner(config, layout, red, context, output_red, width=320, height=80, root=tmp_path)
    render_overlay_banner(config, layout, blue, context, output_blue, width=320, height=80, root=tmp_path)

    with Image.open(output_red) as first, Image.open(output_blue) as second:
        assert first.size == (320, 80)
        assert first.getpixel((2, 2)) == (200, 10, 10)
        assert second.getpixel((2, 2)) == (10, 10, 200)
        assert first.getpixel((2, 2)) != second.getpixel((2, 2))


def test_background_settings_defaults() -> None:
    settings = BackgroundSettings.from_payload({"modo": "fixa", "imagem": "assets/imagens/a.png"})
    assert settings.modo == "fixa"
    assert settings.pasta == "assets/imagens"
    assert settings.ajuste == "cover"
