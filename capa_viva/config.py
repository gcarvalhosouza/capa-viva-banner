from __future__ import annotations

import json
import os
import tempfile
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DEFAULT_COLORS: dict[str, str] = {
    "fundo_inicio": "#0B1020",
    "fundo_fim": "#17203A",
    "acento": "#5EEAD4",
    "acento_secundario": "#818CF8",
    "texto": "#F8FAFC",
    "texto_suave": "#94A3B8",
    "positivo": "#4ADE80",
    "negativo": "#FB7185",
}

DEFAULT_IMAGE: dict[str, Any] = {
    "largura": 1584,
    "altura": 396,
    "fonte": None,
    "fonte_regular": None,
    "fundo_imagem": "",
    "fundo_opacidade": 0.35,
}


@dataclass(frozen=True)
class Profile:
    nome: str
    titulo: str
    localizacao: str
    linkedin_slug: str


@dataclass(frozen=True)
class Colors:
    fundo_inicio: str
    fundo_fim: str
    acento: str
    acento_secundario: str
    texto: str
    texto_suave: str
    positivo: str
    negativo: str


@dataclass(frozen=True)
class ImageSettings:
    largura: int
    altura: int
    fonte: str | None
    fonte_regular: str | None
    fundo_imagem: str = ""
    fundo_opacidade: float = 0.35


@dataclass(frozen=True)
class Config:
    profile: Profile
    colors: Colors
    image: ImageSettings
    rodape: str
    path: Path
    fuso_horario: str = "America/Sao_Paulo"


def _section(data: dict[str, Any], name: str) -> dict[str, Any]:
    value = data.get(name, {})
    if not isinstance(value, dict):
        raise ValueError(f"Secao invalida no config.toml: [{name}]")
    return value


def load_config(path: Path) -> Config:
    if not path.exists():
        raise FileNotFoundError(f"Configuracao nao encontrada: {path}")
    with path.open("rb") as handle:
        data = tomllib.load(handle)

    profile_data = _section(data, "perfil")
    colors_data = {**DEFAULT_COLORS, **_section(data, "cores")}
    image_data = {**DEFAULT_IMAGE, **_section(data, "imagem")}

    profile = Profile(
        nome=str(profile_data.get("nome", "Seu Nome")),
        titulo=str(profile_data.get("titulo", "Analise de Dados e Automacao")),
        localizacao=str(profile_data.get("localizacao", "")),
        linkedin_slug=str(profile_data.get("linkedin_slug", "")),
    )
    colors = Colors(**colors_data)
    image = ImageSettings(
        largura=int(image_data["largura"]),
        altura=int(image_data["altura"]),
        fonte=image_data.get("fonte"),
        fonte_regular=image_data.get("fonte_regular"),
        fundo_imagem=str(image_data.get("fundo_imagem") or ""),
        fundo_opacidade=max(0.0, min(1.0, float(image_data.get("fundo_opacidade", 0.35)))),
    )
    rodape = str(data.get("rodape", "Capa gerada automaticamente"))
    fuso_horario = str(data.get("fuso_horario") or "America/Sao_Paulo")
    return Config(
        profile=profile,
        colors=colors,
        image=image,
        rodape=rodape,
        path=path,
        fuso_horario=fuso_horario,
    )


def _toml_string(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def save_config(config: Config) -> None:
    lines = [
        f"rodape = {_toml_string(config.rodape)}",
        f"fuso_horario = {_toml_string(config.fuso_horario)}",
        "",
        "[perfil]",
        f"nome = {_toml_string(config.profile.nome)}",
        f"titulo = {_toml_string(config.profile.titulo)}",
        f"localizacao = {_toml_string(config.profile.localizacao)}",
        f"linkedin_slug = {_toml_string(config.profile.linkedin_slug)}",
        "",
        "[imagem]",
        f"largura = {config.image.largura}",
        f"altura = {config.image.altura}",
        f"fonte = {_toml_string(config.image.fonte or '')}",
        f"fonte_regular = {_toml_string(config.image.fonte_regular or '')}",
        f"fundo_imagem = {_toml_string(config.image.fundo_imagem)}",
        f"fundo_opacidade = {config.image.fundo_opacidade:.2f}",
        "",
        "[cores]",
        f"fundo_inicio = {_toml_string(config.colors.fundo_inicio)}",
        f"fundo_fim = {_toml_string(config.colors.fundo_fim)}",
        f"acento = {_toml_string(config.colors.acento)}",
        f"acento_secundario = {_toml_string(config.colors.acento_secundario)}",
        f"texto = {_toml_string(config.colors.texto)}",
        f"texto_suave = {_toml_string(config.colors.texto_suave)}",
        f"positivo = {_toml_string(config.colors.positivo)}",
        f"negativo = {_toml_string(config.colors.negativo)}",
    ]
    text = "\n".join(lines) + "\n"
    config.path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        dir=config.path.parent,
        prefix=f".{config.path.name}.",
        suffix=".tmp",
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(temporary_name, config.path)
    except BaseException:
        Path(temporary_name).unlink(missing_ok=True)
        raise
