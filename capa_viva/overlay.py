from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

from .config import Config
from .library import LibraryImage, normalize_asset_path, resolve_asset
from .market import MarketSnapshot, build_market_context, market_field_entries
from .metrics import Metric, format_value
from .projects import Timeline
from .render import (
    MAX_OUTPUT_BYTES,
    MONTHS,
    FontSet,
    Scale,
    _gradient,
    _save_png_within_limit,
    _scale_for,
    hex_to_rgb,
    resolve_fonts,
)
from .storage import read_json, write_json

LAYOUT_VERSION = 1
MAX_LAYERS = 40
MAX_TEXT_LENGTH = 600
HEX_PATTERN = re.compile(r"^#[0-9a-fA-F]{6}$")
PLACEHOLDER_PATTERN = re.compile(r"\{\{\s*([a-zA-Z0-9_.\-]+)\s*\}\}")

WEEKDAYS_FULL = (
    "segunda-feira",
    "terça-feira",
    "quarta-feira",
    "quinta-feira",
    "sexta-feira",
    "sábado",
    "domingo",
)
MONTHS_FULL = (
    "janeiro",
    "fevereiro",
    "março",
    "abril",
    "maio",
    "junho",
    "julho",
    "agosto",
    "setembro",
    "outubro",
    "novembro",
    "dezembro",
)

FIELD_GROUPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Perfil", ("nome", "titulo", "localizacao", "rodape")),
    ("Data e hora", ("saudacao", "data_hora", "data", "hora", "dia_semana", "dia", "mes", "ano")),
    (
        "Projetos",
        ("projetos.ativos", "projetos.total", "projetos.progresso_medio"),
    ),
    (
        "Imagem atual",
        (
            "imagem.titulo",
            "imagem.descricao",
            "imagem.indice",
            "imagem.total",
            "imagem.arquivo",
        ),
    ),
)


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


