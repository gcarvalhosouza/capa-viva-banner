from __future__ import annotations

import json
from pathlib import Path

from capa_viva.cli import main
from capa_viva.library import scan_library

ROOT = Path(__file__).resolve().parent.parent


def test_metrics_set_and_add(tmp_path: Path) -> None:
    metrics_file = tmp_path / "metricas.json"
    history_file = tmp_path / "historico.json"

    assert (
        main(["--metrics-file", str(metrics_file), "--history-file", str(history_file), "metrics", "init"])
        == 0
    )
    assert main(["--metrics-file", str(metrics_file), "metrics", "set", "datasets_tratados", "10"]) == 0
    assert main(["--metrics-file", str(metrics_file), "metrics", "add", "datasets_tratados", "5"]) == 0

    from capa_viva.metrics import load_metrics

    metrics = {metric.chave: metric.valor for metric in load_metrics(metrics_file)}
    assert metrics["datasets_tratados"] == 15


def test_generate_writes_banner_and_history(tmp_path: Path) -> None:
    metrics_file = tmp_path / "metricas.json"
    history_file = tmp_path / "historico.json"
    output = tmp_path / "banner.png"

    main(["--config", str(ROOT / "config.toml"), "--metrics-file", str(metrics_file), "metrics", "init"])
    exit_code = main(
        [
            "--config",
            str(ROOT / "config.toml"),
            "--metrics-file",
            str(metrics_file),
            "--history-file",
            str(history_file),
            "--banner-layout",
            str(tmp_path / "sem-layout.json"),
            "generate",
            "--output",
            str(output),
        ]
    )

    assert exit_code == 0
    assert output.exists()
    assert history_file.exists()


def test_generate_with_overlay_layout(tmp_path: Path) -> None:
    metrics_file = tmp_path / "metricas.json"
    history_file = tmp_path / "historico.json"
    state_file = tmp_path / "banner-state.json"
    output = tmp_path / "saida" / "banner.png"

    main(["--config", str(ROOT / "config.toml"), "--metrics-file", str(metrics_file), "metrics", "init"])
    exit_code = main(
        [
            "--config",
            str(ROOT / "config.toml"),
            "--metrics-file",
            str(metrics_file),
            "--history-file",
            str(history_file),
            "--banner-layout",
            str(ROOT / "data" / "banner.json"),
            "--banner-state",
            str(state_file),
            "--market-file",
            str(tmp_path / "mercado.json"),
            "generate",
            "--output",
            str(output),
            "--no-advance",
            "--no-refresh-market",
        ]
    )

    assert exit_code == 0
    assert output.exists()
    info_file = output.parent / "banner-info.json"
    assert info_file.exists()
    info = json.loads(info_file.read_text(encoding="utf-8"))
    layout = json.loads((ROOT / "data" / "banner.json").read_text(encoding="utf-8"))
    library = scan_library(ROOT, layout["fundo"]["pasta"], ROOT / "data" / "imagens.json")
    assert info["imagem"]["total"] == len(library)
    assert info["imagem"]["titulo"] == library[0].titulo
    assert len(info["camadas"]) == len(layout["camadas"])
    assert not state_file.exists()
