from __future__ import annotations

from datetime import timedelta

from capa_viva.clock import now_in_timezone, resolve_timezone


def test_sao_paulo_resolves_to_utc_minus_3() -> None:
    assert resolve_timezone("America/Sao_Paulo").utcoffset(None) == timedelta(hours=-3)
    assert now_in_timezone("America/Sao_Paulo").utcoffset() == timedelta(hours=-3)


def test_numeric_offset_and_fallback() -> None:
    assert resolve_timezone("-03:00").utcoffset(None) == timedelta(hours=-3)
    assert resolve_timezone("UTC").utcoffset(None) == timedelta(0)
    assert resolve_timezone("fuso_invalido").utcoffset(None) == timedelta(hours=-3)
