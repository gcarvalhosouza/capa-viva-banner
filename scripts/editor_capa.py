"""Editor visual local para configurar o banner e publicar no GitHub."""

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

from capa_viva.config import load_config  # noqa: E402
from capa_viva.editor import (  # noqa: E402
    config_to_state,
    render_preview,
    save_editor_state,
)
from capa_viva.metrics import load_metrics  # noqa: E402
from capa_viva.projects import (  # noqa: E402
    load_timeline,
    save_timeline,
    timeline_from_payload,
)

CONFIG_PATH = ROOT / "config.toml"
METRICS_PATH = ROOT / "data" / "metricas.json"
PROJECTS_PATH = ROOT / "data" / "projetos.json"
HISTORY_PATH = ROOT / "data" / "historico.json"
EDITOR_HTML = ROOT / "editor" / "index.html"
ASSETS_DIR = ROOT / "assets"
DEFAULT_BACKGROUND = "assets/fundo-padrao.png"
MAX_BODY_BYTES = 16 * 1024 * 1024
MAX_IMAGE_BYTES = 12 * 1024 * 1024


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
    add = _run_command(["git", "add", "config.toml", "data/metricas.json", "data/projetos.json", "assets"])
    if add.returncode != 0:
        raise RuntimeError(f"git add falhou: {(add.stderr or add.stdout).strip()}")

    staged = _run_command(["git", "diff", "--cached", "--quiet"])
    committed = False
    if staged.returncode != 0:
        commit = _run_command(["git", "commit", "-m", "feat: atualiza visual e metricas pelo editor"])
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
        "message": "Alteracoes publicadas e workflow disparado no GitHub.",
        "actions_url": f"https://github.com/{repo}/actions",
    }


class EditorHandler(BaseHTTPRequestHandler):
    server_version = "CapaVivaEditor/1.0"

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
                config = load_config(CONFIG_PATH)
                metrics = load_metrics(METRICS_PATH)
                state = config_to_state(config, metrics)
                state.update(load_timeline(PROJECTS_PATH).to_payload())
                state["extras"] = {
                    "background_padrao": DEFAULT_BACKGROUND,
                    "background_padrao_url": "/assets/fundo-padrao.png",
                }
                self._send_json(state)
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
                timeline = (
                    timeline_from_payload(payload)
                    if isinstance(payload, dict) and "projetos" in payload
                    else load_timeline(PROJECTS_PATH)
                )
                with tempfile.TemporaryDirectory() as directory:
                    output = Path(directory) / "preview.png"
                    render_preview(payload, CONFIG_PATH, HISTORY_PATH, output, timeline=timeline)
                    data = output.read_bytes()
                self._send(200, data, "image/png")
                return

            if path == "/api/save":
                payload = self._read_json()
                save_editor_state(payload, CONFIG_PATH, METRICS_PATH)
                if isinstance(payload, dict) and "projetos" in payload:
                    save_timeline(PROJECTS_PATH, timeline_from_payload(payload))
                self._send_json({"ok": True, "message": "Configuracao, indicadores e projetos salvos."})
                return

            if path == "/api/upload-background":
                payload = self._read_json()
                if not isinstance(payload, dict):
                    raise ValueError("Payload invalido")
                data_url = str(payload.get("data", ""))
                if not data_url.startswith("data:image/") or "," not in data_url:
                    raise ValueError("Envie um arquivo de imagem PNG, JPG ou WEBP")
                encoded = data_url.split(",", 1)[1]
                try:
                    image_bytes = base64.b64decode(encoded, validate=True)
                except (ValueError, binascii.Error) as error:
                    raise ValueError("Imagem em base64 invalida") from error
                if len(image_bytes) > MAX_IMAGE_BYTES:
                    raise ValueError("Imagem muito grande (limite de 12 MB)")
                try:
                    with Image.open(io.BytesIO(image_bytes)) as source:
                        source.load()
                        converted = source.convert("RGB")
                        if converted.width > 2400:
                            ratio = 2400 / converted.width
                            converted = converted.resize(
                                (2400, max(1, int(converted.height * ratio))),
                                Image.Resampling.LANCZOS,
                            )
                        ASSETS_DIR.mkdir(parents=True, exist_ok=True)
                        target = ASSETS_DIR / "fundo.png"
                        temporary = ASSETS_DIR / ".fundo.tmp.png"
                        converted.save(temporary, format="PNG", optimize=True)
                        temporary.replace(target)
                        width, height = converted.size
                except (UnidentifiedImageError, OSError) as error:
                    raise ValueError("Arquivo de imagem invalido") from error
                self._send_json(
                    {
                        "ok": True,
                        "path": "assets/fundo.png",
                        "width": width,
                        "height": height,
                        "message": "Background enviado com sucesso.",
                    }
                )
                return

            if path == "/api/publish":
                payload = self._read_json()
                save_editor_state(payload, CONFIG_PATH, METRICS_PATH)
                if isinstance(payload, dict) and "projetos" in payload:
                    save_timeline(PROJECTS_PATH, timeline_from_payload(payload))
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
