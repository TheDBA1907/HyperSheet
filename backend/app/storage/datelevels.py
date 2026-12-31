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
from functools import lru_cache

SEP = " › "
LEVELS = ("Year", "Half", "Quarter", "Month", "Week")
ALL_LEVELS = LEVELS + ("Date",)
MONTHS_TR = ("Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran",
             "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık")
_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")
EMPTY = "(Boş)"          # import_service.EMPTY_MEMBER: a row with no date
_EMPTY_CODE = 9_999_999   # sorts after every real period


@lru_cache(maxsize=20_000)      # the same days are read for every table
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


# ----------------------------------------------------------------------
# Calendar (DimDate): every day 1990-01-01 … 2040-12-31, built in, not stored
# ----------------------------------------------------------------------

CAL_START = dt.date(1990, 1, 1)
CAL_END = dt.date(2040, 12, 31)


def calendar_counts() -> list[dict]:
    """How many members each level has in the built-in calendar."""
    days = (CAL_END - CAL_START).days + 1
    years = CAL_END.year - CAL_START.year + 1
    weeks = {(CAL_START + dt.timedelta(n)).isocalendar()[:2] for n in range(0, days, 1)}
    counts = {"Year": years, "Half": years * 2, "Quarter": years * 4, "Month": years * 12,
              "Week": len(weeks), "Date": days}
    return [{"level": lv, "count": counts[lv]} for lv in ALL_LEVELS]


def in_calendar(day: dt.date) -> bool:
    return CAL_START <= day <= CAL_END


# ----------------------------------------------------------------------
# Link to calendar: month names (Ocak … Aralık) + a year -> dates (day 1)
# ----------------------------------------------------------------------

_MONTH_WORDS = {}
for _i, _names in enumerate((
        ("ocak", "oca", "january", "jan", "januar", "enero"),
        ("şubat", "subat", "şub", "sub", "february", "feb", "februar", "febrero"),
        ("mart", "mar", "march", "märz", "marzo"),
        ("nisan", "nis", "april", "apr", "abril"),
        ("mayıs", "mayis", "may", "mai", "mayo"),
        ("haziran", "haz", "june", "jun", "juni", "junio"),
        ("temmuz", "tem", "july", "jul", "juli", "julio"),
        ("ağustos", "agustos", "ağu", "agu", "august", "aug", "agosto"),
        ("eylül", "eylul", "eyl", "september", "sep", "sept", "septiembre"),
        ("ekim", "eki", "october", "oct", "oktober", "okt", "octubre"),
        ("kasım", "kasim", "kas", "november", "nov", "noviembre"),
        ("aralık", "aralik", "ara", "december", "dec", "dezember", "dez", "diciembre")), start=1):
    for _n in _names:
        _MONTH_WORDS[_n] = _i

_YM = re.compile(r"^(\d{4})[-/.](\d{1,2})$")
_MY = re.compile(r"^(\d{1,2})[-/.](\d{4})$")


def _lower_tr(s: str) -> str:
    return s.replace("I", "ı").replace("İ", "i").lower()


def month_of(name: str) -> tuple[int | None, int] | None:
    """'Ocak' -> (None, 1); 'Ocak 2026' / '2026-01' / '01.2026' -> (2026, 1); else None."""
    if not isinstance(name, str):
        return None
    s = _lower_tr(name.strip())
    m = _YM.match(s)
    if m and 1 <= int(m.group(2)) <= 12:
        return int(m.group(1)), int(m.group(2))
    m = _MY.match(s)
    if m and 1 <= int(m.group(1)) <= 12:
        return int(m.group(2)), int(m.group(1))
    parts = s.replace(",", " ").split()
    if len(parts) == 1 and parts[0] in _MONTH_WORDS:
        return None, _MONTH_WORDS[parts[0]]
    if len(parts) == 2:
        a, b = parts
        if a in _MONTH_WORDS and b.isdigit() and len(b) == 4:
            return int(b), _MONTH_WORDS[a]
        if b in _MONTH_WORDS and a.isdigit() and len(a) == 4:
            return int(a), _MONTH_WORDS[b]
    return None


@lru_cache(maxsize=20_000)
def month_number(name: str) -> int | None:
    """'Ocak', 'OCAK', 'Oca', 'January', '1', '01' -> 1; a month with its year or anything else -> None."""
    s = name.strip()
    if s.isdecimal():
        return int(s) if len(s) <= 2 and 1 <= int(s) <= 12 else None
    found = month_of(s) or month_of(s.lower())
    return found[1] if found and found[0] is None else None


