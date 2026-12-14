from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from .clock import now_in_timezone
from .config import Config
from .history import History
from .metrics import Metric, format_delta, format_value
from .projects import Timeline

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

WEEKDAYS = ("seg", "ter", "qua", "qui", "sex", "sab", "dom")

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


def _luminance(color: tuple[int, int, int]) -> float:
    red, green, blue = (channel / 255 for channel in color)
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def _is_light_background(config: Config) -> bool:
    start = _luminance(hex_to_rgb(config.colors.fundo_inicio))
    end = _luminance(hex_to_rgb(config.colors.fundo_fim))
    return (start + end) / 2 > 0.65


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
    light = _is_light_background(config)
    if not light:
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
    dot_color = (15, 23, 42, 12) if light else (255, 255, 255, 16)
    for x in range(start_x, width, step):
        for y in range(start_y, height, step):
            dot_draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=dot_color)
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


def _draw_text_mid(
    draw: ImageDraw.ImageDraw,
    x: float,
    y_center: float,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    fill: tuple[int, ...],
) -> None:
    bbox = draw.textbbox((0, 0), text, font=font)
    height = bbox[3] - bbox[1]
    draw.text((x, y_center - height / 2 - bbox[1]), text, font=font, fill=fill)


def _draw_header(
    draw: ImageDraw.ImageDraw,
    fonts: FontSet,
    config: Config,
    now: datetime,
    *,
    compact: bool = False,
    window_text: str = "",
) -> None:
    width = config.image.largura
    scale = _scale_for(width, config.image.altura)
    margin = round(scale.x(60))
    accent = hex_to_rgb(config.colors.acento)
    text_color = hex_to_rgb(config.colors.texto)
    muted = hex_to_rgb(config.colors.texto_suave)
    light = _is_light_background(config)
    badge_foreground = (255, 255, 255) if light else accent
    badge_background = (17, 17, 17) if light else (18, 28, 52)

    if compact:
        badge_font = fonts.bold(scale.u(11))
        badge_text = "TIMELINE DE PROJETOS"
        badge_width = int(draw.textlength(badge_text, font=badge_font)) + scale.u(28)
        badge_y0 = round(scale.y(16))
        badge_y1 = round(scale.y(42))
    else:
        badge_font = fonts.bold(scale.u(13))
        badge_text = "DADOS EM TEMPO REAL"
        badge_width = int(draw.textlength(badge_text, font=badge_font)) + scale.u(36)
        badge_y0 = round(scale.y(40))
        badge_y1 = round(scale.y(68))
    _rounded_badge(
        draw,
        (margin, badge_y0, margin + badge_width, badge_y1),
        badge_text,
        badge_font,
        badge_foreground,
        badge_background,
        padding_x=0,
        padding_y=0,
        outline_width=scale.u(1),
    )

    if compact and window_text:
        window_font = fonts.regular(scale.u(11))
        _draw_text_mid(
            draw,
            margin + badge_width + scale.x(14),
            (badge_y0 + badge_y1) / 2,
            window_text,
            window_font,
            muted + (235,),
        )

    draw.text(
        (margin, round(scale.y(42 if compact else 76))),
        config.profile.nome,
        font=fonts.bold(scale.u(32 if compact else 42)),
        fill=text_color + (255,),
    )

    subtitle = config.profile.titulo
    if config.profile.localizacao:
        subtitle = f"{subtitle}  |  {config.profile.localizacao}"
    draw.text(
        (margin, round(scale.y(86 if compact else 130))),
        subtitle,
        font=fonts.regular(scale.u(15 if compact else 20)),
        fill=muted + (255,),
    )

    stamp = f"{now.day:02d} {MONTHS[now.month - 1]} {now.year}, {now:%H:%M}"
    stamp_font = fonts.regular(scale.u(12 if compact else 14))
    stamp_width = draw.textlength(stamp, font=stamp_font)
    draw.text(
        (width - margin - stamp_width, round(scale.y(20 if compact else 48))),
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


def _draw_footer(
    draw: ImageDraw.ImageDraw,
    fonts: FontSet,
    config: Config,
    *,
    safe_left: bool = False,
) -> None:
    scale = _scale_for(config.image.largura, config.image.altura)
    margin = round(scale.x(60))
    left_margin = round(scale.x(360)) if safe_left else margin
    muted = hex_to_rgb(config.colors.texto_suave)
    footer_font = fonts.regular(scale.u(13))
    footer_y = config.image.altura - round(scale.y(32))
    draw.text((left_margin, footer_y), config.rodape, font=footer_font, fill=muted + (200,))
    if config.profile.linkedin_slug:
        slug = f"linkedin.com/in/{config.profile.linkedin_slug}"
        width = draw.textlength(slug, font=footer_font)
        draw.text(
            (config.image.largura - margin - width, footer_y),
            slug,
            font=footer_font,
            fill=muted + (160,),
        )


def _draw_timeline(
    draw: ImageDraw.ImageDraw,
    fonts: FontSet,
    config: Config,
    timeline: Timeline,
    now: datetime,
) -> None:
    width = config.image.largura
    height = config.image.altura
    scale = _scale_for(width, height)
    u = scale.u

    def x(value: float) -> int:
        return round(scale.x(value))

    def y(value: float) -> int:
        return round(scale.y(value))

    today = now.date()
    dates = timeline.dates(today)
    accent = hex_to_rgb(config.colors.acento)
    accent2 = hex_to_rgb(config.colors.acento_secundario)
    text_color = hex_to_rgb(config.colors.texto)
    muted = hex_to_rgb(config.colors.texto_suave)
    light = _is_light_background(config)
    outline = max(1, u(1))

    # Reserva a area da foto de perfil do LinkedIn (canto inferior esquerdo).
    panel_x0 = x(360)
    panel_x1 = width - x(60)
    panel_y0 = y(116)
    panel_y1 = y(352)
    panel_fill = (255, 255, 255, 210) if light else (255, 255, 255, 14)
    panel_outline = (15, 23, 42, 34) if light else (255, 255, 255, 28)
    if light:
        draw.rounded_rectangle(
            (panel_x0, panel_y0 + u(3), panel_x1, panel_y1 + u(3)),
            radius=u(18),
            fill=(15, 23, 42, 12),
        )
    draw.rounded_rectangle(
        (panel_x0, panel_y0, panel_x1, panel_y1),
        radius=u(18),
        fill=panel_fill,
        outline=panel_outline,
        width=outline,
    )
    pad_x = x(14)
    pad_y = y(12)
    inner_x0 = panel_x0 + pad_x
    inner_x1 = panel_x1 - pad_x
    inner_y0 = panel_y0 + pad_y
    inner_y1 = panel_y1 - pad_y

    label_width = x(196)
    grid_gap = x(10)
    right_width = x(238)
    right_gap = x(14)
    grid_x0 = inner_x0 + label_width + grid_gap
    grid_x1 = inner_x1 - right_width - right_gap
    right_x0 = grid_x1 + right_gap
    right_x1 = inner_x1
    col_width = (grid_x1 - grid_x0) / max(1, len(dates))
    header_height = y(30)
    rows_top = inner_y0 + header_height
    rows_bottom = inner_y1
    grid_line = (15, 23, 42, 20) if light else (255, 255, 255, 16)

    for index in range(len(dates) + 1):
        gx = grid_x0 + index * col_width
        draw.line((gx, inner_y0, gx, rows_bottom), fill=grid_line, width=outline)

    today_index = dates.index(today) if today in dates else None
    if today_index is not None:
        tx0 = grid_x0 + today_index * col_width + u(2)
        tx1 = grid_x0 + (today_index + 1) * col_width - u(2)
        today_fill = (15, 23, 42, 14) if light else accent + (18,)
        today_line = (15, 23, 42, 80) if light else accent + (70,)
        draw.rounded_rectangle(
            (tx0, inner_y0 + u(1), tx1, rows_bottom),
            radius=u(10),
            fill=today_fill,
        )
        line_x = grid_x0 + (today_index + 0.5) * col_width
        draw.line((line_x, rows_top - u(2), line_x, rows_bottom), fill=today_line, width=outline)

    header_font = fonts.bold(u(11))
    date_font = fonts.regular(u(9))
    for index, day in enumerate(dates):
        center_x = grid_x0 + (index + 0.5) * col_width
        if day == today:
            label = "Hoje"
            color = accent
        elif day == today - timedelta(days=1):
            label = "Ontem"
            color = text_color
        else:
            label = WEEKDAYS[day.weekday()].capitalize()
            color = muted
        label_width_px = draw.textlength(label, font=header_font)
        draw.text(
            (center_x - label_width_px / 2, inner_y0 + u(2)),
            label,
            font=header_font,
            fill=color + (255,),
        )
        date_text = f"{day.day:02d}/{day.month:02d}"
        date_width = draw.textlength(date_text, font=date_font)
        draw.text(
            (center_x - date_width / 2, inner_y0 + u(16)),
            date_text,
            font=date_font,
            fill=muted + (230,),
        )

    palette = [
        config.colors.acento,
        config.colors.acento_secundario,
        "#2563EB",
        "#D97706",
    ]
    projects = timeline.projetos[:4]
    if not projects:
        message = "Nenhum projeto cadastrado para o periodo"
        message_font = fonts.regular(u(14))
        message_width = draw.textlength(message, font=message_font)
        _draw_text_mid(
            draw,
            (grid_x0 + grid_x1) / 2 - message_width / 2,
            (rows_top + rows_bottom) / 2,
            message,
            message_font,
            muted + (220,),
        )
    else:
        gap = u(5)
        available = rows_bottom - rows_top
        row_height = min(u(42), max(u(18), int((available - gap * (len(projects) - 1)) / len(projects))))
        total_height = row_height * len(projects) + gap * (len(projects) - 1)
        start_y = rows_top + max(0, (available - total_height) // 2)
        name_font = fonts.bold(u(13))
        sub_font = fonts.regular(u(9))
        bar_font = fonts.bold(u(9))
        text_white: tuple[int, int, int, int] = (248, 250, 252, 235)

        for index, project in enumerate(projects):
            row_y0 = start_y + index * (row_height + gap)
            center_y = row_y0 + row_height / 2
            color = hex_to_rgb(project.cor or palette[index % len(palette)])
            dot_radius = u(4)
            dot_x = inner_x0 + u(6)
            draw.ellipse(
                (dot_x - dot_radius, center_y - dot_radius, dot_x + dot_radius, center_y + dot_radius),
                fill=color + (255,),
            )
            label_x = dot_x + dot_radius + u(9)
            _draw_text_mid(draw, label_x, center_y - u(7), project.nome, name_font, text_color + (255,))
            subtitle = (
                f"{project.etapa} | {project.progresso:.0f}%"
                if project.etapa
                else f"{project.progresso:.0f}%"
            )
            _draw_text_mid(draw, label_x, center_y + u(8), subtitle, sub_font, muted + (230,))

            start = project.start_date(today)
            end = project.end_date(today)
            if end < dates[0] or start > dates[-1]:
                continue
            start_index = max(0, (start - dates[0]).days)
            end_index = min(len(dates) - 1, (end - dates[0]).days)
            bar_x0 = grid_x0 + start_index * col_width + u(5)
            bar_x1 = grid_x0 + (end_index + 1) * col_width - u(5)
            bar_height = min(u(18), max(u(10), row_height - u(12)))
            bar_y0 = center_y - bar_height / 2
            bar_y1 = center_y + bar_height / 2
            draw.rounded_rectangle(
                (bar_x0, bar_y0, bar_x1, bar_y1),
                radius=bar_height / 2,
                fill=color + (58,),
                outline=color + (190,),
                width=outline,
            )
            ratio = max(0.0, min(1.0, project.progresso / 100))
            if ratio > 0:
                fill_x1 = bar_x0 + (bar_x1 - bar_x0) * ratio
                if fill_x1 - bar_x0 >= u(2):
                    draw.rounded_rectangle(
                        (
                            bar_x0 + max(1, u(1)),
                            bar_y0 + max(1, u(1)),
                            max(bar_x0 + u(2), fill_x1),
                            bar_y1 - max(1, u(1)),
                        ),
                        radius=max(1, u(6)),
                        fill=color + (205,),
                    )
            if bar_x1 - bar_x0 > u(54):
                percent = f"{project.progresso:.0f}%"
                percent_width = draw.textlength(percent, font=bar_font)
                draw.text(
                    (bar_x1 - u(8) - percent_width, center_y - u(5)),
                    percent,
                    font=bar_font,
                    fill=text_white,
                )

    right_fill = (248, 250, 252, 235) if light else (255, 255, 255, 10)
    right_outline = (15, 23, 42, 28) if light else (255, 255, 255, 22)
    draw.rounded_rectangle(
        (right_x0, inner_y0, right_x1, inner_y1),
        radius=u(12),
        fill=right_fill,
        outline=right_outline,
        width=outline,
    )
    right_pad = u(12)
    rx = right_x0 + right_pad
    title_y = inner_y0 + u(10)
    title_font = fonts.bold(u(10))
    draw.text((rx, title_y), "VISAO DA SEMANA", font=title_font, fill=accent + (230,))

    counts = timeline.active_counts(today)
    active_today = counts[today_index] if today_index is not None and today_index < len(counts) else 0
    big_font = fonts.bold(u(28))
    big_text = str(active_today)
    big_y = title_y + u(14)
    draw.text((rx, big_y), big_text, font=big_font, fill=text_color + (255,))
    big_width = draw.textlength(big_text, font=big_font)
    small_font = fonts.regular(u(10))
    _draw_text_mid(
        draw,
        rx + big_width + u(8),
        big_y + u(16),
        "ativos hoje",
        small_font,
        muted + (235,),
    )
    average = (
        sum(project.progresso for project in timeline.projetos) / len(timeline.projetos)
        if timeline.projetos
        else 0
    )
    summary = f"{len(timeline.projetos)} projetos | media {average:.0f}%"
    draw.text((rx, big_y + u(34)), summary, font=small_font, fill=muted + (215,))

    chart_top = inner_y0 + u(86)
    chart_bottom = inner_y1 - u(28)
    chart_height = max(u(20), chart_bottom - chart_top)
    max_count = max(counts) if counts else 0
    max_count = max(1, max_count)
    slot_width = (right_x1 - rx - u(8)) / max(1, len(counts))
    bar_width = slot_width * 0.56
    bar_font = fonts.bold(u(8))
    label_font = fonts.regular(u(7))
    base_offset = today_index if today_index is not None else 0
    today_bar_alpha = 225 if light else 210
    other_bar_alpha = 190 if light else 140
    for index, count in enumerate(counts):
        bx0 = rx + u(4) + index * slot_width + (slot_width - bar_width) / 2
        bx1 = bx0 + bar_width
        bar_h = int(chart_height * count / max_count) if count > 0 else 0
        is_today = index == base_offset
        if bar_h > 0:
            by0 = chart_bottom - bar_h
            color = accent if is_today else accent2
            draw.rounded_rectangle(
                (bx0, by0, bx1, chart_bottom),
                radius=max(1, u(3)),
                fill=color + (today_bar_alpha if is_today else other_bar_alpha,),
            )
            value = str(count)
            value_width = draw.textlength(value, font=bar_font)
            draw.text(
                (bx0 + (bar_width - value_width) / 2, by0 - u(11)),
                value,
                font=bar_font,
                fill=(text_color if is_today else muted) + (230,),
            )
        offset = index - base_offset
        label = "hoje" if offset == 0 else f"{offset:+d}"
        label_width_px = draw.textlength(label, font=label_font)
        draw.text(
            (bx0 + (bar_width - label_width_px) / 2, chart_bottom + u(5)),
            label,
            font=label_font,
            fill=(accent if offset == 0 else muted) + (220,),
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
    timeline: Timeline | None = None,
) -> Path:
    moment = now or now_in_timezone(config.fuso_horario)
    width = config.image.largura
    height = config.image.altura
    base = _background(width, height, config)
    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    fonts = resolve_fonts(config)
    if timeline is not None:
        before_label = (
            f"{timeline.dias_antes} dia antes"
            if timeline.dias_antes == 1
            else f"{timeline.dias_antes} dias antes"
        )
        after_label = (
            f"{timeline.dias_depois} dia a frente"
            if timeline.dias_depois == 1
            else f"{timeline.dias_depois} dias a frente"
        )
        _draw_header(
            draw,
            fonts,
            config,
            moment,
            compact=True,
            window_text=f"{before_label} e {after_label}",
        )
        _draw_timeline(draw, fonts, config, timeline, moment)
    else:
        _draw_header(draw, fonts, config, moment)
        _draw_cards(draw, fonts, config, metrics, history, moment)
    _draw_footer(draw, fonts, config, safe_left=timeline is not None)
    result = Image.alpha_composite(base.convert("RGBA"), overlay).convert("RGB")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    _save_png_within_limit(result, output_path, MAX_OUTPUT_BYTES)
    return output_path
