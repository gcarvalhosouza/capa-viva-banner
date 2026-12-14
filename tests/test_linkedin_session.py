from __future__ import annotations

import json
from pathlib import Path

import pytest

from capa_viva.linkedin import (
    decode_state_base64,
    encode_state_base64,
    filter_linkedin_state,
    has_linkedin_session,
    load_linkedin_state,
)

RAW_STATE = {
    "cookies": [
        {"name": "li_at", "value": "token-secreto", "domain": ".www.linkedin.com"},
        {"name": "JSESSIONID", "value": "ajax:123", "domain": ".linkedin.com"},
        {"name": "SID", "value": "google", "domain": ".google.com"},
    ],
    "origins": [
        {"origin": "https://www.linkedin.com", "localStorage": [{"name": "chave", "value": "valor"}]},
        {"origin": "https://accounts.google.com", "localStorage": []},
    ],
}


def test_filter_linkedin_state_keeps_only_linkedin() -> None:
    state = filter_linkedin_state(RAW_STATE)

    cookie_names = {cookie["name"] for cookie in state["cookies"]}
    assert cookie_names == {"li_at", "JSESSIONID"}
    assert [origin["origin"] for origin in state["origins"]] == ["https://www.linkedin.com"]
    assert has_linkedin_session(state)


def test_has_linkedin_session_requires_li_at() -> None:
    payload = {"cookies": [{"name": "JSESSIONID", "value": "x", "domain": ".linkedin.com"}]}
    assert not has_linkedin_session(payload)
    assert not has_linkedin_session("invalido")


def test_base64_roundtrip_preserves_linkedin_state() -> None:
    state = filter_linkedin_state(RAW_STATE)
    decoded = decode_state_base64(encode_state_base64(state))
    assert decoded == state


def test_load_linkedin_state_rejects_invalid_payload(tmp_path: Path) -> None:
    path = tmp_path / "state.json"
    path.write_text(json.dumps({"cookies": [{"name": "li_at", "value": "", "domain": ".linkedin.com"}]}))
    with pytest.raises(ValueError):
        load_linkedin_state(path)


def test_example_export_does_not_include_other_domains() -> None:
    state = filter_linkedin_state(RAW_STATE)
    serialized = json.dumps(state)
    assert "google" not in serialized


def test_context_metadata_survives_base64_roundtrip() -> None:
    payload = {
        **RAW_STATE,
        "context": {
            "user_agent": "Mozilla/5.0 Chrome/158",
            "locale": "pt-BR",
            "timezone_id": "America/Sao_Paulo",
            "ignored": "valor",
        },
    }
    state = filter_linkedin_state(payload)
    assert state["context"] == {
        "user_agent": "Mozilla/5.0 Chrome/158",
        "locale": "pt-BR",
        "timezone_id": "America/Sao_Paulo",
    }
    decoded = decode_state_base64(encode_state_base64(state))
    assert decoded == state
