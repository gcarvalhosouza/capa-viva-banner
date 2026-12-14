from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from .clock import now_in_timezone
from .config import Config
from .history import History
from .metrics import Metric, format_delta, format_value

BOLD_CANDIDATES = (
    "C:/Windows/Fonts/segoeuib.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
    "/Library/Fonts/Arial Bold.ttf",
)

REGULAR_CANDIDATES = (
    "C:/Windows/Fonts/segoeui.ttf",
    "C:/Windows/Fonts/arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
    "/Library/Fonts/Arial.ttf",
)

MONTHS = (
    "jan",
    "fev",
    "mar",
    "abr",
    "mai",
    "jun",
    "jul",
    "ago",
    "set",
    "out",
    "nov",
    "dez",
)

DESIGN_WIDTH = 1584
DESIGN_HEIGHT = 396
MAX_OUTPUT_BYTES = 7_000_000


@dataclass(frozen=True)
class Scale:
    sx: float
    sy: float
    uniform: float

    def x(self, value: float) -> float:
        return value * self.sx

    def y(self, value: float) -> float:
        return value * self.sy

    def u(self, value: float) -> int:
        return max(1, int(round(value * self.uniform)))


def _scale_for(width: int, height: int) -> Scale:
    sx = width / DESIGN_WIDTH
    sy = height / DESIGN_HEIGHT
    return Scale(sx=sx, sy=sy, uniform=min(sx, sy))


def hex_to_rgb(value: str) -> tuple[int, int, int]:
    cleaned = value.strip().lstrip("#")
    if len(cleaned) == 3:
        cleaned = "".join(char * 2 for char in cleaned)
    return (int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16))


