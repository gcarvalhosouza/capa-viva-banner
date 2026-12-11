"""Sobe o banner gerado para a capa do LinkedIn usando Playwright."""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import TYPE_CHECKING

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Locator, Page, sync_playwright
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

if TYPE_CHECKING:
    from capa_viva.config import Config

ROOT = Path(__file__).resolve().parent.parent

DEFAULT_BANNER = ROOT / "public" / "banner.png"
DEFAULT_PROFILE_DIR = ROOT / ".perfil-navegador"
DEFAULT_CONFIG = ROOT / "config.toml"

LOGIN_MARKERS = ("login", "authwall", "checkpoint", "signin", "uas/login")
COVER_WORDS = ("cover", "capa", "banner", "background", "fundo")
EDIT_PATTERN = re.compile(
    r"(editar|edit|alterar|change).{0,30}(capa|cover)|(capa|cover).{0,30}(editar|edit|alterar|change)",
    re.IGNORECASE,
)
SAVE_PATTERN = re.compile(r"^(salvar|guardar|save|publicar)$", re.IGNORECASE)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Upload automatico da capa do LinkedIn")
    parser.add_argument("--banner", type=Path, default=DEFAULT_BANNER)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--slug", default=None, help="Usuario do LinkedIn (linkedin.com/in/...)")
    parser.add_argument("--profile-url", default=None, help="URL completa do perfil")
    parser.add_argument("--browser-dir", type=Path, default=DEFAULT_PROFILE_DIR)
    parser.add_argument("--channel", default=None, help="Canal do navegador (chrome, msedge)")
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--dry-run", action="store_true", help="Seleciona a imagem mas nao salva")
    parser.add_argument(
        "--remote-url", default=None, help="URL do banner remoto para comparar antes de subir"
    )
    parser.add_argument("--force", action="store_true", help="Sobe mesmo que o banner remoto seja identico")
    parser.add_argument("--timeout", type=int, default=45000)
    return parser


def _remote_matches(banner: Path, remote_url: str) -> bool:
    try:
        with urllib.request.urlopen(remote_url, timeout=30) as response:
            remote = response.read()
    except (urllib.error.URLError, OSError) as error:
        print(f"Nao foi possivel baixar o banner remoto: {error}")
        return False
    local = banner.read_bytes()
    return hashlib.sha256(local).digest() == hashlib.sha256(remote).digest()


def _load_config(path: Path) -> Config:
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from capa_viva.config import load_config

    return load_config(path)


def _resolve_profile_url(args: argparse.Namespace) -> str:
    profile_url = args.profile_url
    if isinstance(profile_url, str) and profile_url:
        return profile_url.rstrip("/")
    slug = args.slug
    if not slug:
        config = _load_config(args.config)
        slug = config.profile.linkedin_slug
    if not slug:
        raise SystemExit("Informe --slug, --profile-url ou preencha linkedin_slug no config.toml")
    return f"https://www.linkedin.com/in/{slug.strip('/')}"


def _is_login_page(page: Page) -> bool:
    url = page.url.lower()
    return any(marker in url for marker in LOGIN_MARKERS)


def _wait_for_login(page: Page, profile_url: str, timeout: int) -> None:
    page.goto(profile_url, wait_until="domcontentloaded", timeout=timeout)
    if not _is_login_page(page):
        return
    print("Sessao expirada: faca login no navegador aberto e aguarde o redirect.")
    try:
        page.wait_for_url(re.compile(r"linkedin\.com/(in|feed)/"), timeout=timeout * 2)
    except PlaywrightTimeoutError:
        input("Pressione Enter aqui depois de concluir o login... ")
    page.goto(profile_url, wait_until="domcontentloaded", timeout=timeout)


def _current_cover_source(page: Page) -> str:
    try:
        element = page.locator('img[alt*="capa" i], img[alt*="cover" i]').first
        source = element.get_attribute("src")
        return source if isinstance(source, str) else ""
    except PlaywrightError:
        return ""