def _as_float(value: Any, label: str, minimum: float, maximum: float, default: float) -> float:
    if value is None or value == "":
        return default
    try:
        number = float(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{label} deve ser um numero") from error
    if number < minimum or number > maximum:
        raise ValueError(f"{label} deve estar entre {minimum:g} e {maximum:g}")
    return number


def _as_bool(value: Any, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "sim", "yes", "on")
    return default


def _as_color(value: Any, label: str, default: str) -> str:
    text = _as_text(value, label)
    if not text:
        return default
    if not HEX_PATTERN.match(text):
        raise ValueError(f"{label} deve ser uma cor hexadecimal no formato #RRGGBB")
    return text.upper()


def _optional_color(value: Any, label: str) -> str:
    text = _as_text(value, label)
    if not text:
        return ""
    if not HEX_PATTERN.match(text):
        raise ValueError(f"{label} deve ser uma cor hexadecimal no formato #RRGGBB")
    return text.upper()


def _asset_path(value: Any, label: str) -> str:
    raw = _as_text(value, label)
    if not raw:
        return ""
    normalized = normalize_asset_path(raw)
    if not normalized:
        raise ValueError(f"{label} deve ser um caminho relativo dentro de assets/")
    return normalized


@dataclass
class BackgroundSettings:
    modo: str = "pasta"
    imagem: str = ""
    pasta: str = "assets/imagens"
    ajuste: str = "cover"
    posicao: str = "center"
    desfoque: float = 0.0
    escurecer: float = 0.25
    gradiente: float = 0.30
    matiz: float = 0.0
    saturacao: float = 1.0
    brilho: float = 1.0
    contraste: float = 1.0

    @classmethod
    def from_payload(cls, payload: Any) -> BackgroundSettings:
        data = _as_dict(payload if payload is not None else {}, "Fundo")
        modo = _as_text(data.get("modo"), "Modo do fundo", "pasta").lower()
        if modo not in ("pasta", "fixa"):
            raise ValueError("Modo do fundo deve ser 'pasta' ou 'fixa'")
        ajuste = _as_text(data.get("ajuste"), "Ajuste do fundo", "cover").lower()
        if ajuste not in ("cover", "contain"):
            raise ValueError("Ajuste do fundo deve ser 'cover' ou 'contain'")
        posicao = _as_text(data.get("posicao"), "Posicao do fundo", "center").lower()
        if posicao not in ("center", "top", "bottom"):
            raise ValueError("Posicao do fundo deve ser 'center', 'top' ou 'bottom'")
        return cls(
            modo=modo,
            imagem=_asset_path(data.get("imagem"), "Imagem do fundo"),
            pasta=_asset_path(data.get("pasta", "assets/imagens"), "Pasta da biblioteca") or "assets/imagens",
            ajuste=ajuste,
            posicao=posicao,
            desfoque=_as_float(data.get("desfoque"), "Desfoque", 0.0, 80.0, 0.0),
            escurecer=_as_float(data.get("escurecer"), "Escurecer", 0.0, 1.0, 0.25),
            gradiente=_as_float(data.get("gradiente"), "Gradiente", 0.0, 1.0, 0.30),
            matiz=_as_float(data.get("matiz"), "Matiz", -180.0, 180.0, 0.0),
            saturacao=_as_float(data.get("saturacao"), "Saturacao", 0.0, 2.0, 1.0),
            brilho=_as_float(data.get("brilho"), "Brilho", 0.2, 2.0, 1.0),
            contraste=_as_float(data.get("contraste"), "Contraste", 0.2, 2.0, 1.0),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "modo": self.modo,
            "imagem": self.imagem,
            "pasta": self.pasta,
            "ajuste": self.ajuste,
            "posicao": self.posicao,
            "desfoque": round(self.desfoque, 2),
            "escurecer": round(self.escurecer, 3),
            "gradiente": round(self.gradiente, 3),
            "matiz": round(self.matiz, 2),
            "saturacao": round(self.saturacao, 3),
            "brilho": round(self.brilho, 3),
            "contraste": round(self.contraste, 3),
        }


@dataclass
class TextLayer:
    id: str
    rotulo: str
    texto: str
    x: float
    y: float
    largura: float
    tamanho: float
    peso: str = "bold"
    cor: str = "#FFFFFF"
    alinhamento: str = "left"
    opacidade: float = 1.0
    maiusculas: bool = False
    altura_linha: float = 1.15
    espacamento: float = 0.0
    sombra: bool = True
    fundo: str = ""
    fundo_opacidade: float = 0.55
    raio: float = 0.035
    padding: float = 0.014
    tipo: str = field(default="texto", init=False)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "tipo": self.tipo,
            "rotulo": self.rotulo,
            "texto": self.texto,
            "x": round(self.x, 4),
            "y": round(self.y, 4),
            "largura": round(self.largura, 4),
            "tamanho": round(self.tamanho, 4),
            "peso": self.peso,
            "cor": self.cor,
            "alinhamento": self.alinhamento,
            "opacidade": round(self.opacidade, 3),
            "maiusculas": self.maiusculas,
            "altura_linha": round(self.altura_linha, 3),
            "espacamento": round(self.espacamento, 3),
            "sombra": self.sombra,
            "fundo": self.fundo,
            "fundo_opacidade": round(self.fundo_opacidade, 3),
            "raio": round(self.raio, 3),
            "padding": round(self.padding, 4),
        }


@dataclass
class ImageLayer:
    id: str
    rotulo: str
    arquivo: str
    x: float
    y: float
    largura: float
    altura: float = 0.0
    opacidade: float = 1.0
    matiz: float = 0.0
    saturacao: float = 1.0
    brilho: float = 1.0
    contraste: float = 1.0
    tipo: str = field(default="imagem", init=False)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "tipo": self.tipo,
            "rotulo": self.rotulo,
            "arquivo": self.arquivo,
            "x": round(self.x, 4),
            "y": round(self.y, 4),
            "largura": round(self.largura, 4),
            "altura": round(self.altura, 4),
            "opacidade": round(self.opacidade, 3),
            "matiz": round(self.matiz, 2),
            "saturacao": round(self.saturacao, 3),
            "brilho": round(self.brilho, 3),
            "contraste": round(self.contraste, 3),
        }


Layer = TextLayer | ImageLayer


def _layer_id(value: Any, fallback: str) -> str:
    text = _as_text(value, "Id da camada")
    if not text:
        return fallback
    cleaned = re.sub(r"[^a-zA-Z0-9_.\-]+", "-", text).strip("-")
    return cleaned or fallback


