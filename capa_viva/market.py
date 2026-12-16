from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .clock import resolve_timezone
from .storage import read_json, write_json

REQUEST_TIMEOUT = 12.0
USER_AGENT = "Mozilla/5.0 (compatible; CapaViva/1.0; +https://github.com/gcarvalhosouza/capa-viva-banner)"
MONTHS_ABBR = (
    "jan",
    "fev",
    "mar",
    "abr",
    "mai",
    "jun",
    "jul",
    "ago",
    "set",
    "out",
    "nov",
    "dez",
)
AWESOME_URL = "https://economia.awesomeapi.com.br/last/USD-BRL,EUR-BRL"
BCB_SERIES_URL = "https://api.bcb.gov.br/dados/serie/bcdata.sgs.{series}/dados/ultimos/{count}?formato=json"
YAHOO_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?interval=1d&range=1mo"
SINA_IRON_URL = "https://hq.sinajs.cn/list=nf_I0"


@dataclass(frozen=True)
class IndicatorDefinition:
    chave: str
    nome: str
    grupo: str
    prefixo: str
    sufixo: str
    casas: int
    fonte: str


DEFINITIONS: tuple[IndicatorDefinition, ...] = (
    IndicatorDefinition("dolar", "Dólar comercial", "Câmbio", "R$", "", 4, "AwesomeAPI / BCB"),
    IndicatorDefinition("euro", "Euro", "Câmbio", "R$", "", 4, "AwesomeAPI / BCB"),
    IndicatorDefinition(
        "minerio_ferro", "Minério de ferro (DCE)", "Mineração e metais", "US$", "/t", 2, "DCE via Sina"
    ),
    IndicatorDefinition("cobre", "Cobre (COMEX)", "Mineração e metais", "US$", "/lb", 4, "Yahoo Finance"),
    IndicatorDefinition("ouro", "Ouro (COMEX)", "Mineração e metais", "US$", "/oz", 2, "Yahoo Finance"),
    IndicatorDefinition("prata", "Prata (COMEX)", "Mineração e metais", "US$", "/oz", 2, "Yahoo Finance"),
    IndicatorDefinition(
        "aluminio", "Alumínio (COMEX)", "Mineração e metais", "US$", "/t", 2, "Yahoo Finance"
    ),
    IndicatorDefinition("vale3", "Vale ON (VALE3)", "Mineração e metais", "R$", "", 2, "Yahoo Finance"),
    IndicatorDefinition(
        "brent", "Petróleo Brent", "Energia e logística", "US$", "/barril", 2, "Yahoo Finance"
    ),
    IndicatorDefinition("wti", "Petróleo WTI", "Energia e logística", "US$", "/barril", 2, "Yahoo Finance"),
    IndicatorDefinition(
        "diesel", "Diesel (NY Harbor ULSD)", "Energia e logística", "US$", "/gal", 3, "Yahoo Finance"
    ),
    IndicatorDefinition(
        "frete_maritimo", "Frete marítimo (ETF BDRY)", "Energia e logística", "US$", "", 2, "Yahoo Finance"
    ),
    IndicatorDefinition("aco_hrc", "Aço HRC (EUA)", "Construção civil", "US$", "/t", 2, "Yahoo Finance"),
    IndicatorDefinition("incc", "INCC-M (mensal)", "Construção civil", "", "%", 2, "BCB SGS 192 (FGV)"),
    IndicatorDefinition("igpm", "IGP-M (mensal)", "Construção civil", "", "%", 2, "BCB SGS 189 (FGV)"),
    IndicatorDefinition("ipca", "IPCA (mensal)", "Macroeconomia", "", "%", 2, "BCB SGS 433 (IBGE)"),
    IndicatorDefinition("ipca_12m", "IPCA 12 meses", "Macroeconomia", "", "%", 2, "BCB SGS 13522 (IBGE)"),
)

DEFINITION_BY_KEY: dict[str, IndicatorDefinition] = {item.chave: item for item in DEFINITIONS}

