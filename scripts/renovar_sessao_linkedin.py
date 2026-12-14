"""Abre o navegador para login manual no LinkedIn e salva a sessao filtrada."""

from __future__ import annotations

import argparse
import contextlib
import json
import sys
import time
from pathlib import Path
from typing import Any, cast

from playwright.sync_api import BrowserContext, Page, Playwright, sync_playwright
from playwright.sync_api import Error as PlaywrightError

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from capa_viva.linkedin import filter_linkedin_state, has_linkedin_session  # noqa: E402

DEFAULT_PROFILE_DIR = ROOT / ".perfil-navegador"
DEFAULT_OUTPUT = ROOT / "storage_state.json"
LOGIN_URL = "https://www.linkedin.com/login/"
LOGIN_MARKERS = ("login", "authwall", "checkpoint", "signin", "uas/login")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Renova a sessao do LinkedIn com login manual")
    parser.add_argument("--browser-dir", type=Path, default=DEFAULT_PROFILE_DIR)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--channel", default="chrome")
    parser.add_argument("--timeout", type=int, default=600, help="Tempo maximo aguardando login (segundos)")
    return parser


def _has_li_at(context: BrowserContext) -> bool:
    cookies = context.cookies("https://www.linkedin.com")
    return any(cookie.get("name") == "li_at" and cookie.get("value") for cookie in cookies)


def _is_authenticated(context: BrowserContext, page: Page) -> bool:
    url = page.url.lower()
    if "linkedin.com" not in url or any(marker in url for marker in LOGIN_MARKERS):
        return False
    try:
        login_fields = page.locator(
            'input#username, input[name="session_key"], input#password, '
            'input[name="session_password"], input[type="password"]'
        )
        if login_fields.count() > 0:
            return False
        title = page.title().lower()
        if "entrar" in title or "sign in" in title or "login" in title:
            return False
    except PlaywrightError:
        return False
    return _has_li_at(context)


def _verify_state(
    playwright: Playwright,
    channel: str | None,
    state: dict[str, Any],
    context_meta: dict[str, str],
) -> dict[str, Any] | None:
    browser = playwright.chromium.launch(headless=True, channel=channel)
    try:
        storage = {"cookies": state["cookies"], "origins": state["origins"]}
        context_kwargs: dict[str, Any] = {
            "storage_state": cast(Any, storage),
            "viewport": {"width": 1440, "height": 900},
        }
        if context_meta.get("user_agent"):
            context_kwargs["user_agent"] = context_meta["user_agent"]
        if context_meta.get("locale"):
            context_kwargs["locale"] = context_meta["locale"]
        if context_meta.get("timezone_id"):
            context_kwargs["timezone_id"] = context_meta["timezone_id"]
        context = browser.new_context(**context_kwargs)
        page = context.new_page()
        page.goto("https://www.linkedin.com/feed/", wait_until="domcontentloaded", timeout=45000)
        page.wait_for_timeout(4000)
        if not _is_authenticated(context, page):
            return None
        updated = filter_linkedin_state(context.storage_state())
        if not has_linkedin_session(updated):
            return None
        updated["context"] = context_meta
        return updated
    except PlaywrightError:
        return None
    finally:
        browser.close()


def _resolve_channel(channel: str) -> str | None:
    cleaned = channel.strip()
    if cleaned.lower() in ("", "bundled", "none"):
        return None
    return cleaned


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    args.browser_dir.mkdir(parents=True, exist_ok=True)

    channel = _resolve_channel(args.channel)
    with sync_playwright() as playwright:
        context = playwright.chromium.launch_persistent_context(
            user_data_dir=str(args.browser_dir),
            headless=False,
            channel=channel,
            args=["--disable-blink-features=AutomationControlled", "--start-maximized"],
            viewport={"width": 1440, "height": 900},
        )
        page = context.pages[0] if context.pages else context.new_page()
        page.set_default_timeout(30000)
        try:
            page.goto(LOGIN_URL, wait_until="domcontentloaded")
            print(
                "Faca login manualmente no LinkedIn na janela aberta (incluindo 2FA, se solicitado). "
                "A sessao sera salva automaticamente ao detectar o login.",
                flush=True,
            )
            deadline = time.monotonic() + args.timeout
            while time.monotonic() < deadline:
                if _is_authenticated(context, page):
                    print("Login detectado; validando a sessao...", flush=True)
                    page.goto("https://www.linkedin.com/feed/", wait_until="domcontentloaded")
                    page.wait_for_timeout(4000)
                    if _is_authenticated(context, page):
                        page.wait_for_timeout(4000)
                        context_meta = {
                            "user_agent": str(page.evaluate("navigator.userAgent")),
                            "locale": str(page.evaluate("navigator.language") or "pt-BR"),
                            "timezone_id": str(
                                page.evaluate("Intl.DateTimeFormat().resolvedOptions().timeZone") or ""
                            ),
                        }
                        state = filter_linkedin_state(context.storage_state())
                        state["context"] = {key: value for key, value in context_meta.items() if value}
                        verified = (
                            _verify_state(playwright, channel, state, state["context"])
                            if has_linkedin_session(state)
                            else None
                        )
                        if verified is not None:
                            args.output.parent.mkdir(parents=True, exist_ok=True)
                            args.output.write_text(
                                json.dumps(verified, ensure_ascii=False, indent=2) + "\n",
                                encoding="utf-8",
                            )
                            print(
                                f"Sessao salva em {args.output} "
                                f"({len(verified['cookies'])} cookies do LinkedIn, li_at presente).",
                                flush=True,
                            )
                            return 0
                        print(
                            "A sessao ainda nao foi aceita pelo LinkedIn; conclua qualquer "
                            "verificacao pendente na janela e aguarde...",
                            flush=True,
                        )
                page.wait_for_timeout(2000)

            print("Tempo esgotado aguardando login manual.", flush=True)
            return 1
        finally:
            with contextlib.suppress(PlaywrightError):
                context.close()


if __name__ == "__main__":
    sys.exit(main())
