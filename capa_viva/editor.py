from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path
from typing import Any

from .clock import now_in_timezone
from .config import DEFAULT_COLORS, Colors, Config, ImageSettings, Profile, save_config
from .history import History
from .metrics import Metric, save_metrics
from .projects import Timeline
from .render import render_banner

COLOR_PATTERN = re.compile(r"^#[0-9a-fA-F]{6}$")


def _as_dict(value: Any, label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{label} invalido")
    return value


def _as_text(value: Any, label: str, default: str = "") -> str:
    if value is None:
        return default
    if not isinstance(value, (str, int, float)):
        raise ValueError(f"{label} invalido")
    return str(value).strip()


def _as_int(value: Any, label: str, minimum: int, maximum: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{label} deve ser um numero inteiro") from error
    if number < minimum or number > maximum:
        raise ValueError(f"{label} deve estar entre {minimum} e {maximum}")
    return number


def _as_float(value: Any, label: str, minimum: float, maximum: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{label} deve ser um numero") from error
    if number < minimum or number > maximum:
        raise ValueError(f"{label} deve estar entre {minimum} e {maximum}")
    return number


def _validate_color(value: Any, label: str) -> str:
    text = _as_text(value, label)
    if not COLOR_PATTERN.match(text):
        raise ValueError(f"{label} deve ser uma cor hexadecimal no formato #RRGGBB")
    return text.upper()


def _validate_background(raw_path: str, config_path: Path) -> str:
    if not raw_path:
        return ""
    candidate = Path(raw_path)
    if candidate.is_absolute() or ".." in candidate.parts:
        raise ValueError("Caminho da imagem de fundo invalido")
    if not (config_path.parent / candidate).is_file():
        raise ValueError(f"Imagem de fundo nao encontrada: {raw_path}")
    return candidate.as_posix()


def _parse_metrics(raw_metrics: Any) -> list[Metric]:
    if not isinstance(raw_metrics, list):
        raise ValueError("'metricas' deve ser uma lista")
    if len(raw_metrics) > 12:
        raise ValueError("Limite de 12 indicadores cadastrados")
    metrics: list[Metric] = []
    seen: set[str] = set()
    for index, item in enumerate(raw_metrics):
        label = f"Indicador {index + 1}"
        payload = _as_dict(item, label)
        try:
            metric = Metric.from_dict(payload)
        except (TypeError, ValueError) as error:
            raise ValueError(f"{label}: {error}") from error
        if metric.chave in seen:
            raise ValueError(f"Chave duplicada: {metric.chave}")
        seen.add(metric.chave)
        if metric.dias_tendencia < 1:
            raise ValueError(f"{label}: 'dias_tendencia' deve ser pelo menos 1")
        if metric.meta is not None and metric.meta <= 0:
            raise ValueError(f"{label}: 'meta' deve ser maior que zero")
        if metric.cor is not None:
            metric.cor = _validate_color(metric.cor, f"{label}: cor")
        metrics.append(metric)
    return metrics


def state_to_config(payload: Any, config_path: Path) -> tuple[Config, list[Metric]]:
    data = _as_dict(payload, "Estado do editor")
    profile_data = _as_dict(data.get("perfil", {}), "Perfil")
    colors_data = {**DEFAULT_COLORS, **_as_dict(data.get("cores", {}), "Cores")}
    image_data = _as_dict(data.get("imagem", {}), "Imagem")

    profile = Profile(
        nome=_as_text(profile_data.get("nome"), "Nome"),
        titulo=_as_text(profile_data.get("titulo"), "Titulo"),
        localizacao=_as_text(profile_data.get("localizacao"), "Localizacao"),
        linkedin_slug=_as_text(profile_data.get("linkedin_slug"), "LinkedIn slug"),
    )
    colors = Colors(
        fundo_inicio=_validate_color(colors_data["fundo_inicio"], "Cor fundo inicio"),
        fundo_fim=_validate_color(colors_data["fundo_fim"], "Cor fundo fim"),
        acento=_validate_color(colors_data["acento"], "Cor de acento"),
        acento_secundario=_validate_color(colors_data["acento_secundario"], "Cor de acento secundaria"),
        texto=_validate_color(colors_data["texto"], "Cor do texto"),
        texto_suave=_validate_color(colors_data["texto_suave"], "Cor do texto suave"),
        positivo=_validate_color(colors_data["positivo"], "Cor positiva"),
        negativo=_validate_color(colors_data["negativo"], "Cor negativa"),
    )
    background = _validate_background(_as_text(image_data.get("fundo_imagem"), "Fundo"), config_path)
    image = ImageSettings(
        largura=_as_int(image_data.get("largura", 7680), "Largura", 320, 8000),
        altura=_as_int(image_data.get("altura", 1920), "Altura", 120, 4500),
        fonte=_as_text(image_data.get("fonte"), "Fonte") or None,
        fonte_regular=_as_text(image_data.get("fonte_regular"), "Fonte regular") or None,
        fundo_imagem=background,
        fundo_opacidade=_as_float(image_data.get("fundo_opacidade", 0.35), "Opacidade do fundo", 0.0, 1.0),
    )
    metrics = _parse_metrics(data.get("metricas", []))
    config = Config(
        profile=profile,
        colors=colors,
        image=image,
        rodape=_as_text(data.get("rodape"), "Rodape"),
        path=config_path,
        fuso_horario=_as_text(data.get("fuso_horario"), "Fuso horario", "America/Sao_Paulo")
        or "America/Sao_Paulo",
    )
    return config, metrics


def config_to_state(config: Config, metrics: list[Metric]) -> dict[str, Any]:
    return {
        "rodape": config.rodape,
        "fuso_horario": config.fuso_horario,
        "perfil": {
            "nome": config.profile.nome,
            "titulo": config.profile.titulo,
            "localizacao": config.profile.localizacao,
            "linkedin_slug": config.profile.linkedin_slug,
        },
        "imagem": {
            "largura": config.image.largura,
            "altura": config.image.altura,
            "fonte": config.image.fonte or "",
            "fonte_regular": config.image.fonte_regular or "",
            "fundo_imagem": config.image.fundo_imagem,
            "fundo_opacidade": config.image.fundo_opacidade,
        },
        "cores": {
            "fundo_inicio": config.colors.fundo_inicio,
            "fundo_fim": config.colors.fundo_fim,
            "acento": config.colors.acento,
            "acento_secundario": config.colors.acento_secundario,
            "texto": config.colors.texto,
            "texto_suave": config.colors.texto_suave,
            "positivo": config.colors.positivo,
            "negativo": config.colors.negativo,
        },
        "metricas": [metric.to_dict() for metric in metrics],
    }


def save_editor_state(payload: Any, config_path: Path, metrics_path: Path) -> tuple[Config, list[Metric]]:
    config, metrics = state_to_config(payload, config_path)
    save_config(config)
    save_metrics(metrics_path, metrics)
    return config, metrics


def render_preview(
    payload: Any,
    config_path: Path,
    history_path: Path,
    output_path: Path,
    timeline: Timeline | None = None,
) -> Path:
    config, metrics = state_to_config(payload, config_path)
    history = History.load(history_path)
    preview_width = min(1584, config.image.largura)
    if preview_width < config.image.largura:
        ratio = preview_width / config.image.largura
        preview_image = replace(
            config.image,
            largura=preview_width,
            altura=max(1, int(round(config.image.altura * ratio))),
        )
        config = replace(config, image=preview_image)
    return render_banner(
        config,
        metrics,
        history,
        output_path,
        now_in_timezone(config.fuso_horario),
        timeline=timeline,
    )
