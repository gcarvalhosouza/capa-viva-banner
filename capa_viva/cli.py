from __future__ import annotations

import argparse
from pathlib import Path

from .clock import now_in_timezone
from .config import load_config
from .history import History
from .metrics import Metric, find_metric, format_value, load_metrics, save_metrics
from .projects import load_timeline
from .render import render_banner

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = ROOT / "config.toml"
DEFAULT_METRICS = ROOT / "data" / "metricas.json"
DEFAULT_HISTORY = ROOT / "data" / "historico.json"
DEFAULT_PROJECTS = ROOT / "data" / "projetos.json"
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
    subparsers = parser.add_subparsers(dest="command", required=True)

    generate = subparsers.add_parser("generate", help="Gera o banner PNG e registra o historico")
    generate.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)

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
    output = render_banner(config, metrics, history, args.output, now, timeline=timeline)
    history.append(now, {metric.chave: metric.valor for metric in metrics})
    history.save(args.history_file)
    print(f"Banner gerado: {output}")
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


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "generate":
        return _command_generate(args)
    if args.command == "metrics":
        return _command_metrics(args)
    return _command_history(args)