def is_month_dimension(members: list[str]) -> bool:
    names = [m for m in members if m != EMPTY]
    return bool(names) and all(month_of(m) is not None for m in names)


def month_links(members: list[str], year: int | None, day: int = 1) -> dict[str, str]:
    """{member: 'YYYY-MM-DD'}; members without a year take `year`. ValueError if not possible."""
    out, missing_year, unknown = {}, [], []
    for name in members:
        if name == EMPTY:
            continue
        ym = month_of(name)
        if ym is None:
            unknown.append(name)
            continue
        y, m = ym
        y = y or year
        if y is None:
            missing_year.append(name)
            continue
        day_ = dt.date(y, m, day)
        if not in_calendar(day_):
            raise ValueError(f"{name}: takvim {CAL_START.year}–{CAL_END.year} arasında")
        out[name] = day_.isoformat()
    if unknown:
        raise ValueError("Ay olarak okunamayan elemanlar: " + ", ".join(unknown[:8]))
    if missing_year:
        raise ValueError("Yıl seçin (örnek: 2026)")
    if len(set(out.values())) != len(out):
        raise ValueError("İki eleman aynı aya düşüyor; elemanları kontrol edin")
    return out


GRAINS = {"Half": LEVELS[:2], "Quarter": LEVELS[:3], "Month": LEVELS[:4],
          "Date": ALL_LEVELS}   # levels shown for a dimension of that grain

_YQ = re.compile(r"^(\d{4})\s*[-\s]?\s*([qh])\s*([1-4])$")
_QY = re.compile(r"^([qh])\s*([1-4])\s*[-\s]?\s*(\d{4})$")


def period_of(name: str) -> tuple[str, int | None, int] | None:
    """A period label -> (grain, year or None, number).

    'Ocak' -> ('Month', None, 1) · 'Ocak 2026' -> ('Month', 2026, 1)
    '2026 Q1' / 'Q1 2026' -> ('Quarter', 2026, 1) · '2026 H2' -> ('Half', 2026, 2)
    """
    ym = month_of(name)
    if ym is not None:
        return "Month", ym[0], ym[1]
    if not isinstance(name, str):
        return None
    s = name.strip().lower()
    m = _YQ.match(s)
    if m:
        y, kind, n = int(m.group(1)), m.group(2), int(m.group(3))
    else:
        m = _QY.match(s)
        if not m:
            return None
        kind, n, y = m.group(1), int(m.group(2)), int(m.group(3))
    if kind == "h" and n > 2:
        return None
    return ("Half" if kind == "h" else "Quarter"), y, n


def is_period_dimension(members: list[str]) -> bool:
    names = [m for m in members if m != EMPTY]
    periods = [period_of(m) for m in names]
    return bool(names) and all(periods) and len({p[0] for p in periods}) == 1


def has_years(members: list[str]) -> bool:
    """Every period carries its year (as the Workbench calendar writes them)."""
    names = [m for m in members if m != EMPTY]
    return all((period_of(m) or (None, None))[1] is not None for m in names)


def period_links(members: list[str], year: int | None) -> tuple[dict[str, str], str]:
    """({member: 'YYYY-MM-DD' (first day of the period)}, grain). ValueError if not possible."""
    names = [m for m in members if m != EMPTY]
    periods = {m: period_of(m) for m in names}
    unknown = [m for m, p in periods.items() if p is None]
    if unknown:
        raise ValueError("Dönem olarak okunamayan elemanlar: " + ", ".join(unknown[:8]))
    grains = {p[0] for p in periods.values()}
    if len(grains) > 1:
        raise ValueError("Elemanlar karışık: aylar, çeyrekler ve yarıyıllar ayrı boyutlarda olmalı")
    grain = grains.pop() if grains else "Month"
    if grain == "Month":
        return month_links(members, year), "Month"
    out = {}
    for name, (_, y, n) in periods.items():
        y = y or year
        if y is None:
            raise ValueError("Yıl seçin (örnek: 2026)")
        month = (n - 1) * (3 if grain == "Quarter" else 6) + 1
        day = dt.date(y, month, 1)
        if not in_calendar(day):
            raise ValueError(f"{name}: takvim {CAL_START.year}–{CAL_END.year} arasında")
        out[name] = day.isoformat()
    if len(set(out.values())) != len(out):
        raise ValueError("İki eleman aynı döneme düşüyor; elemanları kontrol edin")
    return out, grain
