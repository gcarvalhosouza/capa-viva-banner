"""Sobe o banner gerado para a capa do LinkedIn usando Playwright."""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

from playwright.sync_api import Browser, BrowserContext, Locator, Page, Playwright, sync_playwright
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from capa_viva.linkedin import (  # noqa: E402
    filter_linkedin_state,
    has_linkedin_session,
    load_linkedin_state,
)

DEFAULT_BANNER = ROOT / "public" / "banner.png"
DEFAULT_PROFILE_DIR = ROOT / ".perfil-navegador"
ME_URL = "https://www.linkedin.com/in/me/"

LOGIN_MARKERS = ("login", "authwall", "checkpoint", "signin", "uas/login")

COVER_EDIT_SELECTORS = (
    '[componentkey*="cover_edit_button"]',
    'button[aria-label*="imagem de fundo" i]',
    'button[aria-label*="Adicionar imagem de fundo" i]',
    'button[aria-label*="background image" i]',
    'button[aria-label*="background photo" i]',
    'button[aria-label*="capa" i]',
    'button[aria-label*="cover" i]',
    'button:has-text("Editar capa")',
    'button:has-text("Edit cover")',
    'button:has-text("Adicionar imagem de fundo")',
    'button:has-text("Foto de fundo")',
    'button:has-text("Background photo")',
)
MENU_COVER_PATTERN = re.compile(
    r"(adicionar|editar|alterar|add|edit|change).{0,20}(imagem de capa|foto de capa|cover|background)",
    re.IGNORECASE,
)
CHANGE_PHOTO_PATTERN = re.compile(r"^(alterar foto|change photo)$", re.IGNORECASE)
UPLOAD_BUTTON_PATTERN = re.compile(
    r"(carregar foto|upload single photo|upload photo)",
    re.IGNORECASE,
)
SAVE_BUTTON_PATTERN = re.compile(
    r"^(salvar alterações|save changes|aplicar|apply|salvar|save|concluir|done)$",
    re.IGNORECASE,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Upload automatico da capa do LinkedIn")
    parser.add_argument("--banner", type=Path, default=DEFAULT_BANNER)
    parser.add_argument("--slug", default=None, help="Usuario opcional do LinkedIn (padrao: conta logada)")
    parser.add_argument("--profile-url", default=None, help="URL opcional do perfil (padrao: conta logada)")
    parser.add_argument("--browser-dir", type=Path, default=DEFAULT_PROFILE_DIR)
    parser.add_argument(
        "--channel",
        default="chrome",
        help="Canal do navegador (chrome, msedge ou bundled para o Chromium instalado pelo Playwright)",
    )
    parser.add_argument(
        "--storage-state",
        type=Path,
        default=None,
        help="Arquivo storage_state.json com a sessao do LinkedIn (usado no CI sem perfil persistente)",
    )
    parser.add_argument(
        "--save-storage-state",
        type=Path,
        default=None,
        help="Salva o estado atualizado (cookies rotacionados pelo LinkedIn) neste arquivo",
    )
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


def _resolve_target_url(args: argparse.Namespace) -> str:
    if isinstance(args.profile_url, str) and args.profile_url.strip():
        return args.profile_url.strip().rstrip("/")
    if isinstance(args.slug, str) and args.slug.strip():
        return f"https://www.linkedin.com/in/{args.slug.strip('/')}"
    return ME_URL


def _is_login_page(page: Page) -> bool:
    url = page.url.lower()
    if any(marker in url for marker in LOGIN_MARKERS):
        return True
    try:
        login_fields = page.locator(
            'input#username, input[name="session_key"], input#password, input[name="session_password"]'
        )
        return login_fields.count() > 0
    except PlaywrightError:
        return False


def _wait_for_login(page: Page, target_url: str, timeout: int, allow_interactive: bool) -> str:
    page.goto(target_url, wait_until="domcontentloaded", timeout=timeout)
    page.wait_for_timeout(3000)

    if _is_login_page(page):
        if not allow_interactive:
            raise RuntimeError(
                "Sessao do LinkedIn nao autenticada. Atualize o storage_state/secret com um login valido."
            )
        print("Sessao nao autenticada: faca login no navegador aberto e aguarde o redirect...")
        try:
            page.wait_for_url(re.compile(r"linkedin\.com/(in|feed)/"), timeout=max(timeout * 4, 180000))
        except PlaywrightTimeoutError as error:
            raise RuntimeError("Tempo esgotado aguardando login no LinkedIn.") from error
        page.goto(target_url, wait_until="domcontentloaded", timeout=timeout)
        page.wait_for_timeout(3000)

    resolved_url = page.url.split("?")[0].rstrip("/")
    if "/in/" not in resolved_url.lower() or resolved_url.lower().endswith("/in/me"):
        page.wait_for_timeout(2000)
        resolved_url = page.url.split("?")[0].rstrip("/")
    return resolved_url


def _current_cover_source(page: Page) -> str:
    try:
        element = page.locator('img[alt*="capa" i], img[alt*="cover" i]').first
        if element.count() == 0:
            return ""
        source = element.get_attribute("src")
        return source if isinstance(source, str) else ""
    except PlaywrightError:
        return ""


def _click_first_visible(
    locator: Locator,
    timeout: int = 15000,
    *,
    deadline: float | None = None,
    no_wait_after: bool = False,
    force: bool = False,
) -> bool:
    call_deadline = deadline if deadline is not None else time.monotonic() + timeout / 1000
    total = min(locator.count(), 12)
    for index in range(total):
        remaining = call_deadline - time.monotonic()
        if remaining <= 0:
            return False
        candidate = locator.nth(index)
        try:
            if candidate.is_visible():
                effective_timeout = max(1, int(min(timeout, remaining * 1000)))
                candidate.click(
                    timeout=effective_timeout,
                    no_wait_after=no_wait_after,
                    force=force,
                )
                return True
        except PlaywrightError:
            continue
    return False


def _open_cover_menu(page: Page, timeout: int) -> bool:
    deadline = time.monotonic() + timeout
    for selector in COVER_EDIT_SELECTORS:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return False
        click_timeout = max(1, int(min(remaining, 8000)))
        if _click_first_visible(page.locator(selector), timeout=click_timeout, deadline=deadline):
            page.wait_for_timeout(1200)
            return True
    return False


def _js_click_cover_menu_item(page: Page) -> str | None:
    result = page.evaluate(
        """() => {
            const items = Array.from(document.querySelectorAll('[role="menu"] [role="menuitem"]'));
            const re = new RegExp(
                '(adicionar|editar|alterar|add|edit|change).{0,30}' +
                '(imagem de capa|foto de capa|cover|background|fundo)',
                'i'
            );
            let target = items.find((el) => re.test((el.innerText || '').trim()));
            if (!target) target = items[0];
            if (!target) return null;
            const text = (target.innerText || '').trim();
            target.click();
            return text;
        }"""
    )
    return str(result) if isinstance(result, str) else None


def _js_click_change_photo(page: Page) -> str | None:
    result = page.evaluate(
        """() => {
            const items = Array.from(document.querySelectorAll('a, button'));
            const re = /^(alterar foto|change photo)$/i;
            const target = items.find(
                (el) => re.test((el.innerText || '').trim()) && el.offsetParent !== null
            );
            if (!target) return null;
            const text = (target.innerText || '').trim();
            target.click();
            return text;
        }"""
    )
    return str(result) if isinstance(result, str) else None


def _js_click_upload_button(page: Page) -> str | None:
    result = page.evaluate(
        """() => {
            const items = Array.from(document.querySelectorAll('button'));
            const re = /(carregar foto|upload single photo|upload photo|enviar foto|selecionar foto)/i;
            const target = items.find(
                (el) => re.test((el.innerText || '').trim()) && el.offsetParent !== null
            );
            if (!target) return null;
            const text = (target.innerText || '').trim();
            target.click();
            return text;
        }"""
    )
    return str(result) if isinstance(result, str) else None


def _click_and_attach_file(
    page: Page, banner: Path, click_action: Callable[[], str | None]
) -> tuple[str | None, bool]:
    clicked: str | None = None
    try:
        with page.expect_file_chooser(timeout=4000) as chooser_info:
            clicked = click_action()
        if clicked is None:
            return None, False
        chooser_info.value.set_files(str(banner))
        page.wait_for_timeout(3000)
        return clicked, True
    except PlaywrightTimeoutError:
        return clicked, False


def _set_files_from_inputs(page: Page, banner: Path) -> bool:
    file_inputs = page.locator('input[type="file"]')
    total = file_inputs.count()
    if total == 0:
        return False
    try:
        file_inputs.last.set_input_files(str(banner))
        page.wait_for_timeout(3000)
        return True
    except PlaywrightError as error:
        print(f"  falha ao definir arquivo no input: {error}", flush=True)
        return False


def _select_banner_file(page: Page, banner: Path, timeout: int) -> tuple[bool, bool]:
    print("  aguardando menu de capa...", flush=True)
    page.wait_for_timeout(1500)
    menu_items = page.locator('[role="menu"] [role="menuitem"]')
    if menu_items.count() > 0:
        print(f"  menu de capa com {menu_items.count()} itens", flush=True)
        clicked, uploaded = _click_and_attach_file(page, banner, lambda: _js_click_cover_menu_item(page))
        if clicked is None:
            return False, False
        print(f"  item clicado: {clicked}", flush=True)
        if uploaded:
            print("  arquivo selecionado direto pelo menu", flush=True)
            return True, True
        page.wait_for_timeout(1500)

    page.wait_for_timeout(1000)
    if _set_files_from_inputs(page, banner):
        print("  arquivo definido via input file", flush=True)
        return True, True

    clicked, uploaded = _click_and_attach_file(page, banner, lambda: _js_click_change_photo(page))
    if clicked is not None:
        print(f"  botao clicado: {clicked}", flush=True)
        if uploaded:
            print("  arquivo selecionado via alterar foto", flush=True)
            return True, True
        page.wait_for_timeout(1500)

    clicked, uploaded = _click_and_attach_file(page, banner, lambda: _js_click_upload_button(page))
    if clicked is not None:
        print(f"  botao clicado: {clicked}", flush=True)
        if uploaded:
            print("  arquivo selecionado via botao de upload", flush=True)
            return True, True

    if _set_files_from_inputs(page, banner):
        print("  arquivo definido via input file (fallback)", flush=True)
        return True, True

    upload_buttons = page.locator("button").filter(has_text=UPLOAD_BUTTON_PATTERN)
    print(f"  botoes de upload encontrados: {upload_buttons.count()}", flush=True)
    return True, False


def _upload_file(page: Page, banner: Path, timeout: int) -> bool:
    page.wait_for_timeout(1500)
    upload_buttons = page.locator("button").filter(has_text=UPLOAD_BUTTON_PATTERN)
    total = min(upload_buttons.count(), 6)
    print(f"  tentando upload em {total} botao(oes)", flush=True)
    for index in range(total - 1, -1, -1):
        button = upload_buttons.nth(index)
        try:
            if not button.is_visible():
                continue
            with page.expect_file_chooser(timeout=min(timeout, 8000)) as chooser_info:
                button.click(timeout=5000)
            chooser_info.value.set_files(str(banner))
            page.wait_for_timeout(3000)
            return True
        except (PlaywrightTimeoutError, PlaywrightError) as error:
            print(f"  tentativa de upload no botao [{index}] falhou: {error}", flush=True)
            continue

    file_inputs = page.locator('input[type="file"]')
    print(f"  inputs de arquivo encontrados: {file_inputs.count()}", flush=True)
    if file_inputs.count() > 0:
        try:
            file_inputs.last.set_input_files(str(banner))
            page.wait_for_timeout(3000)
            return True
        except PlaywrightError as error:
            print(f"  falha ao enviar arquivo via input direto: {error}", flush=True)

    return False


def _save_cover(page: Page, timeout: int) -> bool:
    page.wait_for_timeout(1500)
    enabled_buttons = page.locator("button:not([disabled])").filter(has_text=SAVE_BUTTON_PATTERN)
    clicked_any = False
    for index in range(min(enabled_buttons.count(), 10) - 1, -1, -1):
        button = enabled_buttons.nth(index)
        try:
            if button.is_visible() and button.is_enabled():
                button.click(timeout=min(timeout, 10000))
                clicked_any = True
                page.wait_for_timeout(4000)
                break
        except PlaywrightError:
            continue

    if not clicked_any:
        return False

    # Caso o fluxo retorne para o modal anterior com um botao "Salvar" agora habilitado
    secondary = page.locator("button").filter(has_text=re.compile(r"^(salvar|save)$", re.IGNORECASE))
    for index in range(min(secondary.count(), 10) - 1, -1, -1):
        button = secondary.nth(index)
        try:
            if button.is_visible() and button.is_enabled():
                button.click(timeout=min(timeout, 10000))
                page.wait_for_timeout(4000)
                break
        except PlaywrightError:
            continue
    return True


def _run_upload_on_page(
    page: Page,
    banner: Path,
    args: argparse.Namespace,
    output_dir: Path,
    allow_interactive: bool,
) -> int:
    target_url = _resolve_target_url(args)
    profile_url = _wait_for_login(page, target_url, args.timeout, allow_interactive)
    print(f"Perfil ativo detectado: {profile_url}")

    # Aguarda a pagina de edicao carregar completamente
    page.wait_for_timeout(3000)

    before = _current_cover_source(page)
    overlay_url = f"{profile_url.rstrip('/')}/edit/overlay/background-photo/"
    print(f"Abrindo editor de capa: {overlay_url}", flush=True)
    editor_opened = False
    try:
        page.goto(overlay_url, wait_until="domcontentloaded", timeout=args.timeout)
        page.wait_for_timeout(4000)
        if not _is_login_page(page) and "authwall" not in page.url.lower():
            editor_opened = True
    except PlaywrightError as error:
        print(f"Overlay direto falhou: {error}", flush=True)

    if not editor_opened:
        print("Tentando abrir editor pelo menu do perfil...", flush=True)
        page.goto(profile_url, wait_until="domcontentloaded", timeout=args.timeout)
        page.wait_for_timeout(3000)
        if not _open_cover_menu(page, args.timeout):
            page.screenshot(path=str(output_dir / "debug-selector.png"), full_page=True)
            print(
                f"Botao de editar capa nao encontrado. Screenshot: {output_dir / 'debug-selector.png'}",
                flush=True,
            )
            return 1

    print("Selecionando opcao de imagem de capa...", flush=True)
    opened, uploaded = _select_banner_file(page, banner, args.timeout)
    if not opened:
        page.screenshot(path=str(output_dir / "debug-selector.png"), full_page=True)
        print(
            f"Opcao de imagem de capa nao encontrada. Screenshot: {output_dir / 'debug-selector.png'}",
            flush=True,
        )
        return 1

    if not uploaded:
        print("Enviando arquivo do banner...", flush=True)
        if not _upload_file(page, banner, args.timeout):
            page.screenshot(path=str(output_dir / "debug-selector.png"), full_page=True)
            print(
                f"Nao foi possivel enviar a imagem. Screenshot: {output_dir / 'debug-selector.png'}",
                flush=True,
            )
            return 1

    if args.dry_run:
        page.screenshot(path=str(output_dir / "dry-run.png"), full_page=True)
        print(f"Dry-run: imagem selecionada, sem salvar. Evidencia: {output_dir / 'dry-run.png'}", flush=True)
        return 0

    print("Salvando alteracoes...", flush=True)
    if not _save_cover(page, args.timeout):
        page.screenshot(path=str(output_dir / "debug-selector.png"), full_page=True)
        print(f"Botao de salvar nao encontrado. Screenshot: {output_dir / 'debug-selector.png'}", flush=True)
        return 1

    page.goto(profile_url, wait_until="domcontentloaded", timeout=args.timeout)
    page.wait_for_timeout(3500)
    page.screenshot(path=str(output_dir / "ultimo-upload.png"), full_page=True)
    after = _current_cover_source(page)

    if before and after and before != after:
        print(f"Capa atualizada com sucesso. Nova imagem: {after[:120]}")
    elif after:
        print("Upload concluido e capa confirmada no perfil.")
    else:
        print("Upload concluido. Confira a capa no perfil (o LinkedIn pode cachear a imagem).")
    return 0


def _resolve_channel(channel: str | None) -> str | None:
    if channel is None:
        return None
    cleaned = channel.strip()
    if cleaned.lower() in ("", "bundled", "none"):
        return None
    return cleaned


def _open_session(
    playwright: Playwright, args: argparse.Namespace
) -> tuple[Page, BrowserContext, Browser | None]:
    channel = _resolve_channel(args.channel)
    launch_args = ["--disable-blink-features=AutomationControlled"]

    if args.storage_state is not None:
        state = load_linkedin_state(args.storage_state)
        print(f"Iniciando navegador com sessao do LinkedIn: {args.storage_state}")
        browser = playwright.chromium.launch(
            headless=args.headless,
            channel=channel,
            args=launch_args,
        )
        storage = {"cookies": state["cookies"], "origins": state["origins"]}
        context_meta = state.get("context")
        context_kwargs: dict[str, Any] = {
            "storage_state": cast(Any, storage),
            "viewport": {"width": 1440, "height": 900},
        }
        if isinstance(context_meta, dict):
            if isinstance(context_meta.get("locale"), str):
                context_kwargs["locale"] = context_meta["locale"]
            if isinstance(context_meta.get("timezone_id"), str):
                context_kwargs["timezone_id"] = context_meta["timezone_id"]
        else:
            context_kwargs["locale"] = "pt-BR"
        context = browser.new_context(**context_kwargs)
        page = context.new_page()
        page.set_default_timeout(args.timeout)
        return page, context, browser

    args.browser_dir.mkdir(parents=True, exist_ok=True)
    print(f"Iniciando perfil persistente do navegador: {args.browser_dir}")
    if not args.headless:
        launch_args.append("--start-maximized")
    context = playwright.chromium.launch_persistent_context(
        user_data_dir=str(args.browser_dir),
        headless=args.headless,
        channel=channel,
        args=launch_args,
        viewport={"width": 1440, "height": 900},
    )
    page = context.pages[0] if context.pages else context.new_page()
    page.set_default_timeout(args.timeout)
    return page, context, None


def _save_updated_state(context: BrowserContext, args: argparse.Namespace) -> None:
    if args.save_storage_state is None or args.storage_state is None:
        return
    try:
        original = load_linkedin_state(args.storage_state)
        updated = filter_linkedin_state(context.storage_state())
        context_meta = original.get("context")
        if isinstance(context_meta, dict):
            updated["context"] = context_meta
        if not has_linkedin_session(updated):
            print("Sessao atualizada sem cookie li_at; estado nao foi salvo.", flush=True)
            return
        old_cookies = {
            str(cookie.get("name")): cookie.get("value")
            for cookie in original["cookies"]
            if isinstance(cookie, dict)
        }
        new_cookies = {
            str(cookie.get("name")): cookie.get("value")
            for cookie in updated["cookies"]
            if isinstance(cookie, dict)
        }
        changed = [
            name
            for name in ("li_at", "JSESSIONID", "liap", "bcookie", "bscookie", "lidc")
            if old_cookies.get(name) != new_cookies.get(name)
        ]
        print(f"Cookies alterados pelo LinkedIn: {', '.join(changed) or 'nenhum'}", flush=True)
        args.save_storage_state.parent.mkdir(parents=True, exist_ok=True)
        args.save_storage_state.write_text(
            json.dumps(updated, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(f"Sessao atualizada salva em {args.save_storage_state}", flush=True)
    except (OSError, ValueError, PlaywrightError) as error:
        print(f"Nao foi possivel salvar a sessao atualizada: {error}", flush=True)


def _is_interactive_run(args: argparse.Namespace) -> bool:
    if args.headless:
        return False
    return os.environ.get("CI", "").strip().lower() not in ("1", "true", "yes")


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    banner = args.banner.resolve()
    if not banner.exists():
        raise SystemExit(f"Banner nao encontrado: {banner}. Rode: python -m capa_viva generate")

    if args.storage_state is not None:
        try:
            load_linkedin_state(args.storage_state)
        except (OSError, ValueError) as error:
            raise SystemExit(f"Storage state invalido: {error}") from error

    remote_url = args.remote_url
    if isinstance(remote_url, str) and remote_url and not args.force and _remote_matches(banner, remote_url):
        print("Banner remoto identico ao local. Upload dispensado.")
        return 0

    output_dir = ROOT / "output"
    output_dir.mkdir(parents=True, exist_ok=True)
    allow_interactive = _is_interactive_run(args)

    with sync_playwright() as playwright:
        page, context, browser = _open_session(playwright, args)
        try:
            exit_code = 1
            try:
                exit_code = _run_upload_on_page(page, banner, args, output_dir, allow_interactive)
            except (PlaywrightTimeoutError, PlaywrightError, RuntimeError) as error:
                screenshot = output_dir / "falha-upload.png"
                with contextlib.suppress(PlaywrightError):
                    page.screenshot(path=str(screenshot), full_page=True)
                print(f"Falha no upload: {error}", flush=True)
            _save_updated_state(context, args)
            return exit_code
        finally:
            with contextlib.suppress(PlaywrightError):
                context.close()
            if browser is not None:
                with contextlib.suppress(PlaywrightError):
                    browser.close()


if __name__ == "__main__":
    sys.exit(main())
