"""Editor visual local para compor o banner sobre imagens da biblioteca."""

from __future__ import annotations

import argparse
import base64
import binascii
import io
import json
import mimetypes
import re
import subprocess
import sys
import tempfile
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from PIL import Image, UnidentifiedImageError

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from capa_viva.clock import now_in_timezone  # noqa: E402
from capa_viva.config import load_config  # noqa: E402
from capa_viva.library import (  # noqa: E402
    LibraryImage,
    load_rotation_state,
    normalize_asset_path,
    resolve_asset,
    scan_library,
    title_from_filename,
)
from capa_viva.market import load_snapshot, refresh_market_file  # noqa: E402
from capa_viva.metrics import load_metrics  # noqa: E402
from capa_viva.overlay import (  # noqa: E402
    BackgroundSettings,
    BannerLayout,
    available_fields,
    build_context,
    load_layout,
    render_overlay_banner,
    save_layout,
)
from capa_viva.projects import load_timeline  # noqa: E402

CONFIG_PATH = ROOT / "config.toml"
METRICS_PATH = ROOT / "data" / "metricas.json"
PROJECTS_PATH = ROOT / "data" / "projetos.json"
HISTORY_PATH = ROOT / "data" / "historico.json"
BANNER_PATH = ROOT / "data" / "banner.json"
CATALOG_PATH = ROOT / "data" / "imagens.json"
STATE_PATH = ROOT / "data" / "banner-state.json"
MARKET_PATH = ROOT / "data" / "mercado.json"
EDITOR_HTML = ROOT / "editor" / "index.html"
ASSETS_DIR = ROOT / "assets"
DEFAULT_FOLDER = "assets/imagens"
ELEMENTS_FOLDER = "assets/elementos"
MAX_BODY_BYTES = 40 * 1024 * 1024
MAX_IMAGE_BYTES = 25 * 1024 * 1024
MAX_FOLDER_IMPORT = 80
FORMAT_EXTENSIONS = {"PNG": ".png", "JPEG": ".jpg", "WEBP": ".webp", "BMP": ".bmp"}
SOURCE_EXTENSIONS = {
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
}


def _run_command(command: list[str], timeout: int = 180) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def _parse_repo(remote: str) -> str | None:
    match = re.search(r"github\.com[:/]([^/]+)/([^/]+?)(?:\.git)?$", remote.strip())
    if not match:
        return None
    return f"{match.group(1)}/{match.group(2)}"


def _publish_to_github() -> dict[str, Any]:
    candidates = [
        "config.toml",
        "data/banner.json",
        "data/imagens.json",
        "data/banner-state.json",
        "data/metricas.json",
        "data/projetos.json",
        "assets",
    ]
    existing = [path for path in candidates if (ROOT / path).exists()]
    add = _run_command(["git", "add", "--", *existing])
    if add.returncode != 0:
        raise RuntimeError(f"git add falhou: {(add.stderr or add.stdout).strip()}")

    staged = _run_command(["git", "diff", "--cached", "--quiet"])
    committed = False
    if staged.returncode != 0:
        commit = _run_command(["git", "commit", "-m", "feat: atualiza composicao do banner pelo editor"])
        if commit.returncode != 0:
            raise RuntimeError(f"git commit falhou: {(commit.stderr or commit.stdout).strip()}")
        committed = True

    pull = _run_command(["git", "pull", "--rebase", "--autostash"])
    if pull.returncode != 0:
        raise RuntimeError(f"git pull falhou: {(pull.stderr or pull.stdout).strip()}")

    push = _run_command(["git", "push", "origin", "HEAD"])
    if push.returncode != 0:
        raise RuntimeError(f"git push falhou: {(push.stderr or push.stdout).strip()}")

    remote = _run_command(["git", "remote", "get-url", "origin"]).stdout.strip()
    repo = _parse_repo(remote)
    if repo is None:
        raise RuntimeError("Nao foi possivel identificar o repositorio GitHub em origin")

    branch = _run_command(["git", "rev-parse", "--abbrev-ref", "HEAD"]).stdout.strip() or "master"
    workflow = _run_command(
        ["gh", "workflow", "run", "atualizar-capa.yml", "-R", repo, "--ref", branch],
        timeout=60,
    )
    if workflow.returncode != 0:
        detail = (workflow.stderr or workflow.stdout).strip()
        raise RuntimeError(f"Push concluido, mas o workflow nao foi disparado: {detail}")

    return {
        "ok": True,
        "committed": committed,
        "repo": repo,
        "branch": branch,
        "message": "Composicao publicada e workflow disparado no GitHub.",
        "actions_url": f"https://github.com/{repo}/actions",
    }