YAHOO_SYMBOLS: tuple[tuple[str, str], ...] = (
    ("brent", "BZ=F"),
    ("wti", "CL=F"),
    ("cobre", "HG=F"),
    ("ouro", "GC=F"),
    ("prata", "SI=F"),
    ("aluminio", "ALI=F"),
    ("aco_hrc", "HRC=F"),
    ("diesel", "HO=F"),
    ("frete_maritimo", "BDRY"),
    ("vale3", "VALE3.SA"),
)
BCB_CURRENCIES: tuple[tuple[str, int], ...] = (("dolar", 1), ("euro", 21619))
BCB_MACRO: tuple[tuple[str, int], ...] = (("ipca", 433), ("ipca_12m", 13522), ("igpm", 189), ("incc", 192))


@dataclass(frozen=True)
class MarketIndicator:
    chave: str
    valor: float
    variacao_pct: float | None = None
    data: str = ""
    fonte: str = ""
    detalhe: str = ""
    stale: bool = False

    @property
    def definicao(self) -> IndicatorDefinition:
        return DEFINITION_BY_KEY[self.chave]

    def to_payload(self) -> dict[str, Any]:
        definition = self.definicao
        payload: dict[str, Any] = {
            "chave": self.chave,
            "nome": definition.nome,
            "grupo": definition.grupo,
            "valor": self.valor,
            "variacao_pct": self.variacao_pct,
            "data": self.data,
            "fonte": self.fonte or definition.fonte,
            "stale": self.stale,
        }
        if self.detalhe:
            payload["detalhe"] = self.detalhe
        return payload


@dataclass(frozen=True)
class MarketSnapshot:
    atualizado_em: str
    indicadores: dict[str, MarketIndicator]

    def to_payload(self) -> dict[str, Any]:
        return {
            "atualizado_em": self.atualizado_em,
            "indicadores": {chave: item.to_payload() for chave, item in self.indicadores.items()},
        }

    @classmethod
    def from_payload(cls, payload: Any) -> MarketSnapshot | None:
        if not isinstance(payload, dict):
            return None
        raw = payload.get("indicadores")
        if not isinstance(raw, dict):
            return None
        indicators: dict[str, MarketIndicator] = {}
        for chave, item in raw.items():
            if chave not in DEFINITION_BY_KEY or not isinstance(item, dict):
                continue
            raw_valor = item.get("valor")
            if raw_valor is None:
                continue
            try:
                valor = float(str(raw_valor))
            except (TypeError, ValueError):
                continue
            variacao_raw = item.get("variacao_pct")
            try:
                variacao = float(variacao_raw) if variacao_raw is not None else None
            except (TypeError, ValueError):
                variacao = None
            indicators[chave] = MarketIndicator(
                chave=chave,
                valor=valor,
                variacao_pct=variacao,
                data=str(item.get("data", "") or ""),
                fonte=str(item.get("fonte", "") or ""),
                detalhe=str(item.get("detalhe", "") or ""),
                stale=bool(item.get("stale", False)),
            )
        return cls(
            atualizado_em=str(payload.get("atualizado_em", "") or ""),
            indicadores=indicators,
        )


def load_snapshot(path: Path) -> MarketSnapshot | None:
    try:
        payload = read_json(path)
    except (OSError, ValueError):
        return None
    if payload is None:
        return None
    return MarketSnapshot.from_payload(payload)


def save_snapshot(path: Path, snapshot: MarketSnapshot) -> None:
    write_json(path, snapshot.to_payload())


def format_number(value: float, casas: int) -> str:
    text = f"{value:,.{casas}f}"
    return text.replace(",", "_").replace(".", ",").replace("_", ".")


def format_variation(value: float | None) -> str:
    if value is None:
        return ""
    sign = "+" if value > 0 else "-" if value < 0 else ""
    return f"{sign}{format_number(abs(value), 2)}%"


def unidade_label(definition: IndicatorDefinition) -> str:
    if definition.sufixo == "%":
        return "%"
    return f"{definition.prefixo}{definition.sufixo}".strip() or "unidade"


def format_indicator_value(indicator: MarketIndicator) -> str:
    definition = indicator.definicao
    number = format_number(indicator.valor, definition.casas)
    if definition.sufixo == "%":
        return f"{number}%"
    prefix = f"{definition.prefixo} " if definition.prefixo else ""
    return f"{prefix}{number}{definition.sufixo}"


