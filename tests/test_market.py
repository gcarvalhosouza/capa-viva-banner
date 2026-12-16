from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from capa_viva import market
from capa_viva.config import Colors, Config, ImageSettings, Profile
from capa_viva.market import (
    DEFINITION_BY_KEY,
    MarketIndicator,
    MarketSnapshot,
    _parse_yahoo_chart,
    build_market_context,
    format_indicator_value,
    format_number,
    format_variation,
    load_snapshot,
    market_field_entries,
    refresh_market_file,
    refresh_snapshot,
    save_snapshot,
)
from capa_viva.overlay import available_fields, build_context


def _snapshot() -> MarketSnapshot:
    return MarketSnapshot(
        atualizado_em="2026-12-16T18:31:07+00:00",
        indicadores={
            "dolar": MarketIndicator(
                chave="dolar",
                valor=5.7753,
                variacao_pct=-0.1297,
                data="16/12/2026 15:11",
                fonte="AwesomeAPI",
            ),
            "minerio_ferro": MarketIndicator(
                chave="minerio_ferro",
                valor=92.61,
                variacao_pct=-1.12,
                data="16/12/2026",
                fonte="DCE via Sina",
                detalhe="DCE 620,50 CNY/t",
            ),
            "incc": MarketIndicator(
                chave="incc",
                valor=0.19,
                variacao_pct=None,
                data="11/2026",
                fonte="BCB SGS 192 (FGV)",
            ),
        },
    )


def test_market_formatting_and_context() -> None:
    assert format_number(3636.9, 2) == "3.636,90"
    assert format_number(5.7753, 4) == "5,7753"
    assert format_variation(1.784) == "+1,78%"
    assert format_variation(-0.1297) == "-0,13%"
    assert format_variation(None) == ""
    assert format_indicator_value(_snapshot().indicadores["dolar"]) == "R$ 5,7753"
    assert format_indicator_value(_snapshot().indicadores["minerio_ferro"]) == "US$ 92,61/t"
    assert format_indicator_value(_snapshot().indicadores["incc"]) == "0,19%"

    context = build_market_context(_snapshot(), "America/Sao_Paulo")
    assert context["mercado.dolar"] == "R$ 5,7753"
    assert context["mercado.dolar.variacao"] == "-0,13%"
    assert context["mercado.dolar.unidade"] == "R$"
    assert context["mercado.minerio_ferro"] == "US$ 92,61/t"
    assert context["mercado.minerio_ferro.detalhe"] == "DCE 620,50 CNY/t"
    assert context["mercado.incc"] == "0,19%"
    assert context.get("mercado.incc.variacao", "") == ""
    assert context["mercado.atualizado"] == "16 dez 2026, 15:31"
    assert context["mercado.total"] == "3"

    entries = market_field_entries(context)
    keys = {entry["chave"] for entry in entries}
    assert {"mercado.dolar", "mercado.dolar.variacao", "mercado.incc", "mercado.incc.data"} <= keys
    assert next(entry for entry in entries if entry["chave"] == "mercado.dolar")["grupo"] == (
        "Mercado — Câmbio"
    )


def test_snapshot_roundtrip(tmp_path: Path) -> None:
    target = tmp_path / "mercado.json"
    snapshot = _snapshot()
    save_snapshot(target, snapshot)
    loaded = load_snapshot(target)
    assert loaded is not None
    assert loaded.atualizado_em == snapshot.atualizado_em
    assert loaded.indicadores["dolar"].valor == pytest.approx(5.7753)
    assert loaded.indicadores["minerio_ferro"].detalhe == "DCE 620,50 CNY/t"
    payload = snapshot.to_payload()
    assert payload["indicadores"]["dolar"]["nome"] == "Dólar comercial"
    assert payload["indicadores"]["dolar"]["grupo"] == "Câmbio"