def _text_layer_from_payload(payload: dict[str, Any], fallback_id: str) -> TextLayer:
    texto = _as_text(payload.get("texto"), "Texto da camada", "")
    if len(texto) > MAX_TEXT_LENGTH:
        raise ValueError(f"Texto da camada excede {MAX_TEXT_LENGTH} caracteres")
    peso = _as_text(payload.get("peso"), "Peso da fonte", "bold").lower()
    if peso not in ("bold", "regular"):
        raise ValueError("Peso da fonte deve ser 'bold' ou 'regular'")
    alinhamento = _as_text(payload.get("alinhamento"), "Alinhamento", "left").lower()
    if alinhamento not in ("left", "center", "right"):
        raise ValueError("Alinhamento deve ser 'left', 'center' ou 'right'")
    rotulo = _as_text(payload.get("rotulo"), "Rotulo da camada") or texto[:28] or "Texto"
    return TextLayer(
        id=_layer_id(payload.get("id"), fallback_id),
        rotulo=rotulo,
        texto=texto,
        x=_as_float(payload.get("x"), "X da camada", -0.25, 1.25, 0.0),
        y=_as_float(payload.get("y"), "Y da camada", -0.25, 1.25, 0.0),
        largura=_as_float(payload.get("largura"), "Largura da camada", 0.01, 1.0, 0.5),
        tamanho=_as_float(payload.get("tamanho"), "Tamanho da fonte", 0.01, 0.8, 0.08),
        peso=peso,
        cor=_as_color(payload.get("cor"), "Cor do texto", "#FFFFFF"),
        alinhamento=alinhamento,
        opacidade=_as_float(payload.get("opacidade"), "Opacidade da camada", 0.0, 1.0, 1.0),
        maiusculas=_as_bool(payload.get("maiusculas"), False),
        altura_linha=_as_float(payload.get("altura_linha"), "Altura da linha", 0.8, 2.5, 1.15),
        espacamento=_as_float(payload.get("espacamento"), "Espacamento", 0.0, 0.5, 0.0),
        sombra=_as_bool(payload.get("sombra"), True),
        fundo=_optional_color(payload.get("fundo"), "Fundo da camada"),
        fundo_opacidade=_as_float(payload.get("fundo_opacidade"), "Opacidade do fundo", 0.0, 1.0, 0.55),
        raio=_as_float(payload.get("raio"), "Raio da pilula", 0.0, 0.5, 0.035),
        padding=_as_float(payload.get("padding"), "Padding da pilula", 0.0, 0.2, 0.014),
    )


def _image_layer_from_payload(payload: dict[str, Any], fallback_id: str) -> ImageLayer:
    arquivo = _asset_path(payload.get("arquivo"), "Arquivo da imagem")
    if not arquivo:
        raise ValueError("Camada de imagem sem arquivo")
    return ImageLayer(
        id=_layer_id(payload.get("id"), fallback_id),
        rotulo=_as_text(payload.get("rotulo"), "Rotulo da camada") or Path(arquivo).name,
        arquivo=arquivo,
        x=_as_float(payload.get("x"), "X da camada", -0.25, 1.25, 0.0),
        y=_as_float(payload.get("y"), "Y da camada", -0.25, 1.25, 0.0),
        largura=_as_float(payload.get("largura"), "Largura da camada", 0.005, 1.0, 0.1),
        altura=_as_float(payload.get("altura"), "Altura da camada", 0.0, 1.0, 0.0),
        opacidade=_as_float(payload.get("opacidade"), "Opacidade da camada", 0.0, 1.0, 1.0),
        matiz=_as_float(payload.get("matiz"), "Matiz", -180.0, 180.0, 0.0),
        saturacao=_as_float(payload.get("saturacao"), "Saturacao", 0.0, 2.0, 1.0),
        brilho=_as_float(payload.get("brilho"), "Brilho", 0.2, 2.0, 1.0),
        contraste=_as_float(payload.get("contraste"), "Contraste", 0.2, 2.0, 1.0),
    )


