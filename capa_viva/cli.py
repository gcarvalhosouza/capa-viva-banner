from __future__ import annotations

import argparse
from pathlib import Path

from .clock import now_in_timezone
from .config import load_config
from .history import History
from .library import resolve_asset, scan_library, select_background
from .market import (
    MarketSnapshot,
    format_indicator_value,
    format_variation,
    load_snapshot,
    refresh_market_file,
)
from .metrics import Metric, find_metric, format_value, load_metrics, save_metrics
from .overlay import build_context, layout_info, load_layout, render_overlay_banner
from .projects import load_timeline
from .render import render_banner
from .storage import write_json

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = ROOT / "config.toml"
DEFAULT_METRICS = ROOT / "data" / "metricas.json"
DEFAULT_HISTORY = ROOT / "data" / "historico.json"
DEFAULT_PROJECTS = ROOT / "data" / "projetos.json"
DEFAULT_BANNER_LAYOUT = ROOT / "data" / "banner.json"
DEFAULT_BANNER_STATE = ROOT / "data" / "banner-state.json"
DEFAULT_MARKET = ROOT / "data" / "mercado.json"
DEFAULT_CATALOG = ROOT / "data" / "imagens.json"
DEFAULT_OUTPUT = ROOT / "public" / "banner.png"

SAMPLE_METRICS = [
    {
        "chave": "linhas_analisadas",
        "rotulo": "linhas de dados analisadas",
        "valor": 1285000,
        "formato": "compacto",
        "sparkline": True,
    },
    {
        "chave": "datasets_tratados",
        "rotulo": "datasets tratados",
        "valor": 86,
        "formato": "inteiro",
        "sparkline": True,
    },
    {
        "chave": "obras_acompanhadas",
        "rotulo": "obras acompanhadas",
        "valor": 34,
        "formato": "inteiro",
        "sparkline": True,
    },
    {
        "chave": "projetos_desenvolvidos",
        "rotulo": "projetos desenvolvidos",
        "valor": 21,
        "formato": "inteiro",
        "sparkline": True,
    },
]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="capa_viva", description="Gerador da capa viva do LinkedIn")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--metrics-file", type=Path, default=DEFAULT_METRICS)
    parser.add_argument("--history-file", type=Path, default=DEFAULT_HISTORY)
    parser.add_argument("--projects-file", type=Path, default=DEFAULT_PROJECTS)
    parser.add_argument("--banner-layout", type=Path, default=DEFAULT_BANNER_LAYOUT)
    parser.add_argument("--banner-state", type=Path, default=DEFAULT_BANNER_STATE)
    parser.add_argument("--market-file", type=Path, default=DEFAULT_MARKET)
    subparsers = parser.add_subparsers(dest="command", required=True)

    generate = subparsers.add_parser("generate", help="Gera o banner PNG e registra o historico")
    generate.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    generate.add_argument(
        "--no-advance",
        action="store_true",
        help="Nao avanca a rotacao de imagens da pasta",
    )
    generate.add_argument(
        "--no-refresh-market",
        action="store_true",
        help="Usa apenas o cache de mercado (data/mercado.json) sem buscar na internet",
    )

    market = subparsers.add_parser("market", help="Atualiza e lista indicadores de mercado")
    market_subparsers = market.add_subparsers(dest="market_command", required=True)
    market_subparsers.add_parser("refresh", help="Busca cotacoes reais e grava data/mercado.json")
    market_subparsers.add_parser("list", help="Lista os indicadores do cache")

    metrics = subparsers.add_parser("metrics", help="Gerencia as metricas exibidas")
    metrics_subparsers = metrics.add_subparsers(dest="metrics_command", required=True)
    metrics_subparsers.add_parser("list", help="Lista as metricas atuais")
    metrics_subparsers.add_parser("init", help="Cria o arquivo de metricas de exemplo")
    setter = metrics_subparsers.add_parser("set", help="Define o valor de uma metrica")
    setter.add_argument("key")
    setter.add_argument("value", type=float)
    adder = metrics_subparsers.add_parser("add", help="Soma um valor a uma metrica")
    adder.add_argument("key")
    adder.add_argument("value", type=float)

    subparsers.add_parser("history", help="Mostra o historico registrado")
    return parser


