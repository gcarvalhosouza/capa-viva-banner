from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta, timezone, tzinfo
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULT_TIMEZONE = "America/Sao_Paulo"

FIXED_OFFSETS: dict[str, int] = {
    "America/Sao_Paulo": -3,
    "America/Bahia": -3,
    "America/Fortaleza": -3,
    "America/Recife": -3,
    "America/Belem": -3,
    "America/Maceio": -3,
    "America/Manaus": -4,
    "America/Cuiaba": -4,
    "America/Campo_Grande": -4,
    "America/Porto_Velho": -4,
    "America/Boa_Vista": -4,
    "America/Rio_Branco": -5,
    "America/Eirunepe": -5,
    "America/Noronha": -2,
}

_OFFSET_PATTERN = re.compile(r"^(?:UTC|GMT)?\s*([+-])(\d{1,2})(?::?(\d{2}))?$", re.IGNORECASE)


def resolve_timezone(name: str | None) -> tzinfo:
    cleaned = (name or "").strip()
    if cleaned:
        if cleaned.upper() in ("UTC", "GMT", "Z"):
            return UTC
        try:
            return ZoneInfo(cleaned)
        except (ZoneInfoNotFoundError, ValueError):
            pass
        match = _OFFSET_PATTERN.match(cleaned)
        if match:
            sign = 1 if match.group(1) == "+" else -1
            hours = int(match.group(2))
            minutes = int(match.group(3) or 0)
            return timezone(sign * timedelta(hours=hours, minutes=minutes))
        fixed = FIXED_OFFSETS.get(cleaned)
        if fixed is not None:
            return timezone(timedelta(hours=fixed))
    return timezone(timedelta(hours=FIXED_OFFSETS.get(DEFAULT_TIMEZONE, -3)))


def now_in_timezone(name: str | None) -> datetime:
    return datetime.now(resolve_timezone(name))