@dataclass
class BannerLayout:
    fundo: BackgroundSettings = field(default_factory=BackgroundSettings)
    camadas: list[Layer] = field(default_factory=list)
    versao: int = LAYOUT_VERSION

    @classmethod
    def from_payload(cls, payload: Any) -> BannerLayout:
        data = _as_dict(payload, "Layout do banner")
        fundo = BackgroundSettings.from_payload(data.get("fundo", {}))
        raw_layers = data.get("camadas", [])
        if not isinstance(raw_layers, list):
            raise ValueError("'camadas' deve ser uma lista")
        if len(raw_layers) > MAX_LAYERS:
            raise ValueError(f"Limite de {MAX_LAYERS} camadas")
        layers: list[Layer] = []
        seen: set[str] = set()
        for index, item in enumerate(raw_layers):
            entry = _as_dict(item, f"Camada {index + 1}")
            tipo = _as_text(entry.get("tipo"), f"Tipo da camada {index + 1}", "texto").lower()
            if tipo == "texto":
                layer: Layer = _text_layer_from_payload(entry, f"texto-{index + 1}")
            elif tipo == "imagem":
                layer = _image_layer_from_payload(entry, f"imagem-{index + 1}")
            else:
                raise ValueError(f"Tipo de camada invalido: {tipo}")
            if layer.id in seen:
                raise ValueError(f"Id de camada duplicado: {layer.id}")
            seen.add(layer.id)
            layers.append(layer)
        return cls(fundo=fundo, camadas=layers, versao=LAYOUT_VERSION)

    def to_dict(self) -> dict[str, Any]:
        return {
            "versao": self.versao,
            "fundo": self.fundo.to_dict(),
            "camadas": [layer.to_dict() for layer in self.camadas],
        }


def load_layout(path: Path) -> BannerLayout:
    if not path.exists():
        raise FileNotFoundError(f"Layout do banner nao encontrado: {path}")
    return BannerLayout.from_payload(read_json(path))


def save_layout(path: Path, layout: BannerLayout) -> None:
    write_json(path, layout.to_dict())


def _greeting(hour: int) -> str:
    if 5 <= hour < 12:
        return "Bom dia"
    if 12 <= hour < 18:
        return "Boa tarde"
    return "Boa noite"


def build_context(
    config: Config,
    metrics: list[Metric],
    timeline: Timeline | None,
    now: datetime,
    image: LibraryImage | None = None,
    image_index: int = 0,
    image_total: int = 0,
    market: MarketSnapshot | None = None,
) -> dict[str, str]:
    today = now.date()
    context: dict[str, str] = {
        "nome": config.profile.nome,
        "titulo": config.profile.titulo,
        "localizacao": config.profile.localizacao,
        "rodape": config.rodape,
        "saudacao": _greeting(now.hour),
        "data_hora": f"{now.day:02d} {MONTHS[now.month - 1]} {now.year}, {now:%H:%M}",
        "data": f"{now.day:02d}/{now.month:02d}/{now.year}",
        "hora": f"{now:%H:%M}",
        "dia_semana": WEEKDAYS_FULL[now.weekday()],
        "dia": str(now.day),
        "mes": MONTHS_FULL[now.month - 1],
        "ano": str(now.year),
    }
    for metric in metrics:
        prefix = f"metricas.{metric.chave}"
        context[prefix] = format_value(metric)
        context[f"{prefix}.rotulo"] = metric.rotulo
        context[f"{prefix}.valor"] = f"{metric.valor:g}"
    projects = timeline.projetos if timeline is not None else []
    active = sum(1 for project in projects if project.start_date(today) <= today <= project.end_date(today))
    average = sum(project.progresso for project in projects) / len(projects) if projects else 0.0
    context["projetos.total"] = str(len(projects))
    context["projetos.ativos"] = str(active)
    context["projetos.progresso_medio"] = f"{average:.0f}"
    for index, project in enumerate(projects[:12], start=1):
        prefix = f"projetos.{index}"
        context[f"{prefix}.nome"] = project.nome
        context[f"{prefix}.etapa"] = project.etapa
        context[f"{prefix}.progresso"] = f"{project.progresso:.0f}"
        is_active = project.start_date(today) <= today <= project.end_date(today)
        context[f"{prefix}.ativo"] = "sim" if is_active else "não"
    context["imagem.titulo"] = image.titulo if image else ""
    context["imagem.descricao"] = image.descricao if image else ""
    context["imagem.arquivo"] = Path(image.arquivo).name if image else ""
    context["imagem.caminho"] = image.arquivo if image else ""
    context["imagem.indice"] = str(image_index + 1) if image else ""
    context["imagem.total"] = str(image_total) if image else ""
    context.update(build_market_context(market, config.fuso_horario))
    return context


def resolve_text(template: str, context: dict[str, str]) -> str:
    return PLACEHOLDER_PATTERN.sub(lambda match: context.get(match.group(1), ""), template)