def _find_cover_input(page: Page) -> Locator | None:
    inputs = page.locator('input[type="file"]')
    total = inputs.count()
    image_inputs: list[Locator] = []
    named_inputs: list[Locator] = []
    for index in range(total):
        item = inputs.nth(index)
        accept = (item.get_attribute("accept") or "").lower()
        attributes = " ".join(
            filter(
                None,
                [
                    item.get_attribute("name") or "",
                    item.get_attribute("id") or "",
                    item.get_attribute("aria-label") or "",
                ],
            )
        ).lower()
        if "image" in accept:
            image_inputs.append(item)
        if any(word in attributes for word in COVER_WORDS):
            named_inputs.append(item)
    if named_inputs:
        return named_inputs[-1]
    if image_inputs:
        return image_inputs[-1]
    if total >= 2:
        return inputs.nth(total - 1)
    if total == 1:
        return inputs.nth(0)
    return None


def _select_file(page: Page, banner: Path, timeout: int) -> bool:
    cover_input = _find_cover_input(page)
    if cover_input is not None:
        try:
            cover_input.set_input_files(str(banner))
            print(f"Imagem enviada para o campo de capa: {banner}")
            return True
        except PlaywrightError as error:
            print(f"Falha ao usar o input direto: {error}")

    try:
        with page.expect_file_chooser(timeout=timeout) as chooser_info:
            page.get_by_text(EDIT_PATTERN).first.click()
        chooser_info.value.set_files(str(banner))
        print(f"Imagem enviada pelo seletor de arquivos: {banner}")
        return True
    except (PlaywrightTimeoutError, PlaywrightError) as error:
        print(f"Nao foi possivel abrir o seletor de capa: {error}")
        return False


def _save(page: Page, timeout: int) -> bool:
    try:
        button = page.get_by_role("button", name=SAVE_PATTERN).last
        button.click(timeout=timeout)
        page.wait_for_timeout(2500)
        return True
    except (PlaywrightTimeoutError, PlaywrightError) as error:
        print(f"Botao de salvar nao encontrado: {error}")
        return False


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    banner = args.banner.resolve()
    if not banner.exists():
        raise SystemExit(f"Banner nao encontrado: {banner}. Rode: python -m capa_viva generate")

    profile_url = _resolve_profile_url(args)
    args.browser_dir.mkdir(parents=True, exist_ok=True)
    output_dir = ROOT / "output"
    output_dir.mkdir(parents=True, exist_ok=True)

    remote_url = args.remote_url
    if isinstance(remote_url, str) and remote_url and not args.force and _remote_matches(banner, remote_url):
        print("Banner remoto identico ao local. Upload dispensado.")
        return 0

    with sync_playwright() as playwright:
        context = playwright.chromium.launch_persistent_context(
            user_data_dir=str(args.browser_dir),
            headless=args.headless,
            channel=args.channel,
            args=["--disable-blink-features=AutomationControlled", "--start-maximized"],
            viewport={"width": 1440, "height": 900},
        )
        page = context.pages[0] if context.pages else context.new_page()
        page.set_default_timeout(args.timeout)

        try:
            _wait_for_login(page, profile_url, args.timeout)
            before = _current_cover_source(page)
            page.goto(f"{profile_url}/edit/", wait_until="domcontentloaded", timeout=args.timeout)
            page.wait_for_timeout(2000)

            if not _select_file(page, banner, args.timeout):
                context.close()
                return 1

            page.wait_for_timeout(1500)
            if args.dry_run:
                page.screenshot(path=str(output_dir / "dry-run.png"), full_page=True)
                print(f"Dry-run: imagem selecionada, sem salvar. Evidencia: {output_dir / 'dry-run.png'}")
                context.close()
                return 0

            saved = _save(page, args.timeout)
            page.screenshot(path=str(output_dir / "ultimo-upload.png"), full_page=True)
            page.goto(profile_url, wait_until="domcontentloaded", timeout=args.timeout)
            after = _current_cover_source(page)
            context.close()
        except (PlaywrightTimeoutError, PlaywrightError) as error:
            context.close()
            print(f"Falha no upload: {error}")
            return 1

    if saved and before and after and before != after:
        print(f"Capa atualizada com sucesso. Nova imagem: {after[:120]}")
        return 0
    if saved:
        print("Upload concluido. Confira a capa no perfil (o LinkedIn pode cachear a imagem).")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