def _format_atualizado(atualizado_em: str, fuso_horario: str) -> str:
    try:
        moment = datetime.fromisoformat(atualizado_em)
    except ValueError:
        return atualizado_em
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    local = moment.astimezone(resolve_timezone(fuso_horario))
    return f"{local.day:02d} {MONTHS_ABBR[local.month - 1]} {local.year}, {local:%H:%M}"


def build_market_context(snapshot: MarketSnapshot | None, fuso_horario: str) -> dict[str, str]:
    if snapshot is None or not snapshot.indicadores:
        return {}
    fields: dict[str, str] = {}
    for chave, indicator in snapshot.indicadores.items():
        definition = indicator.definicao
        prefix = f"mercado.{chave}"
        fields[prefix] = format_indicator_value(indicator)
        fields[f"{prefix}.valor"] = format_number(indicator.valor, definition.casas)
        fields[f"{prefix}.variacao"] = format_variation(indicator.variacao_pct)
        fields[f"{prefix}.unidade"] = unidade_label(definition)
        fields[f"{prefix}.nome"] = definition.nome
        fields[f"{prefix}.data"] = indicator.data
        fields[f"{prefix}.fonte"] = indicator.fonte or definition.fonte
        if indicator.detalhe:
            fields[f"{prefix}.detalhe"] = indicator.detalhe
    fields["mercado.atualizado"] = _format_atualizado(snapshot.atualizado_em, fuso_horario)
    fields["mercado.total"] = str(len(snapshot.indicadores))
    return fields


def market_field_entries(context: dict[str, str]) -> list[dict[str, str]]:
    entries: list[dict[str, str]] = []
    for definition in DEFINITIONS:
        main = f"mercado.{definition.chave}"
        if main not in context:
            continue
        group = f"Mercado — {definition.grupo}"
        entries.append({"chave": main, "exemplo": context[main], "grupo": group})
        variacao_key = f"{main}.variacao"
        variacao = context.get(variacao_key, "")
        if variacao:
            entries.append({"chave": variacao_key, "exemplo": variacao, "grupo": group})
        if definition.sufixo == "%":
            data_key = f"{main}.data"
            entries.append({"chave": data_key, "exemplo": context.get(data_key, ""), "grupo": group})
    atualizado = context.get("mercado.atualizado")
    if atualizado:
        entries.append(
            {"chave": "mercado.atualizado", "exemplo": atualizado, "grupo": "Mercado — Atualização"}
        )
    return entries


def _request(url: str, *, headers: dict[str, str] | None = None, timeout: float = REQUEST_TIMEOUT) -> bytes:
    request_headers = {"User-Agent": USER_AGENT, "Accept": "*/*"}
    if headers:
        request_headers.update(headers)
    request = urllib.request.Request(url, headers=request_headers)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return bytes(response.read())


def _request_json(
    url: str, *, headers: dict[str, str] | None = None, timeout: float = REQUEST_TIMEOUT
) -> Any:
    return json.loads(_request(url, headers=headers, timeout=timeout).decode("utf-8"))


def _br_datetime(value: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        return ""
    try:
        moment = datetime.fromisoformat(cleaned)
    except ValueError:
        return cleaned
    return f"{moment:%d/%m/%Y %H:%M}"


def _format_epoch(timestamp: Any) -> str:
    try:
        moment = datetime.fromtimestamp(float(timestamp), tz=UTC)
    except (TypeError, ValueError, OSError, OverflowError):
        return ""
    local = moment.astimezone(resolve_timezone("America/Sao_Paulo"))
    return f"{local:%d/%m/%Y %H:%M}"


def _fetch_awesome(timeout: float) -> dict[str, MarketIndicator]:
    payload = _request_json(AWESOME_URL, timeout=timeout)
    if not isinstance(payload, dict):
        raise ValueError("resposta invalida da AwesomeAPI")
    result: dict[str, MarketIndicator] = {}
    for code, chave in (("USDBRL", "dolar"), ("EURBRL", "euro")):
        item = payload.get(code)
        if not isinstance(item, dict):
            continue
        try:
            valor = float(item["bid"])
            variacao = float(item.get("pctChange", 0))
        except (KeyError, TypeError, ValueError):
            continue
        if valor <= 0:
            continue
        result[chave] = MarketIndicator(
            chave=chave,
            valor=valor,
            variacao_pct=variacao,
            data=_br_datetime(str(item.get("create_date", ""))),
            fonte="AwesomeAPI",
        )
    return result


def _fetch_bcb_currency(chave: str, series: int, timeout: float) -> MarketIndicator:
    payload = _request_json(BCB_SERIES_URL.format(series=series, count=2), timeout=timeout)
    if not isinstance(payload, list) or not payload:
        raise ValueError("serie vazia")
    last = payload[-1]
    valor = float(last["valor"])
    variacao: float | None = None
    if len(payload) >= 2:
        previous = float(payload[-2]["valor"])
        if previous > 0:
            variacao = (valor - previous) / previous * 100
    return MarketIndicator(
        chave=chave,
        valor=valor,
        variacao_pct=variacao,
        data=str(last.get("data", "")),
        fonte=f"Banco Central (SGS {series})",
    )


def _fetch_currencies(timeout: float) -> tuple[dict[str, MarketIndicator], list[str]]:
    results: dict[str, MarketIndicator] = {}
    errors: list[str] = []
    try:
        results.update(_fetch_awesome(timeout))
    except Exception as exc:  # noqa: BLE001
        errors.append(f"AwesomeAPI: {exc}")
    for chave, series in BCB_CURRENCIES:
        if chave in results:
            continue
        try:
            results[chave] = _fetch_bcb_currency(chave, series, timeout)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"BCB cambio {series}: {exc}")
    return results, errors