def _current_layout() -> BannerLayout:
    if BANNER_PATH.exists():
        return load_layout(BANNER_PATH)
    return BannerLayout(fundo=BackgroundSettings())


def _library_for(layout: BannerLayout) -> list[LibraryImage]:
    return scan_library(ROOT, layout.fundo.pasta, CATALOG_PATH)


def _preview_selection(
    layout: BannerLayout, library: list[LibraryImage]
) -> tuple[LibraryImage | None, int, int]:
    total = len(library)
    if not library:
        return None, 0, 0
    desired = layout.fundo.imagem
    if desired:
        for index, image in enumerate(library):
            if image.arquivo == desired:
                return image, index, total
    return library[0], 0, total


def _state_payload() -> dict[str, Any]:
    config = load_config(CONFIG_PATH)
    metrics = load_metrics(METRICS_PATH)
    timeline = load_timeline(PROJECTS_PATH)
    layout = _current_layout()
    library = _library_for(layout)
    image, image_index, total = _preview_selection(layout, library)
    now = now_in_timezone(config.fuso_horario)
    market = load_snapshot(MARKET_PATH)
    context = build_context(config, metrics, timeline, now, image, image_index, total, market=market)
    rotation = load_rotation_state(STATE_PATH)
    return {
        "layout": layout.to_dict(),
        "biblioteca": [
            {
                "arquivo": item.arquivo,
                "titulo": item.titulo,
                "descricao": item.descricao,
                "url": "/" + item.arquivo,
            }
            for item in library
        ],
        "campos": available_fields(context),
        "extras": {
            "pasta": layout.fundo.pasta,
            "total_imagens": total,
            "largura": config.image.largura,
            "altura": config.image.altura,
            "fuso_horario": config.fuso_horario,
            "modo_rotacao": layout.fundo.modo,
            "proximo_indice": rotation.get("proximo_indice", 0),
            "imagem_preview": image.arquivo if image else "",
            "mercado_atualizado": context.get("mercado.atualizado", ""),
            "mercado_total": len(market.indicadores) if market is not None else 0,
        },
    }


def _render_preview(payload: Any) -> bytes:
    if isinstance(payload, dict) and "layout" in payload:
        payload = payload["layout"]
    layout = BannerLayout.from_payload(payload)
    config = load_config(CONFIG_PATH)
    metrics = load_metrics(METRICS_PATH)
    timeline = load_timeline(PROJECTS_PATH)
    library = _library_for(layout)
    image, image_index, total = _preview_selection(layout, library)
    now = now_in_timezone(config.fuso_horario)
    market = load_snapshot(MARKET_PATH)
    context = build_context(config, metrics, timeline, now, image, image_index, total, market=market)
    width = min(1584, config.image.largura)
    height = max(1, round(width * config.image.altura / max(1, config.image.largura)))
    image_path = resolve_asset(ROOT, image.arquivo) if image is not None else None
    with tempfile.TemporaryDirectory() as directory:
        output = Path(directory) / "preview.png"
        render_overlay_banner(
            config,
            layout,
            image_path,
            context,
            output,
            width=width,
            height=height,
            root=ROOT,
        )
        return output.read_bytes()


def _sanitize_stem(name: str) -> str:
    stem = Path(name or "").stem
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", stem).strip("-._")
    return cleaned[:60] or "imagem"


