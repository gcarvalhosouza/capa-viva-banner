from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from .storage import read_json, write_json

IMAGE_EXTENSIONS = (
    ".png",
    ".jpg",
    ".jpeg",
    ".jfif",
    ".webp",
    ".bmp",
    ".gif",
    ".tif",
    ".tiff",
    ".avif",
)


@dataclass(frozen=True)
class LibraryImage:
    arquivo: str
    titulo: str
    descricao: str = ""


def normalize_asset_path(raw: str) -> str:
    cleaned = (raw or "").strip().replace("\\", "/").lstrip("/")
    if not cleaned:
        return ""
    candidate = Path(cleaned)
    if candidate.is_absolute() or ".." in candidate.parts:
        return ""
    if not candidate.as_posix().lower().startswith("assets/"):
        return ""
    return candidate.as_posix()


def resolve_asset(root: Path, raw: str) -> Path | None:
    normalized = normalize_asset_path(raw)
    if not normalized:
        return None
    assets_root = (root / "assets").resolve()
    resolved = (root / normalized).resolve()
    if resolved == assets_root or assets_root not in resolved.parents:
        return None
    return resolved


def title_from_filename(arquivo: str) -> str:
    stem = Path(arquivo).stem
    cleaned = re.sub(r"[-_]+", " ", stem).strip()
    return cleaned.title() if cleaned else "Imagem"


def _catalog_entries(catalog_path: Path | None) -> list[LibraryImage]:
    if catalog_path is None:
        return []
    payload: Any = read_json(catalog_path)
    if not isinstance(payload, dict):
        return []
    items = payload.get("imagens", [])
    if not isinstance(items, list):
        return []
    entries: list[LibraryImage] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        arquivo = normalize_asset_path(str(item.get("arquivo", "")))
        if not arquivo:
            continue
        titulo = str(item.get("titulo", "") or "").strip() or title_from_filename(arquivo)
        descricao = str(item.get("descricao", "") or "").strip()
        entries.append(LibraryImage(arquivo=arquivo, titulo=titulo, descricao=descricao))
    return entries


def scan_library(root: Path, folder: str, catalog_path: Path | None = None) -> list[LibraryImage]:
    normalized_folder = normalize_asset_path(folder)
    if not normalized_folder:
        return []
    directory = root / normalized_folder
    found: list[str] = []
    if directory.is_dir():
        for path in sorted(directory.iterdir(), key=lambda item: item.name.lower()):
            if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS:
                found.append(path.relative_to(root).as_posix())

    result: list[LibraryImage] = []
    seen: set[str] = set()
    for entry in _catalog_entries(catalog_path):
        if entry.arquivo in seen:
            continue
        if not (root / entry.arquivo).is_file():
            continue
        result.append(entry)
        seen.add(entry.arquivo)
    for arquivo in found:
        if arquivo in seen:
            continue
        result.append(LibraryImage(arquivo=arquivo, titulo=title_from_filename(arquivo)))
        seen.add(arquivo)
    return result


def load_rotation_state(path: Path) -> dict[str, Any]:
    payload: Any = read_json(path)
    return payload if isinstance(payload, dict) else {}


def select_background(
    mode: str,
    fixed_path: str,
    library: list[LibraryImage],
    state_path: Path,
    *,
    advance: bool,
) -> tuple[LibraryImage | None, int, int]:
    total = len(library)
    normalized_fixed = normalize_asset_path(fixed_path)

    if mode == "pasta" and total > 0:
        state = load_rotation_state(state_path)
        try:
            current = int(state.get("proximo_indice", 0))
        except (TypeError, ValueError):
            current = 0
        index = current % total
        image = library[index]
        if advance:
            state["proximo_indice"] = (index + 1) % total
            state["ultima_imagem"] = image.arquivo
            state["atualizado_em"] = datetime.now().astimezone().isoformat(timespec="seconds")
            write_json(state_path, state)
        return image, index, total

    if normalized_fixed:
        for index, image in enumerate(library):
            if image.arquivo == normalized_fixed:
                return image, index, total
        return (
            LibraryImage(
                arquivo=normalized_fixed,
                titulo=title_from_filename(normalized_fixed),
                descricao="",
            ),
            0,
            total,
        )
    if total > 0:
        return library[0], 0, total
    return None, 0, 0