@dataclass
class FontSet:
    bold_path: str | None
    regular_path: str | None

    def bold(self, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
        return _load_font(self.bold_path, size)

    def regular(self, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
        return _load_font(self.regular_path, size)


def _first_existing(paths: tuple[str, ...], environment_key: str) -> str | None:
    candidates: list[str] = []
    explicit = os.environ.get(environment_key)
    if explicit:
        candidates.append(explicit)
    candidates.extend(paths)
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            return candidate
    return None


def resolve_fonts(config: Config) -> FontSet:
    bold = config.image.fonte or _first_existing(BOLD_CANDIDATES, "CAPA_VIVA_FONT_BOLD")
    regular = config.image.fonte_regular or _first_existing(REGULAR_CANDIDATES, "CAPA_VIVA_FONT")
    return FontSet(bold_path=bold, regular_path=regular)


def _load_font(path: str | None, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    if path:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            pass
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _gradient(width: int, height: int, start: tuple[int, int, int], end: tuple[int, int, int]) -> Image.Image:
    image = Image.new("RGB", (width, height), start)
    draw = ImageDraw.Draw(image)
    for y in range(height):
        ratio = y / max(height - 1, 1)
        color = tuple(int(start[index] + (end[index] - start[index]) * ratio) for index in range(3))
        draw.line([(0, y), (width, y)], fill=color)
    return image


def _glow(
    width: int, height: int, color: tuple[int, int, int], center: tuple[float, float], strength: float
) -> Image.Image:
    factor = max(1, max(width, height) // 1024)
    low_width = max(1, width // factor)
    low_height = max(1, height // factor)
    size = max(low_width, low_height) * 2
    mask = ImageOps.invert(Image.radial_gradient("L")).resize((size, size), Image.Resampling.BILINEAR)
    left = int(size / 2 - center[0] * low_width)
    top = int(size / 2 - center[1] * low_height)
    mask = mask.crop((left, top, left + low_width, top + low_height))
    mask = mask.resize((width, height), Image.Resampling.BILINEAR)
    mask = mask.point(lambda value: int(value * strength))
    layer = Image.new("RGBA", (width, height), color + (0,))
    layer.putalpha(mask)
    return layer


def _resolve_background_path(config: Config) -> Path | None:
    raw = config.image.fundo_imagem.strip()
    if not raw:
        return None
    candidate = Path(raw)
    if candidate.is_absolute():
        return candidate if candidate.is_file() else None
    resolved = config.path.parent / candidate
    return resolved if resolved.is_file() else None


def _background(width: int, height: int, config: Config) -> Image.Image:
    gradient = _gradient(
        width,
        height,
        hex_to_rgb(config.colors.fundo_inicio),
        hex_to_rgb(config.colors.fundo_fim),
    )
    background_path = _resolve_background_path(config)
    if background_path is not None:
        opacity = max(0.0, min(1.0, config.image.fundo_opacidade))
        if opacity > 0:
            try:
                with Image.open(background_path) as source:
                    fitted = ImageOps.fit(
                        source.convert("RGB"),
                        (width, height),
                        method=Image.Resampling.LANCZOS,
                    )
                gradient = Image.blend(gradient, fitted, opacity)
            except (OSError, ValueError):
                pass
    base = gradient.convert("RGBA")
    base = Image.alpha_composite(
        base, _glow(width, height, hex_to_rgb(config.colors.acento), (0.82, 0.12), 0.22)
    )
    base = Image.alpha_composite(
        base, _glow(width, height, hex_to_rgb(config.colors.acento_secundario), (0.12, 0.9), 0.18)
    )

    dots = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    dot_draw = ImageDraw.Draw(dots)
    scale = _scale_for(width, height)
    start_x = max(1, int(round(scale.x(24))))
    start_y = max(1, int(round(scale.y(20))))
    step = max(4, scale.u(44))
    radius = scale.u(1)
    for x in range(start_x, width, step):
        for y in range(start_y, height, step):
            dot_draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=(255, 255, 255, 16))
    return Image.alpha_composite(base, dots)


def _wrap_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    max_width: int,
    max_lines: int,
) -> list[str]:
    lines: list[str] = []
    current = ""
    for word in text.split():
        candidate = f"{current} {word}".strip()
        if not current or draw.textlength(candidate, font=font) <= max_width:
            current = candidate
            continue
        lines.append(current)
        current = word
        if len(lines) >= max_lines:
            return lines
    if current:
        lines.append(current)
    return lines[:max_lines]


def _rounded_badge(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int, int, int],
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    foreground: tuple[int, int, int],
    background: tuple[int, int, int],
    padding_x: int = 12,
    padding_y: int = 6,
    outline_width: int = 1,
) -> int:
    x0, y0, x1, y1 = xy
    text_width = int(draw.textlength(text, font=font))
    text_height = int(font.getbbox("Ag")[3] - font.getbbox("Ag")[1])
    width = x1 - x0
    height = y1 - y0
    text_x = x0 + (width - text_width) // 2
    text_y = y0 + (height - text_height) // 2 - font.getbbox("Ag")[1]
    draw.rounded_rectangle(
        xy,
        radius=(height // 2),
        fill=background + (255,),
        outline=foreground + (90,),
        width=outline_width,
    )
    draw.text((text_x, text_y), text, font=font, fill=foreground + (255,))
    return x0 + width + padding_x


def _draw_header(draw: ImageDraw.ImageDraw, fonts: FontSet, config: Config, now: datetime) -> None:
    width = config.image.largura
    scale = _scale_for(width, config.image.altura)
    margin = round(scale.x(60))
    accent = hex_to_rgb(config.colors.acento)
    text_color = hex_to_rgb(config.colors.texto)
    muted = hex_to_rgb(config.colors.texto_suave)

    badge_font = fonts.bold(scale.u(13))
    badge_text = "DADOS EM TEMPO REAL"
    badge_width = int(draw.textlength(badge_text, font=badge_font)) + scale.u(36)
    _rounded_badge(
        draw,
        (
            margin,
            round(scale.y(40)),
            margin + badge_width,
            round(scale.y(68)),
        ),
        badge_text,
        badge_font,
        accent,
        (18, 28, 52),
        padding_x=0,
        padding_y=0,
        outline_width=scale.u(1),
    )

    draw.text(
        (margin, round(scale.y(76))),
        config.profile.nome,
        font=fonts.bold(scale.u(42)),
        fill=text_color + (255,),
    )

    subtitle = config.profile.titulo
    if config.profile.localizacao:
        subtitle = f"{subtitle}  |  {config.profile.localizacao}"
    draw.text(
        (margin, round(scale.y(130))),
        subtitle,
        font=fonts.regular(scale.u(20)),
        fill=muted + (255,),
    )

    stamp = f"{now.day:02d} {MONTHS[now.month - 1]} {now.year}, {now:%H:%M}"
    stamp_font = fonts.regular(scale.u(14))
    stamp_width = draw.textlength(stamp, font=stamp_font)
    draw.text(
        (width - margin - stamp_width, round(scale.y(48))),
        stamp,
        font=stamp_font,
        fill=muted + (255,),
    )


def _draw_card(
    draw: ImageDraw.ImageDraw,
    fonts: FontSet,
    config: Config,
    metric: Metric,
    history: History,
    now: datetime,
    box: tuple[int, int, int, int],
) -> None:
    x0, y0, x1, y1 = box
    scale = _scale_for(config.image.largura, config.image.altura)
    padding = round(scale.x(22))
    line_height = round(scale.y(20))
    outline = scale.u(1)
    accent = hex_to_rgb(metric.cor or config.colors.acento)
    text_color = hex_to_rgb(config.colors.texto)
    muted = hex_to_rgb(config.colors.texto_suave)
    positive = hex_to_rgb(config.colors.positivo)
    negative = hex_to_rgb(config.colors.negativo)

    draw.rounded_rectangle(
        box,
        radius=scale.u(18),
        fill=(255, 255, 255, 18),
        outline=(255, 255, 255, 30),
        width=outline,
    )
    draw.rounded_rectangle(
        (x0, y0 + round(scale.y(20)), x0 + scale.u(4), y0 + round(scale.y(74))),
        radius=scale.u(2),
        fill=accent + (220,),
    )

    draw.text(
        (x0 + padding, y0 + round(scale.y(16))),
        format_value(metric),
        font=fonts.bold(scale.u(36)),
        fill=text_color + (255,),
    )

    delta_info = history.delta(metric.chave, metric.dias_tendencia, now)
    if delta_info is not None:
        delta, reference = delta_info
        if abs(delta) > 0:
            color = positive if delta > 0 else negative
            symbol = "▲" if delta > 0 else "▼"
            label = f"{symbol} {format_delta(delta, reference)}"
        else:
            color = muted
            label = "— 0%"
        badge_font = fonts.bold(scale.u(12))
        badge_width = int(draw.textlength(label, font=badge_font)) + scale.u(20)
        badge_height = scale.u(24)
        badge_x1 = x1 - padding
        badge_x0 = badge_x1 - badge_width
        badge_y0 = y0 + round(scale.y(18))
        badge_y1 = badge_y0 + badge_height
        draw.rounded_rectangle(
            (badge_x0, badge_y0, badge_x1, badge_y1),
            radius=scale.u(12),
            fill=color + (38,),
            outline=color + (110,),
            width=outline,
        )
        text_width = draw.textlength(label, font=badge_font)
        text_height = badge_font.getbbox("Ag")[3] - badge_font.getbbox("Ag")[1]
        draw.text(
            (
                badge_x0 + (badge_width - text_width) / 2,
                badge_y0 + (badge_height - text_height) / 2 - badge_font.getbbox("Ag")[1],
            ),
            label,
            font=badge_font,
            fill=color + (255,),
        )

    label_font = fonts.regular(scale.u(15))
    lines = _wrap_text(draw, metric.rotulo, label_font, int((x1 - x0) - padding * 2), 2)
    for index, line in enumerate(lines):
        draw.text(
            (x0 + padding, y0 + round(scale.y(66)) + index * line_height),
            line,
            font=label_font,
            fill=muted + (255,),
        )

    chart_top = y0 + round(scale.y(108))
    chart_bottom = y1 - round(scale.y(18))
    if metric.meta:
        ratio = 0.0 if not metric.meta else max(0.0, min(1.0, metric.valor / metric.meta))
        percentage = f"{ratio * 100:.0f}%".replace(".", ",")
        percent_font = fonts.regular(scale.u(12))
        percent_width = draw.textlength(percentage, font=percent_font)
        draw.text(
            (x1 - padding - percent_width, chart_top - round(scale.y(4))),
            percentage,
            font=percent_font,
            fill=muted + (255,),
        )
        bar_height = scale.u(8)
        bar_top = chart_bottom - bar_height
        draw.rounded_rectangle(
            (x0 + padding, bar_top, x1 - padding, bar_top + bar_height),
            radius=scale.u(4),
            fill=(255, 255, 255, 30),
        )
        filled = x0 + padding + int((x1 - x0 - padding * 2) * ratio)
        if filled > x0 + padding:
            draw.rounded_rectangle(
                (x0 + padding, bar_top, filled, bar_top + bar_height),
                radius=scale.u(4),
                fill=accent + (230,),
            )
        return

    if metric.sparkline:
        series = history.daily_series(metric.chave, days=metric.dias_tendencia * 3, now=now)
        if series:
            _draw_sparkline(
                draw,
                (x0 + padding, chart_top, x1 - padding, chart_bottom),
                series,
                accent,
                line_width=scale.u(2),
            )


def _draw_sparkline(
    draw: ImageDraw.ImageDraw,
    box: tuple[int, int, int, int],
    series: list[float],
    color: tuple[int, int, int],
    line_width: int = 2,
) -> None:
    x0, y0, x1, y1 = box
    minimum = min(series)
    maximum = max(series)
    span = maximum - minimum
    points: list[tuple[float, float]] = []
    for index, value in enumerate(series):
        ratio_x = index / max(len(series) - 1, 1)
        ratio_y = 0.5 if span <= 0 else (value - minimum) / span
        points.append((x0 + (x1 - x0) * ratio_x, y1 - (y1 - y0) * ratio_y))
    draw.polygon([(x0, y1), *points, (x1, y1)], fill=color + (40,))
    draw.line(points, fill=color + (210,), width=line_width, joint="curve")


def _draw_cards(
    draw: ImageDraw.ImageDraw,
    fonts: FontSet,
    config: Config,
    metrics: list[Metric],
    history: History,
    now: datetime,
) -> None:
    visible = metrics[:4]
    if not visible:
        return
    width = config.image.largura
    height = config.image.altura
    scale = _scale_for(width, height)
    margin = round(scale.x(60))
    gap = round(scale.x(20))
    card_top = round(scale.y(186))
    card_height = max(height - card_top - round(scale.y(54)), scale.u(90))
    card_width = (width - margin * 2 - gap * (len(visible) - 1)) // len(visible)
    for index, metric in enumerate(visible):
        x0 = margin + index * (card_width + gap)
        _draw_card(
            draw, fonts, config, metric, history, now, (x0, card_top, x0 + card_width, card_top + card_height)
        )


def _draw_footer(draw: ImageDraw.ImageDraw, fonts: FontSet, config: Config) -> None:
    scale = _scale_for(config.image.largura, config.image.altura)
    margin = round(scale.x(60))
    muted = hex_to_rgb(config.colors.texto_suave)
    footer_font = fonts.regular(scale.u(13))
    footer_y = config.image.altura - round(scale.y(32))
    draw.text((margin, footer_y), config.rodape, font=footer_font, fill=muted + (200,))
    if config.profile.linkedin_slug:
        slug = f"linkedin.com/in/{config.profile.linkedin_slug}"
        width = draw.textlength(slug, font=footer_font)
        draw.text(
            (config.image.largura - margin - width, footer_y),
            slug,
            font=footer_font,
            fill=muted + (160,),
        )


def _save_png_within_limit(image: Image.Image, output_path: Path, max_bytes: int) -> None:
    candidate = image
    while True:
        candidate.save(output_path, format="PNG", optimize=True, compress_level=9)
        if output_path.stat().st_size <= max_bytes:
            return
        if candidate.width <= 320:
            return
        new_width = max(320, int(candidate.width * 0.92))
        new_height = max(1, int(round(candidate.height * new_width / candidate.width)))
        candidate = candidate.resize((new_width, new_height), Image.Resampling.LANCZOS)


def render_banner(
    config: Config,
    metrics: list[Metric],
    history: History,
    output_path: Path,
    now: datetime | None = None,
) -> Path:
    moment = now or now_in_timezone(config.fuso_horario)
    width = config.image.largura
    height = config.image.altura
    base = _background(width, height, config)
    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    fonts = resolve_fonts(config)
    _draw_header(draw, fonts, config, moment)
    _draw_cards(draw, fonts, config, metrics, history, moment)
    _draw_footer(draw, fonts, config)
    result = Image.alpha_composite(base.convert("RGBA"), overlay).convert("RGB")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    _save_png_within_limit(result, output_path, MAX_OUTPUT_BYTES)
    return output_path
