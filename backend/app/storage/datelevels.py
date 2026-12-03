"""Date hierarchy: Year > Half > Quarter > Month > Week > Date.

A dimension whose members are all dates (YYYY-MM-DD) is a date dimension. Its levels are
not stored: they are worked out from the dates when the pivot asks for them, so every
workbook with a date column gets them, old ones too, and the file format does not change.

A level is used in the pivot by name: "<dimension> › Year" (Date itself is the dimension).
Week is the ISO week (Monday first); a week can cross two months, so under Month it can
appear twice.
"""

from __future__ import annotations

import datetime as dt
import re

SEP = " › "
LEVELS = ("Year", "Half", "Quarter", "Month", "Week")
ALL_LEVELS = LEVELS + ("Date",)
MONTHS_TR = ("Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran",
             "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık")
_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")
EMPTY = "(Boş)"          # import_service.EMPTY_MEMBER: a row with no date
_EMPTY_CODE = 9_999_999   # sorts after every real period


def parse(name: str) -> dt.date | None:
    if not isinstance(name, str) or not _ISO.match(name):
        return None
    try:
        return dt.date.fromisoformat(name)
    except ValueError:
        return None


def is_date_dimension(members: list[str]) -> bool:
    """All members are dates (an empty-date member "(Boş)" is allowed)."""
    dates = [m for m in members if m != EMPTY]
    return bool(dates) and all(parse(m) is not None for m in dates)


def level_name(dimension: str, level: str) -> str:
    return dimension if level == "Date" else f"{dimension}{SEP}{level}"


def split(name: str) -> tuple[str, str] | None:
    """'Tarih › Month' -> ('Tarih', 'Month'); anything else -> None."""
    if SEP not in name:
        return None
    dim, level = name.rsplit(SEP, 1)
    return (dim, level) if level in LEVELS else None


def key_label(day: dt.date, level: str) -> tuple[int, str]:
    """Sortable negative key (never clashes with member ids) and the label shown."""
    y, m = day.year, day.month
    if level == "Year":
        code, label = y, str(y)
    elif level == "Half":
        h = 1 if m <= 6 else 2
        code, label = y * 10 + h, f"{y} H{h}"
    elif level == "Quarter":
        q = (m - 1) // 3 + 1
        code, label = y * 10 + q, f"{y} Q{q}"
    elif level == "Month":
        code, label = y * 100 + m, f"{MONTHS_TR[m - 1]} {y}"
    elif level == "Week":
        iy, iw, _ = day.isocalendar()
        code, label = iy * 100 + iw, f"{iy} W{iw:02d}"
    else:
        raise ValueError(level)
    index = LEVELS.index(level) + 1
    return -(index * 10_000_000 + code), label


def level_members(dates: list[tuple[int, str]], level: str):
    """dates: [(member_id, 'YYYY-MM-DD')] -> (ordered [(key, label)], {member_id: key})."""
    mapping: dict[int, int] = {}
    labels: dict[int, str] = {}
    for mid, name in dates:
        day = parse(name)
        if day is None:
            key, label = -((LEVELS.index(level) + 1) * 10_000_000 + _EMPTY_CODE), EMPTY
        else:
            key, label = key_label(day, level)
        mapping[mid] = key
        labels[key] = label
    ordered = sorted(labels.items(), key=lambda kv: -kv[0])
    return ordered, mapping
