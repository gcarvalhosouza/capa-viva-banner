"""Exporta apenas os cookies do LinkedIn para uso no GitHub Actions."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from capa_viva.linkedin import encode_state_base64, load_linkedin_state  # noqa: E402

DEFAULT_INPUT = ROOT / "storage_state.json"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Filtra a sessao do LinkedIn salva pelo navegador")
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--base64", action="store_true", help="Imprime o estado filtrado em base64")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        state = load_linkedin_state(args.input)
    except (OSError, ValueError) as error:
        print(f"Erro ao ler sessao do LinkedIn: {error}", file=sys.stderr)
        return 1

    if args.base64:
        print(encode_state_base64(state))
        return 0

    if args.output is not None:
        args.output.write_text(
            json.dumps(state, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(
            f"Sessao filtrada salva em {args.output} "
            f"({len(state['cookies'])} cookies do LinkedIn, li_at presente)"
        )
        return 0

    print(
        f"Sessao valida: {len(state['cookies'])} cookies do LinkedIn (li_at presente). "
        "Use --output ARQUIVO ou --base64."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
