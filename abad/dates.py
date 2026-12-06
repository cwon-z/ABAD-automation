"""Service-date helpers (all in the church's time zone, Asia/Seoul by default)."""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo


def today(tz: str = "Asia/Seoul") -> date:
    return datetime.now(ZoneInfo(tz)).date()


def upcoming_sunday(tz: str = "Asia/Seoul", ref: date | None = None) -> date:
    """The Sunday this deck is for: today if it is Sunday, otherwise the next Sunday."""
    d = ref or today(tz)
    return d + timedelta(days=(6 - d.weekday()) % 7)


def parse_service_date(value: str | None, tz: str = "Asia/Seoul") -> date:
    """Accepts 2026-12-06, 2026.12.06, 20261206, 261206 or empty (= upcoming Sunday)."""
    if not value:
        return upcoming_sunday(tz)
    digits = re.sub(r"\D", "", value)
    if len(digits) == 8:
        return date(int(digits[:4]), int(digits[4:6]), int(digits[6:]))
    if len(digits) == 6:
        return date(2000 + int(digits[:2]), int(digits[2:4]), int(digits[4:]))
    raise ValueError(f"unrecognised date: {value!r} (use YYYY-MM-DD)")


def title_date_patterns(d: date) -> dict[str, str]:
    """Regex fragments for the dates written in card titles."""
    return {
        "yymmdd": d.strftime("%y%m%d"),
        "iso": rf"{d.year}\s*[-./]\s*{d.month:02d}\s*[-./]\s*{d.day:02d}",
    }