def available_fields(context: dict[str, str]) -> list[dict[str, str]]:
    fields: list[dict[str, str]] = []
    listed: set[str] = set()
    for group, keys in FIELD_GROUPS:
        for key in keys:
            listed.add(key)
            fields.append({"chave": key, "exemplo": context.get(key, ""), "grupo": group})
    for entry in market_field_entries(context):
        if entry["chave"] in listed:
            continue
        listed.add(entry["chave"])
        fields.append(entry)
    for key in sorted(context):
        if key in listed:
            continue
        if key.startswith("mercado."):
            continue
        if key.startswith("metricas.") and not key.endswith((".rotulo", ".valor")):
            fields.append({"chave": key, "exemplo": context[key], "grupo": "Métricas"})
        elif key.startswith("projetos.") and key.count(".") >= 2 and key.endswith(".nome"):
            fields.append({"chave": key, "exemplo": context[key], "grupo": "Projetos"})
    return fields


def _rgba(color: str, opacity: float) -> tuple[int, int, int, int]:
    red, green, blue = hex_to_rgb(color)
    return (red, green, blue, max(0, min(255, round(opacity * 255))))


def _measure_line(line: str, font: ImageFont.FreeTypeFont | ImageFont.ImageFont, tracking: float) -> float:
    if not line:
        return 0.0
    if tracking <= 0:
        return float(font.getlength(line))
    return float(sum(font.getlength(char) for char in line) + tracking * (len(line) - 1))


def _draw_line(
    draw: ImageDraw.ImageDraw,
    line: str,
    x: float,
    y: float,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    fill: tuple[int, ...],
    tracking: float,
) -> None:
    if tracking <= 0:
        draw.text((x, y), line, font=font, fill=fill)
        return
    cursor = x
    for char in line:
        draw.text((cursor, y), char, font=font, fill=fill)
        cursor += font.getlength(char) + tracking


def _break_word(
    word: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    max_width: float,
    tracking: float,
) -> list[str]:
    chunks: list[str] = []
    current = ""
    for char in word:
        candidate = current + char
        if current and _measure_line(candidate, font, tracking) > max_width:
            chunks.append(current)
            current = char
        else:
            current = candidate
    if current:
        chunks.append(current)
    return chunks or [""]


def _wrap_text(
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    max_width: float,
    tracking: float,
) -> list[str]:
    lines: list[str] = []
    for paragraph in text.split("\n"):
        if not paragraph.strip():
            lines.append("")
            continue
        words: list[str] = []
        for word in paragraph.split(" "):
            if _measure_line(word, font, tracking) <= max_width:
                words.append(word)
            else:
                words.extend(_break_word(word, font, max_width, tracking))
        current = ""
        for word in words:
            candidate = f"{current} {word}".strip() if current else word
            if not current or _measure_line(candidate, font, tracking) <= max_width:
                current = candidate
            else:
                lines.append(current)
                current = word
        if current:
            lines.append(current)
    return lines or [""]


def _composite_at(canvas: Image.Image, layer: Image.Image, left: int, top: int) -> None:
    canvas_width, canvas_height = canvas.size
    layer_width, layer_height = layer.size
    source_x = max(0, -left)
    source_y = max(0, -top)
    dest_x = max(0, left)
    dest_y = max(0, top)
    visible_width = min(layer_width - source_x, canvas_width - dest_x)
    visible_height = min(layer_height - source_y, canvas_height - dest_y)
    if visible_width <= 0 or visible_height <= 0:
        return
    if (source_x, source_y, visible_width, visible_height) != (0, 0, layer_width, layer_height):
        layer = layer.crop((source_x, source_y, source_x + visible_width, source_y + visible_height))
    canvas.alpha_composite(layer, (dest_x, dest_y))