def test_refresh_snapshot_keeps_previous_as_stale_on_failures(monkeypatch: pytest.MonkeyPatch) -> None:
    def failing_provider(timeout: float) -> tuple[dict[str, MarketIndicator], list[str]]:
        return {}, ["fonte indisponivel"]

    def partial_provider(timeout: float) -> tuple[dict[str, MarketIndicator], list[str]]:
        return {
            "brent": MarketIndicator(
                chave="brent",
                valor=84.65,
                variacao_pct=1.78,
                data="16/12/2026 15:20",
                fonte="Yahoo Finance (BZ=F)",
            )
        }, []

    monkeypatch.setattr(market, "PROVIDERS", (failing_provider, partial_provider))
    snapshot, errors = refresh_snapshot(_snapshot())

    assert "fonte indisponivel" in errors
    assert snapshot.indicadores["brent"].valor == pytest.approx(84.65)
    assert snapshot.indicadores["brent"].stale is False
    assert snapshot.indicadores["dolar"].stale is True
    assert snapshot.indicadores["dolar"].valor == pytest.approx(5.7753)


def test_refresh_market_file_writes_when_any_indicator_arrives(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "mercado.json"

    def provider(timeout: float) -> tuple[dict[str, MarketIndicator], list[str]]:
        return {"dolar": MarketIndicator(chave="dolar", valor=5.8, variacao_pct=-0.1, data="16/12/2026")}, []

    monkeypatch.setattr(market, "PROVIDERS", (provider,))
    snapshot, errors = refresh_market_file(target)
    assert errors == []
    assert snapshot is not None
    assert target.exists()
    assert snapshot.indicadores["dolar"].valor == pytest.approx(5.8)


def test_parse_yahoo_chart_computes_daily_variation() -> None:
    payload: dict[str, Any] = {
        "chart": {
            "result": [
                {
                    "meta": {"regularMarketPrice": 84.70, "regularMarketTime": 1797444535},
                    "timestamp": [1796965200, 1797224400, 1797310800, 1797397200],
                    "indicators": {"quote": [{"close": [84.77, 84.78, 83.17, 84.70]}]},
                }
            ]
        }
    }
    price, variacao, data = _parse_yahoo_chart(payload)
    assert price == pytest.approx(84.70)
    assert variacao is not None
    assert variacao == pytest.approx((84.70 - 83.17) / 83.17 * 100)
    assert data == "16/12/2026 15:08"

    intraday: dict[str, Any] = {
        "chart": {
            "result": [
                {
                    "meta": {"regularMarketPrice": 105.0, "regularMarketTime": 1797444535},
                    "indicators": {"quote": [{"close": [100.0, 101.0]}]},
                }
            ]
        }
    }
    price, variacao, _ = _parse_yahoo_chart(intraday)
    assert price == pytest.approx(105.0)
    assert variacao == pytest.approx((105.0 - 101.0) / 101.0 * 100)


def test_overlay_context_includes_market_fields() -> None:
    config = Config(
        profile=Profile(nome="Guilherme", titulo="Consultor", localizacao="Brasil", linkedin_slug=""),
        colors=Colors(
            fundo_inicio="#FFFFFF",
            fundo_fim="#F4F6F8",
            acento="#111111",
            acento_secundario="#6B7280",
            texto="#0A0A0A",
            texto_suave="#525252",
            positivo="#0F9D58",
            negativo="#D93025",
        ),
        image=ImageSettings(largura=1584, altura=396, fonte=None, fonte_regular=None),
        rodape="Rodape",
        path=Path("config.toml"),
    )
    context = build_context(
        config,
        [],
        None,
        datetime(2026, 12, 16, 14, 30, tzinfo=UTC),
        market=_snapshot(),
    )
    assert context["mercado.dolar"] == "R$ 5,7753"
    keys = {item["chave"] for item in available_fields(context)}
    assert {"mercado.dolar", "mercado.dolar.variacao", "mercado.minerio_ferro"} <= keys
    assert DEFINITION_BY_KEY["aco_hrc"].grupo == "Construção civil"