def _parse_yahoo_chart(payload: Any) -> tuple[float, float | None, str]:
    result = payload["chart"]["result"][0]
    meta = result["meta"]
    closes_raw = result.get("indicators", {}).get("quote", [{}])[0].get("close", [])
    closes = [float(value) for value in closes_raw if value is not None]
    price_raw = meta.get("regularMarketPrice")
    price = float(price_raw) if price_raw is not None else (closes[-1] if closes else None)
    if price is None or price <= 0:
        raise ValueError("sem preco")
    previous: float | None = None
    if closes:
        last_close = closes[-1]
        if abs(last_close - price) / price < 0.005 and len(closes) >= 2:
            previous = closes[-2]
        elif abs(last_close - price) / price >= 0.005:
            previous = last_close
    if previous is None:
        fallback = meta.get("previousClose") or meta.get("chartPreviousClose")
        if fallback is not None:
            previous = float(fallback)
    variacao = (price - previous) / previous * 100 if previous and previous > 0 else None
    timestamp = meta.get("regularMarketTime") or (result.get("timestamp") or [None])[-1]
    return price, variacao, _format_epoch(timestamp)


def _fetch_yahoo_symbol(chave: str, symbol: str, timeout: float) -> MarketIndicator:
    encoded = urllib.parse.quote(symbol, safe="")
    payload = _request_json(YAHOO_URL.format(symbol=encoded), timeout=timeout)
    price, variacao, data = _parse_yahoo_chart(payload)
    return MarketIndicator(
        chave=chave,
        valor=price,
        variacao_pct=variacao,
        data=data,
        fonte=f"Yahoo Finance ({symbol})",
    )


def _fetch_yahoo_indicators(timeout: float) -> tuple[dict[str, MarketIndicator], list[str]]:
    results: dict[str, MarketIndicator] = {}
    errors: list[str] = []

    def worker(item: tuple[str, str]) -> tuple[str, MarketIndicator | None, str]:
        chave, symbol = item
        try:
            return chave, _fetch_yahoo_symbol(chave, symbol, timeout), ""
        except Exception as exc:  # noqa: BLE001
            return chave, None, f"Yahoo {symbol}: {exc}"

    with ThreadPoolExecutor(max_workers=6) as executor:
        for chave, indicator, error in executor.map(worker, YAHOO_SYMBOLS):
            if indicator is not None:
                results[chave] = indicator
            elif error:
                errors.append(error)
    return results, errors