def _command_generate(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    metrics = load_metrics(args.metrics_file)
    if not metrics:
        raise SystemExit(
            f"Nenhuma metrica encontrada em {args.metrics_file}. Rode: python -m capa_viva metrics init"
        )
    history = History.load(args.history_file)
    timeline = load_timeline(args.projects_file)
    now = now_in_timezone(config.fuso_horario)
    if args.banner_layout.exists():
        root = args.config.parent
        layout = load_layout(args.banner_layout)
        library = scan_library(root, layout.fundo.pasta, root / "data" / "imagens.json")
        image, image_index, image_total = select_background(
            layout.fundo.modo,
            layout.fundo.imagem,
            library,
            args.banner_state,
            advance=not args.no_advance,
        )
        market_snapshot: MarketSnapshot | None
        if args.no_refresh_market:
            market_snapshot = load_snapshot(args.market_file)
        else:
            market_snapshot, market_errors = refresh_market_file(args.market_file)
            for error in market_errors:
                print(f"  aviso mercado: {error}")
        context = build_context(
            config,
            metrics,
            timeline,
            now,
            image,
            image_index,
            image_total,
            market=market_snapshot,
        )
        image_path = resolve_asset(root, image.arquivo) if image is not None else None
        output = render_overlay_banner(
            config,
            layout,
            image_path,
            context,
            args.output,
            root=root,
        )
        info_path = args.output.parent / "banner-info.json"
        write_json(
            info_path,
            layout_info(layout, context, image, image_index, image_total, now),
        )
        print(f"Banner gerado: {output}")
        if image is not None:
            print(f"Imagem de fundo: {image.arquivo} ({image_index + 1}/{max(1, image_total)})")
        if market_snapshot is not None:
            print(f"Mercado: {len(market_snapshot.indicadores)} indicadores em {args.market_file}")
        else:
            print("Mercado: sem dados disponiveis (banner gerado sem campos de mercado)")
        print(f"Informacoes do banner: {info_path}")
    else:
        output = render_banner(config, metrics, history, args.output, now, timeline=timeline)
        print(f"Banner gerado: {output}")
    history.append(now, {metric.chave: metric.valor for metric in metrics})
    history.save(args.history_file)
    for metric in metrics:
        print(f"  {metric.rotulo}: {format_value(metric)}")
    print(f"Historico atualizado: {args.history_file} ({len(history.snapshots)} registros)")
    return 0


def _command_metrics(args: argparse.Namespace) -> int:
    if args.metrics_command == "init":
        if args.metrics_file.exists():
            print(f"Arquivo ja existe: {args.metrics_file}")
            return 1
        save_metrics(args.metrics_file, [Metric.from_dict(item) for item in SAMPLE_METRICS])
        print(f"Metricas de exemplo criadas em {args.metrics_file}")
        return 0

    metrics = load_metrics(args.metrics_file)
    if args.metrics_command == "list":
        for item in metrics:
            print(f"{item.chave}: {format_value(item)}  ({item.rotulo})")
        if not metrics:
            print("Nenhuma metrica cadastrada")
        return 0

    target = find_metric(metrics, args.key)
    if target is None:
        raise SystemExit(f"Metrica nao encontrada: {args.key}")
    if args.metrics_command == "set":
        target.valor = args.value
    else:
        target.valor += args.value
    save_metrics(args.metrics_file, metrics)
    print(f"{target.chave} = {format_value(target)}")
    return 0


def _command_history(args: argparse.Namespace) -> int:
    history = History.load(args.history_file)
    print(f"Registros: {len(history.snapshots)}")
    for snapshot in history.snapshots[-5:]:
        values = ", ".join(f"{key}={value:g}" for key, value in snapshot.values.items())
        print(f"  {snapshot.timestamp.isoformat(timespec='minutes')}  {values}")
    return 0


def _print_market(snapshot: MarketSnapshot) -> None:
    for chave, indicator in snapshot.indicadores.items():
        valor = format_indicator_value(indicator)
        variacao = format_variation(indicator.variacao_pct)
        detail = f" ({variacao})" if variacao else ""
        suffix = " [cache]" if indicator.stale else ""
        print(
            f"  {chave}: {valor}{detail}  ref={indicator.data or '-'}  fonte={indicator.fonte or '-'}{suffix}"
        )


def _command_market(args: argparse.Namespace) -> int:
    if args.market_command == "refresh":
        snapshot, errors = refresh_market_file(args.market_file)
        for error in errors:
            print(f"  aviso mercado: {error}")
        if snapshot is None:
            print("Nenhum indicador de mercado disponivel.")
            return 1
        print(f"Mercado atualizado em {snapshot.atualizado_em} -> {args.market_file}")
        _print_market(snapshot)
        return 0
    snapshot = load_snapshot(args.market_file)
    if snapshot is None:
        print("Nenhum dado de mercado em cache. Rode: python -m capa_viva market refresh")
        return 1
    print(f"Mercado (cache) de {snapshot.atualizado_em}")
    _print_market(snapshot)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "generate":
        return _command_generate(args)
    if args.command == "metrics":
        return _command_metrics(args)
    if args.command == "market":
        return _command_market(args)
    return _command_history(args)
