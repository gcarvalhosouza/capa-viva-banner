from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

ROOT = Path(__file__).resolve().parent.parent


def _load_upload_module() -> Any:
    scripts_dir = str(ROOT / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    return importlib.import_module("upload_banner")


def test_resolve_target_url_defaults_to_logged_account() -> None:
    module = _load_upload_module()
    parser = module.build_parser()

    assert module._resolve_target_url(parser.parse_args([])) == "https://www.linkedin.com/in/me/"
    assert (
        module._resolve_target_url(parser.parse_args(["--slug", "meu-perfil/"]))
        == "https://www.linkedin.com/in/meu-perfil"
    )
    assert (
        module._resolve_target_url(parser.parse_args(["--profile-url", "https://www.linkedin.com/in/outro/"]))
        == "https://www.linkedin.com/in/outro"
    )


def test_resolve_channel_accepts_bundled() -> None:
    module = _load_upload_module()
    assert module._resolve_channel("bundled") is None
    assert module._resolve_channel("") is None
    assert module._resolve_channel("chrome") == "chrome"


def test_headless_and_ci_are_non_interactive(monkeypatch: Any) -> None:
    module = _load_upload_module()
    parser = module.build_parser()

    headless_args = parser.parse_args(["--headless"])
    assert not module._is_interactive_run(headless_args)

    monkeypatch.setenv("CI", "true")
    headed_args = parser.parse_args([])
    assert not module._is_interactive_run(headed_args)

    monkeypatch.delenv("CI", raising=False)
    assert module._is_interactive_run(headed_args)


def test_save_updated_state_keeps_context_and_new_cookie(tmp_path: Path) -> None:
    module = _load_upload_module()
    state_file = tmp_path / "state.json"
    state_file.write_text(
        json.dumps(
            {
                "cookies": [{"name": "li_at", "value": "antigo", "domain": ".linkedin.com"}],
                "origins": [],
                "context": {"user_agent": "UA original", "locale": "pt-BR"},
            }
        ),
        encoding="utf-8",
    )
    output_file = tmp_path / "state-atualizado.json"

    class FakeContext:
        def storage_state(self) -> dict[str, Any]:
            return {
                "cookies": [
                    {"name": "li_at", "value": "novo", "domain": ".linkedin.com"},
                    {"name": "SID", "value": "google", "domain": ".google.com"},
                ],
                "origins": [],
            }

    args = SimpleNamespace(storage_state=state_file, save_storage_state=output_file)
    module._save_updated_state(FakeContext(), args)

    saved = json.loads(output_file.read_text(encoding="utf-8"))
    assert saved["cookies"] == [{"name": "li_at", "value": "novo", "domain": ".linkedin.com"}]
    assert saved["context"] == {"user_agent": "UA original", "locale": "pt-BR"}
