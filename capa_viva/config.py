from __future__ import annotations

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


@dataclass(frozen=True)
class Config:
    profile: Profile
    colors: Colors
    image: ImageSettings
    rodape: str
    path: Path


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
    )
    rodape = str(data.get("rodape", "Capa gerada automaticamente"))
    return Config(profile=profile, colors=colors, image=image, rodape=rodape, path=path)
