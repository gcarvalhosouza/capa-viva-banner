from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

LINKEDIN_DOMAIN = "linkedin.com"


def _is_linkedin_domain(domain: object) -> bool:
    if not isinstance(domain, str):
        return False
    normalized = domain.strip().lower().lstrip(".")
    return normalized == LINKEDIN_DOMAIN or normalized.endswith(f".{LINKEDIN_DOMAIN}")


def _clean_context(payload: dict[str, Any]) -> dict[str, str]:
    raw = payload.get("context")
    if not isinstance(raw, dict):
        return {}
    context: dict[str, str] = {}
    for key in ("user_agent", "locale", "timezone_id"):
        value = raw.get(key)
        if isinstance(value, str) and value.strip():
            context[key] = value.strip()
    return context


def filter_linkedin_state(payload: Any) -> dict[str, Any]:
    """Mantem apenas cookies, origens e contexto do dominio linkedin.com."""
    if not isinstance(payload, dict):
        raise ValueError("storage_state invalido: esperado um objeto JSON")
    cookies_raw = payload.get("cookies", [])
    if not isinstance(cookies_raw, list):
        raise ValueError("storage_state invalido: 'cookies' deve ser uma lista")
    cookies = [
        dict(cookie)
        for cookie in cookies_raw
        if isinstance(cookie, dict) and _is_linkedin_domain(cookie.get("domain"))
    ]

    origins: list[dict[str, Any]] = []
    origins_raw = payload.get("origins", [])
    if isinstance(origins_raw, list):
        for origin in origins_raw:
            if not isinstance(origin, dict):
                continue
            url = origin.get("origin")
            if not isinstance(url, str):
                continue
            if not _is_linkedin_domain(urlparse(url).hostname or ""):
                continue
            storage = origin.get("localStorage", [])
            origins.append(
                {
                    "origin": url,
                    "localStorage": storage if isinstance(storage, list) else [],
                }
            )

    state: dict[str, Any] = {"cookies": cookies, "origins": origins}
    context = _clean_context(payload)
    if context:
        state["context"] = context
    return state


def has_linkedin_session(payload: Any) -> bool:
    try:
        state = filter_linkedin_state(payload)
    except ValueError:
        return False
    return any(
        cookie.get("name") == "li_at" and isinstance(cookie.get("value"), str) and cookie.get("value")
        for cookie in state["cookies"]
    )


def load_linkedin_state(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    state = filter_linkedin_state(payload)
    if not has_linkedin_session(state):
        raise ValueError("sessao do LinkedIn invalida: cookie li_at ausente ou vazio")
    return state


def encode_state_base64(state: dict[str, Any]) -> str:
    raw = json.dumps(state, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return base64.b64encode(raw).decode("ascii")


def decode_state_base64(value: str) -> dict[str, Any]:
    payload = json.loads(base64.b64decode(value.strip()).decode("utf-8"))
    state = filter_linkedin_state(payload)
    if not has_linkedin_session(state):
        raise ValueError("sessao do LinkedIn invalida: cookie li_at ausente ou vazio")
    return state