def _unique_target(directory: Path, stem: str, extension: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    candidate = directory / f"{stem}{extension}"
    counter = 2
    while candidate.exists():
        candidate = directory / f"{stem}-{counter}{extension}"
        counter += 1
    return candidate


def _normalize_image_bytes(image_bytes: bytes) -> tuple[bytes, str, int, int, str]:
    if len(image_bytes) > MAX_IMAGE_BYTES:
        raise ValueError("Imagem muito grande (limite de 25 MB)")
    try:
        with Image.open(io.BytesIO(image_bytes)) as source:
            source.load()
            width, height = source.size
            detected = (source.format or "PNG").upper()
    except (UnidentifiedImageError, OSError) as error:
        raise ValueError("Arquivo de imagem invalido") from error
    if detected in FORMAT_EXTENSIONS and detected != "BMP":
        return image_bytes, FORMAT_EXTENSIONS[detected], width, height, detected
    with Image.open(io.BytesIO(image_bytes)) as source:
        converted = source.convert("RGBA" if source.mode in ("RGBA", "LA", "P") else "RGB")
        buffer = io.BytesIO()
        converted.save(buffer, format="PNG", optimize=True)
        return buffer.getvalue(), ".png", width, height, "PNG"


def _decode_image(payload: dict[str, Any]) -> tuple[bytes, str, int, int, str]:
    data_url = str(payload.get("data", ""))
    if not data_url.startswith("data:image/") or "," not in data_url:
        raise ValueError("Envie um arquivo de imagem PNG, JPG ou WEBP")
    encoded = data_url.split(",", 1)[1]
    try:
        image_bytes = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error) as error:
        raise ValueError("Imagem em base64 invalida") from error
    return _normalize_image_bytes(image_bytes)