def _fetch_iron_ore(timeout: float) -> MarketIndicator:
    raw = _request(SINA_IRON_URL, headers={"Referer": "https://finance.sina.com.cn"}, timeout=timeout)
    match = re.search(r'="([^"]*)"', raw.decode("gbk", errors="replace"))
    if not match:
        raise ValueError("resposta inesperada do Sina")
    fields = match.group(1).split(",")
    if len(fields) < 18:
        raise ValueError("poucos campos na resposta do Sina")
    last = float(fields[8])
    previous_settlement = float(fields[10])
    if last <= 0:
        raise ValueError("preco invalido")
    variacao = (last - previous_settlement) / previous_settlement * 100 if previous_settlement > 0 else None
    yuan_payload = _request_json(
        YAHOO_URL.format(symbol=urllib.parse.quote("CNY=X", safe="")), timeout=timeout
    )
    usd_cny, _, _ = _parse_yahoo_chart(yuan_payload)
    date_text = fields[17]
    try:
        date_formatted = datetime.strptime(date_text, "%Y-%m-%d").strftime("%d/%m/%Y")
    except ValueError:
        date_formatted = date_text
    return MarketIndicator(
        chave="minerio_ferro",
        valor=last / usd_cny,
        variacao_pct=variacao,
        data=date_formatted,
        fonte="DCE via Sina (convertido por USD/CNY Yahoo)",
        detalhe=f"DCE {format_number(last, 2)} CNY/t",
    )


def _fetch_iron_ore_provider(timeout: float) -> tuple[dict[str, MarketIndicator], list[str]]:
    try:
        return {"minerio_ferro": _fetch_iron_ore(timeout)}, []
    except Exception as exc:  # noqa: BLE001
        return {}, [f"Minerio de ferro: {exc}"]


def _fetch_bcb_indicator(chave: str, series: int, timeout: float) -> MarketIndicator:
    payload = _request_json(BCB_SERIES_URL.format(series=series, count=1), timeout=timeout)
    if not isinstance(payload, list) or not payload:
        raise ValueError("serie vazia")
    item = payload[-1]
    valor = float(item["valor"])
    raw_date = str(item.get("data", ""))
    match = re.match(r"^\d{2}/(\d{2})/(\d{4})$", raw_date)
    data = f"{match.group(1)}/{match.group(2)}" if match else raw_date
    return MarketIndicator(
        chave=chave,
        valor=valor,
        variacao_pct=None,
        data=data,
        fonte=f"Banco Central (SGS {series})",
    )


def _fetch_macro_indicators(timeout: float) -> tuple[dict[str, MarketIndicator], list[str]]:
    results: dict[str, MarketIndicator] = {}
    errors: list[str] = []

    def worker(item: tuple[str, int]) -> tuple[str, MarketIndicator | None, str]:
        chave, series = item
        try:
            return chave, _fetch_bcb_indicator(chave, series, timeout), ""
        except Exception as exc:  # noqa: BLE001
            return chave, None, f"BCB serie {series}: {exc}"

    with ThreadPoolExecutor(max_workers=4) as executor:
        for chave, indicator, error in executor.map(worker, BCB_MACRO):
            if indicator is not None:
                results[chave] = indicator
            elif error:
                errors.append(error)
    return results, errors


Provider = Callable[[float], tuple[dict[str, MarketIndicator], list[str]]]
PROVIDERS: tuple[Provider, ...] = (
    _fetch_currencies,
    _fetch_yahoo_indicators,
    _fetch_iron_ore_provider,
    _fetch_macro_indicators,
)


def refresh_snapshot(
    previous: MarketSnapshot | None = None,
    *,
    timeout: float = REQUEST_TIMEOUT,
) -> tuple[MarketSnapshot, list[str]]:
    results: dict[str, MarketIndicator] = {}
    errors: list[str] = []
    for provider in PROVIDERS:
        try:
            items, provider_errors = provider(timeout)
        except Exception as exc:  # noqa: BLE001
            items, provider_errors = {}, [str(exc)]
        results.update(items)
        errors.extend(provider_errors)
    if previous is not None:
        for chave, indicator in previous.indicadores.items():
            if chave not in results:
                results[chave] = replace(indicator, stale=True)
    snapshot = MarketSnapshot(
        atualizado_em=datetime.now(UTC).isoformat(timespec="seconds"),
        indicadores=results,
    )
    return snapshot, errors


def refresh_market_file(
    path: Path,
    *,
    timeout: float = REQUEST_TIMEOUT,
) -> tuple[MarketSnapshot | None, list[str]]:
    previous = load_snapshot(path)
    snapshot, errors = refresh_snapshot(previous, timeout=timeout)
    if snapshot.indicadores:
        save_snapshot(path, snapshot)
        return snapshot, errors
    return previous, errors