def _draw_text_layer(
    canvas: Image.Image,
    layer: TextLayer,
    context: dict[str, str],
    fonts: FontSet,
    width: int,
    height: int,
) -> None:
    text = resolve_text(layer.texto, context)
    if layer.maiusculas:
        text = text.upper()
    if not text.strip():
        return
    draw = ImageDraw.Draw(canvas)
    font_size = max(1, round(layer.tamanho * height))
    font = fonts.bold(font_size) if layer.peso == "bold" else fonts.regular(font_size)
    box_x = round(layer.x * width)
    box_y = round(layer.y * height)
    box_width = max(1, round(layer.largura * width))
    padding = round(layer.padding * height) if layer.fundo else 0
    inner_x = box_x + padding
    inner_y = box_y + padding
    inner_width = max(1, box_width - padding * 2)
    tracking = layer.espacamento * font_size
    lines = _wrap_text(text, font, inner_width, tracking)
    line_height = max(1, round(font_size * layer.altura_linha))
    block_height = line_height * len(lines)
    pill_height = block_height + padding * 2

    if layer.fundo:
        radius = min(round(layer.raio * height), pill_height // 2)
        draw.rounded_rectangle(
            (box_x, box_y, box_x + box_width, box_y + pill_height),
            radius=max(0, radius),
            fill=_rgba(layer.fundo, layer.fundo_opacidade * layer.opacidade),
        )

    offsets: list[float] = []
    for line in lines:
        line_width = _measure_line(line, font, tracking)
        if layer.alinhamento == "center":
            offsets.append((inner_width - line_width) / 2)
        elif layer.alinhamento == "right":
            offsets.append(inner_width - line_width)
        else:
            offsets.append(0.0)

    if layer.sombra:
        shadow_pad = max(2, round(font_size * 0.18))
        shadow = Image.new(
            "RGBA",
            (inner_width + shadow_pad * 2, block_height + shadow_pad * 2),
            (0, 0, 0, 0),
        )
        shadow_draw = ImageDraw.Draw(shadow)
        shadow_alpha = max(0, min(255, round(180 * layer.opacidade)))
        for index, line in enumerate(lines):
            if not line:
                continue
            _draw_line(
                shadow_draw,
                line,
                shadow_pad + offsets[index],
                shadow_pad + index * line_height,
                font,
                (0, 0, 0, shadow_alpha),
                tracking,
            )
        blur_radius = max(1.0, font_size * 0.07)
        shadow = shadow.filter(ImageFilter.GaussianBlur(blur_radius))
        offset = max(1, round(font_size * 0.045))
        _composite_at(canvas, shadow, inner_x - shadow_pad + offset, inner_y - shadow_pad + offset)

    fill = _rgba(layer.cor, layer.opacidade)
    for index, line in enumerate(lines):
        if not line:
            continue
        _draw_line(
            draw,
            line,
            inner_x + offsets[index],
            inner_y + index * line_height,
            font,
            fill,
            tracking,
        )


def _apply_adjustments(
    image: Image.Image,
    matiz: float,
    saturacao: float,
    brilho: float,
    contraste: float,
) -> Image.Image:
    result = image.convert("RGB")
    if matiz:
        hsv = result.convert("HSV")
        hue, sat, val = hsv.split()
        shift = int(round(matiz / 360.0 * 256.0)) % 256
        if shift:
            hue = hue.point(lambda value: (value + shift) % 256)
        result = Image.merge("HSV", (hue, sat, val)).convert("RGB")
    if saturacao != 1.0:
        result = ImageEnhance.Color(result).enhance(saturacao)
    if brilho != 1.0:
        result = ImageEnhance.Brightness(result).enhance(brilho)
    if contraste != 1.0:
        result = ImageEnhance.Contrast(result).enhance(contraste)
    return result


def _draw_image_layer(
    canvas: Image.Image,
    layer: ImageLayer,
    root: Path,
    width: int,
    height: int,
) -> None:
    path = resolve_asset(root, layer.arquivo)
    if path is None or not path.is_file():
        return
    try:
        with Image.open(path) as source:
            source.load()
            image = source.convert("RGBA")
    except (OSError, ValueError):
        return
    if layer.matiz or layer.saturacao != 1.0 or layer.brilho != 1.0 or layer.contraste != 1.0:
        adjusted = _apply_adjustments(
            image.convert("RGB"),
            layer.matiz,
            layer.saturacao,
            layer.brilho,
            layer.contraste,
        )
        image = Image.merge("RGBA", (*adjusted.split(), image.getchannel("A")))
    target_width = max(1, round(layer.largura * width))
    if layer.altura > 0:
        target_height = max(1, round(layer.altura * height))
    else:
        target_height = max(1, round(target_width * image.height / max(1, image.width)))
    image = image.resize((target_width, target_height), Image.Resampling.LANCZOS)
    if layer.opacidade < 0.999:
        alpha = image.getchannel("A").point(lambda value: int(value * layer.opacidade))
        image.putalpha(alpha)
    left = round(layer.x * width)
    top = round(layer.y * height)
    _composite_at(canvas, image, left, top)


def _build_background(
    config: Config,
    fundo: BackgroundSettings,
    image_path: Path | None,
    width: int,
    height: int,
    scale: Scale,
) -> Image.Image:
    source_image: Image.Image | None = None
    if image_path is not None and image_path.is_file():
        try:
            with Image.open(image_path) as source:
                source.load()
                source_image = source.convert("RGB")
        except (OSError, ValueError):
            source_image = None

    if source_image is None:
        base = _gradient(
            width,
            height,
            hex_to_rgb(config.colors.fundo_inicio),
            hex_to_rgb(config.colors.fundo_fim),
        )
    elif fundo.ajuste == "cover":
        centering = {"center": (0.5, 0.5), "top": (0.5, 0.0), "bottom": (0.5, 1.0)}[fundo.posicao]
        base = ImageOps.fit(
            source_image,
            (width, height),
            method=Image.Resampling.LANCZOS,
            centering=centering,
        )
    else:
        base = Image.new("RGB", (width, height), hex_to_rgb(config.colors.fundo_inicio))
        ratio = min(width / max(1, source_image.width), height / max(1, source_image.height))
        target = (
            max(1, round(source_image.width * ratio)),
            max(1, round(source_image.height * ratio)),
        )
        contained = source_image.resize(target, Image.Resampling.LANCZOS)
        base.paste(contained, ((width - contained.width) // 2, (height - contained.height) // 2))

    if fundo.matiz or fundo.saturacao != 1.0 or fundo.brilho != 1.0 or fundo.contraste != 1.0:
        base = _apply_adjustments(
            base,
            fundo.matiz,
            fundo.saturacao,
            fundo.brilho,
            fundo.contraste,
        )

    if fundo.desfoque > 0:
        base = base.filter(ImageFilter.GaussianBlur(fundo.desfoque * scale.uniform))

    rgba = base.convert("RGBA")
    if fundo.escurecer > 0 or fundo.gradiente > 0:
        shading = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        shading_draw = ImageDraw.Draw(shading)
        for y in range(height):
            ratio = y / max(1, height - 1)
            gradient_alpha = fundo.gradiente * (ratio**1.5)
            alpha = round(max(fundo.escurecer, gradient_alpha) * 255)
            if alpha > 0:
                shading_draw.line([(0, y), (width, y)], fill=(0, 0, 0, alpha))
        rgba = Image.alpha_composite(rgba, shading)
    return rgba


def render_overlay_banner(
    config: Config,
    layout: BannerLayout,
    image_path: Path | None,
    context: dict[str, str],
    output_path: Path,
    *,
    width: int | None = None,
    height: int | None = None,
    root: Path | None = None,
) -> Path:
    target_width = width or config.image.largura
    target_height = height or config.image.altura
    assets_root = root or config.path.parent
    scale = _scale_for(target_width, target_height)
    base = _build_background(config, layout.fundo, image_path, target_width, target_height, scale)
    canvas = Image.new("RGBA", (target_width, target_height), (0, 0, 0, 0))
    fonts = resolve_fonts(config)
    for layer in layout.camadas:
        if isinstance(layer, TextLayer):
            _draw_text_layer(canvas, layer, context, fonts, target_width, target_height)
        else:
            _draw_image_layer(canvas, layer, assets_root, target_width, target_height)
    result = Image.alpha_composite(base, canvas).convert("RGB")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    _save_png_within_limit(result, output_path, MAX_OUTPUT_BYTES)
    return output_path


def layout_info(
    layout: BannerLayout,
    context: dict[str, str],
    image: LibraryImage | None,
    image_index: int,
    image_total: int,
    generated_at: datetime,
) -> dict[str, Any]:
    layers: list[dict[str, Any]] = []
    for layer in layout.camadas:
        entry: dict[str, Any] = {"id": layer.id, "tipo": layer.tipo, "rotulo": layer.rotulo}
        if isinstance(layer, TextLayer):
            entry["modelo"] = layer.texto
            entry["texto"] = resolve_text(layer.texto, context)
        else:
            entry["arquivo"] = layer.arquivo
        layers.append(entry)
    return {
        "gerado_em": generated_at.isoformat(timespec="seconds"),
        "fuso_horario": str(generated_at.tzinfo),
        "imagem": {
            "arquivo": image.arquivo if image else "",
            "titulo": image.titulo if image else "",
            "descricao": image.descricao if image else "",
            "indice": image_index + 1 if image else 0,
            "total": image_total,
        },
        "camadas": layers,
        "campos": context,
    }