def _handle_upload(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("Payload invalido")
    data_bytes, extension, width, height, _ = _decode_image(payload)
    destination = str(payload.get("destino", "biblioteca")).lower()
    name = str(payload.get("nome", "") or "imagem")
    if destination == "elemento":
        folder = ELEMENTS_FOLDER
    elif destination == "biblioteca":
        layout = _current_layout()
        folder = normalize_asset_path(layout.fundo.pasta) or DEFAULT_FOLDER
    else:
        raise ValueError("Destino invalido: use 'biblioteca' ou 'elemento'")
    directory = ROOT / folder
    target = _unique_target(directory, _sanitize_stem(name), extension)
    target.write_bytes(data_bytes)
    arquivo = target.relative_to(ROOT).as_posix()
    return {
        "ok": True,
        "arquivo": arquivo,
        "url": "/" + arquivo,
        "titulo": title_from_filename(arquivo) if destination == "biblioteca" else Path(name).name,
        "descricao": "",
        "rotulo": Path(name).name,
        "largura": width,
        "altura": height,
    }


def _choose_folder_dialog() -> str | None:
    if sys.platform != "win32":
        return None
    script = (
        "Add-Type -AssemblyName System.Windows.Forms; "
        "Add-Type -AssemblyName System.Drawing; "
        "$owner = New-Object System.Windows.Forms.Form; "
        "$owner.TopMost = $true; "
        "$owner.ShowInTaskbar = $false; "
        "$owner.StartPosition = 'Manual'; "
        "$owner.Location = New-Object System.Drawing.Point(-3000, -3000); "
        "$owner.Size = New-Object System.Drawing.Size(1, 1); "
        "$dialog = New-Object System.Windows.Forms.FolderBrowserDialog; "
        "$dialog.Description = 'Selecione a pasta com as capas/banners'; "
        "$dialog.ShowNewFolderButton = $false; "
        "if ($dialog.ShowDialog($owner) -eq [System.Windows.Forms.DialogResult]::OK) { "
        "[Console]::Out.Write($dialog.SelectedPath) }; "
        "$owner.Dispose()"
    )
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-STA", "-Command", script],
            capture_output=True,
            text=True,
            timeout=600,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    chosen = (result.stdout or "").strip()
    return chosen or None


def _import_folder(source: Path) -> dict[str, Any]:
    if not source.is_dir():
        raise ValueError(f"Pasta nao encontrada: {source}")
    layout = _current_layout()
    folder = normalize_asset_path(layout.fundo.pasta) or DEFAULT_FOLDER
    directory = ROOT / folder
    files = sorted(
        (path for path in source.rglob("*") if path.is_file() and path.suffix.lower() in SOURCE_EXTENSIONS),
        key=lambda path: str(path).lower(),
    )
    limited = files[:MAX_FOLDER_IMPORT]
    ignoradas = len(files) - len(limited)
    added: list[dict[str, Any]] = []
    falhas = 0
    for path in limited:
        try:
            normalized, extension, width, height, _ = _normalize_image_bytes(path.read_bytes())
            target = _unique_target(directory, _sanitize_stem(path.name), extension)
            target.write_bytes(normalized)
            arquivo = target.relative_to(ROOT).as_posix()
            added.append(
                {
                    "arquivo": arquivo,
                    "url": "/" + arquivo,
                    "titulo": title_from_filename(arquivo),
                    "descricao": "",
                    "largura": width,
                    "altura": height,
                }
            )
        except Exception:  # noqa: BLE001
            falhas += 1
    return {
        "ok": True,
        "pasta": str(source),
        "destino": folder,
        "adicionadas": added,
        "falhas": falhas,
        "ignoradas": ignoradas,
        "message": f"{len(added)} imagem(ns) importada(s) de {source}.",
    }


class EditorHandler(BaseHTTPRequestHandler):
    server_version = "CapaVivaEditor/2.0"

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return

    def _send(self, status: int, body: bytes, content_type: str, cache: bool = False) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        if not cache:
            self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, payload: Any, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8")

    def _read_json(self) -> Any:
        try:
            length = int(self.headers.get("Content-Length", "0") or "0")
        except ValueError as error:
            raise ValueError("Content-Length invalido") from error
        if length <= 0:
            return {}
        if length > MAX_BODY_BYTES:
            raise ValueError("Corpo da requisicao muito grande")
        raw = self.rfile.read(length)
        try:
            return json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise ValueError("JSON invalido no corpo da requisicao") from error

    def do_GET(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if path in ("/", "/index.html"):
            if not EDITOR_HTML.is_file():
                self._send_json({"error": "editor/index.html nao encontrado"}, status=404)
                return
            self._send(200, EDITOR_HTML.read_bytes(), "text/html; charset=utf-8")
            return

        if path == "/api/state":
            try:
                self._send_json(_state_payload())
            except Exception as error:  # noqa: BLE001
                self._send_json({"error": str(error)}, status=500)
            return

        if path.startswith("/assets/"):
            relative = path[len("/assets/") :]
            candidate = (ASSETS_DIR / relative).resolve()
            assets_root = ASSETS_DIR.resolve()
            if assets_root not in candidate.parents or not candidate.is_file():
                self._send_json({"error": "Arquivo nao encontrado"}, status=404)
                return
            content_type = mimetypes.guess_type(candidate.name)[0] or "application/octet-stream"
            self._send(200, candidate.read_bytes(), content_type, cache=True)
            return

        self._send_json({"error": "Rota nao encontrada"}, status=404)

    def do_POST(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        try:
            if path == "/api/preview":
                payload = self._read_json()
                data = _render_preview(payload)
                self._send(200, data, "image/png")
                return

            if path == "/api/save":
                payload = self._read_json()
                layout = BannerLayout.from_payload(payload)
                save_layout(BANNER_PATH, layout)
                self._send_json({"ok": True, "message": "Composicao salva em data/banner.json."})
                return

            if path == "/api/upload-imagem":
                payload = self._read_json()
                self._send_json(_handle_upload(payload))
                return

            if path == "/api/importar-pasta":
                payload = self._read_json()
                requested = str(payload.get("caminho", "") or "").strip() if isinstance(payload, dict) else ""
                if requested:
                    source = Path(requested)
                else:
                    chosen = _choose_folder_dialog()
                    if not chosen:
                        self._send_json(
                            {
                                "ok": False,
                                "cancelado": True,
                                "message": "Selecao de pasta cancelada.",
                            }
                        )
                        return
                    source = Path(chosen)
                self._send_json(_import_folder(source))
                return

            if path == "/api/refresh-market":
                _snapshot, errors = refresh_market_file(MARKET_PATH)
                fresh = _state_payload()
                self._send_json(
                    {
                        "ok": True,
                        "campos": fresh["campos"],
                        "extras": fresh["extras"],
                        "mercado_atualizado": fresh["extras"]["mercado_atualizado"],
                        "avisos": errors,
                    }
                )
                return

            if path == "/api/publish":
                payload = self._read_json()
                layout = BannerLayout.from_payload(payload)
                save_layout(BANNER_PATH, layout)
                result = _publish_to_github()
                self._send_json(result)
                return

            self._send_json({"error": "Rota nao encontrada"}, status=404)
        except ValueError as error:
            self._send_json({"error": str(error)}, status=400)
        except Exception as error:  # noqa: BLE001
            self._send_json({"error": str(error)}, status=500)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Editor visual do banner Capa Viva")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-open", action="store_true", help="Nao abrir o navegador automaticamente")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    server = ThreadingHTTPServer((args.host, args.port), EditorHandler)
    url = f"http://{args.host}:{args.port}/"
    print(f"Editor Capa Viva rodando em {url}", flush=True)
    print("Pressione Ctrl+C para encerrar.", flush=True)
    if not args.no_open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nEditor encerrado.", flush=True)
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
