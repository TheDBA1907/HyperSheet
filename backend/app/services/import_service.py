"""Excel -> HyperSheet (.hyper) aktarimi.

Akis:
  1. preview(): Excel'i okur, her sutun icin rol tahmini yapar
     (dimension / measure / ignore) ve ornek degerler dondurur.
  2. Kullanici rolleri onaylar ya da duzeltir.
  3. import_to_hyper(): Veriyi .hyper dosyasina yazar.
     - Boyut sutunlari -> boyutlar (elemanlar = sutundaki farkli degerler)
     - Olcu sutunlari  -> "Olcu" boyutunun elemanlari
     - Ayni boyut kombinasyonu birden fazla satirda varsa degerler toplanir.
     - Bos olcu hucresi "veri yok" sayilir, 0 yazilmaz.
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import json
import re
from collections import Counter, OrderedDict
from pathlib import Path

from openpyxl import load_workbook

from app.services import numformats
from app.storage.hyperfile import TOTALS, HyperFile, HyperFileError

PREVIEW_ROWS = 200
SAMPLE_VALUES = 5
EMPTY_MEMBER = "(Boş)"
MEASURE_DIMENSION_NAMES = ("Ölçü", "Ölçüler", "HyperSheet Ölçü")

ROLE_DIMENSION = "dimension"
ROLE_MEASURE = "measure"
ROLE_IGNORE = "ignore"
ROLES = (ROLE_DIMENSION, ROLE_MEASURE, ROLE_IGNORE)

# Column types: guessed, the user changes a wrong guess
DIMENSION_TYPES = ("text", "number", "date")
MEASURE_TYPES = ("number", "currency", "percent")
TYPES = ("text", "number", "currency", "percent", "date")

# Sayisal olsa da genelde boyut olan sutun adlari
DIMENSION_NAME_HINTS = re.compile(
    r"(yıl|yil|year|ay\b|month|çeyrek|ceyrek|quarter|dönem|donem|period|"
    r"kod|code|\bid\b|no\b|numara|number|tarih|date|hafta|week|gün|gun|day)",
    re.IGNORECASE,
)


class ExcelImportError(HyperFileError):
    pass


# ----------------------------------------------------------------------
# Excel okuma
# ----------------------------------------------------------------------

def _open(path: str | Path, data_only: bool = True):
    try:
        return load_workbook(path, read_only=True, data_only=data_only)
    except Exception as error:  # openpyxl cok cesitli hatalar firlatir
        raise ExcelImportError(f"Excel dosyası okunamadı: {error}")


def _unique_headers(raw: list) -> list[str]:
    """Bos basliklara isim verir, tekrar edenleri 'Ad (2)' yapar."""
    headers, seen = [], {}
    for i, h in enumerate(raw, start=1):
        name = str(h).strip() if h is not None else ""
        if not name:
            name = f"Sütun {i}"
        base, n = name, 1
        while name.lower() in seen:
            n += 1
            name = f"{base} ({n})"
        seen[name.lower()] = True
        headers.append(name)
    return headers


TABLE_SUFFIXES = (".csv", ".txt", ".tsv")
SQL_SUFFIX = ".sqlrows"


def source_kind(path: str | Path) -> str:
    """excel / csv / sql (SQL sorgusunun kaydedilmis sonucu)."""
    suffix = Path(path).suffix.lower()
    if suffix in TABLE_SUFFIXES:
        return "csv"
    if suffix == SQL_SUFFIX:
        return "sql"
    return "excel"


# --- CSV ---------------------------------------------------------------

_CSV_ENCODINGS = ("utf-8-sig", "cp1254")
_CSV_DELIMITERS = ";,\t|"
_EN_NUMBER = re.compile(r"^-?\d{1,3}(,\d{3})+(\.\d+)?$|^-?\d+\.\d+$|^-?\d+$")
_TR_NUMBER_STRICT = re.compile(r"^-?\d{1,3}(\.\d{3})+(,\d+)?$|^-?\d+,\d+$|^-?\d+$")


def _decode(raw: bytes) -> str:
    for enc in _CSV_ENCODINGS:
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1")


def _sniff_delimiter(text: str) -> str:
    sample = [line for line in text.splitlines()[:50] if line.strip()]
    if not sample:
        return ","
    best, best_score = ",", -1
    for d in _CSV_DELIMITERS:
        counts = [line.count(d) for line in sample]
        if not counts[0]:
            continue
        # ayni sayida gecen (tutarli) ve en sik ayrac
        score = sum(1 for c in counts if c == counts[0]) * 100 + counts[0]
        if score > best_score:
            best, best_score = d, score
    return best


def _csv_value(raw: str, decimal_comma: bool):
    """CSV hucresini sayi ya da metin olarak dondurur. Bicim dosyaya gore secilir:
    ';' ayracli dosyalarda 1.234,56 (Turkce), digerlerinde 1,234.56 (Ingilizce)."""
    s = raw.strip()
    if not s:
        return None
    t = s.replace(" ", "").replace(" ", "")
    for sym in ("₺", "$", "€", "TL"):
        t = t.replace(sym, "")
    if re.match(r"^-?0\d", t):          # 0012 gibi kodlar metin kalir
        return s
    if decimal_comma and _TR_NUMBER_STRICT.match(t):
        return float(t.replace(".", "").replace(",", "."))
    if not decimal_comma and _EN_NUMBER.match(t):
        return float(t.replace(",", ""))
    return s


def read_csv(path: str | Path, max_rows: int | None = None, as_written=()):
    """(basliklar, satirlar). Kodlama (UTF-8 / Windows-1254) ve ayrac otomatik bulunur.
    as_written: sayiya cevrilmeyecek sutunlar (Text / Date): 1.10 ve 13.04 oldugu gibi kalir."""
    try:
        text = _decode(Path(path).read_bytes())
    except OSError as error:
        raise ExcelImportError(f"CSV dosyası okunamadı: {error}")
    delimiter = _sniff_delimiter(text)
    decimal_comma = delimiter == ";"
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    header_row = None
    for row in reader:
        if any(v.strip() for v in row):
            header_row = row
            break
    if header_row is None:
        return [], []
    while header_row and not header_row[-1].strip():
        header_row.pop()
    width = len(header_row)
    headers = _unique_headers(header_row)
    rows = []
    for row in reader:
        values = [(v.strip() or None) if h in as_written else _csv_value(v, decimal_comma)
                  for h, v in zip(headers, row)] + [None] * (width - len(row[:width]))
        if all(v is None for v in values):
            continue
        rows.append(values)
        if max_rows is not None and len(rows) >= max_rows:
            break
    return headers, rows


# --- SQL sonucu (JSON satirlari) ----------------------------------------

def read_sql_rows(path: str | Path, max_rows: int | None = None):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    rows = data["rows"] if max_rows is None else data["rows"][:max_rows]
    return _unique_headers(data["headers"]), rows


def read_table(path: str | Path, sheet: str | None = None, max_rows: int | None = None, as_written=()):
    """Kaynak turunden bagimsiz: (sayfa_adlari, secilen_sayfa, basliklar, satirlar)."""
    kind = source_kind(path)
    if kind == "excel":
        return read_sheet(path, sheet, max_rows)
    name = Path(path).stem.split("_", 1)[-1] if "_" in Path(path).stem else Path(path).stem
    headers, rows = read_csv(path, max_rows, as_written) if kind == "csv" else read_sql_rows(path, max_rows)
    return [name], name, headers, rows


def read_sheet(path: str | Path, sheet: str | None = None, max_rows: int | None = None):
    """(sayfa_adlari, secilen_sayfa, basliklar, satirlar) dondurur."""
    wb = _open(path)
    try:
        names = wb.sheetnames
        if not names:
            raise ExcelImportError("Excel dosyasında sayfa yok")
        if sheet is None:
            sheet = names[0]
        if sheet not in names:
            raise ExcelImportError(f"Sayfa bulunamadı: {sheet}")
        ws = wb[sheet]
        it = ws.iter_rows(values_only=True)
        header_row = None
        for row in it:
            if row and any(v is not None and str(v).strip() != "" for v in row):
                header_row = list(row)
                break
        if header_row is None:
            return names, sheet, [], []
        # Sondaki bos basliklari at
        while header_row and (header_row[-1] is None or str(header_row[-1]).strip() == ""):
            header_row.pop()
        width = len(header_row)
        headers = _unique_headers(header_row)
        rows = []
        for row in it:
            values = list(row[:width]) + [None] * (width - len(row[:width]))
            if all(v is None or (isinstance(v, str) and v.strip() == "") for v in values):
                continue
            rows.append(values)
            if max_rows is not None and len(rows) >= max_rows:
                break
        return names, sheet, headers, rows
    finally:
        wb.close()


def column_formats(path: str | Path, sheet: str, width: int, max_rows: int = PREVIEW_ROWS) -> list[str | None]:
    """The most used Excel number format of each column's numbers (first rows)."""
    counts = [Counter() for _ in range(width)]
    wb = _open(path)
    try:
        for row in wb[sheet].iter_rows(max_row=max_rows + 1):
            for i, cell in enumerate(row[:width]):
                if isinstance(cell.value, (int, float)) and not isinstance(cell.value, bool):
                    counts[i][cell.number_format] += 1
    finally:
        wb.close()
    return [c.most_common(1)[0][0] if c else None for c in counts]


def count_uncached_formulas(path: str | Path, sheet: str, max_rows: int = PREVIEW_ROWS) -> int:
    """Formulu olup hesaplanmis degeri dosyada olmayan hucre sayisi (ornek satirlarda).

    openpyxl formul hesaplamaz; Excel'in dosyaya kaydettigi son sonucu okur.
    Dosya Excel disinda uretildiyse bu sonuc olmayabilir.
    """
    formulas = _open(path, data_only=False)
    values = _open(path, data_only=True)
    try:
        count = 0
        f_rows = formulas[sheet].iter_rows(values_only=True, max_row=max_rows + 1)
        v_rows = values[sheet].iter_rows(values_only=True, max_row=max_rows + 1)
        for f_row, v_row in zip(f_rows, v_rows):
            for f, v in zip(f_row, v_row):
                if isinstance(f, str) and f.startswith("=") and v is None:
                    count += 1
        return count
    finally:
        formulas.close()
        values.close()


# ----------------------------------------------------------------------
# Deger cevirme
# ----------------------------------------------------------------------

_TR_NUMBER = re.compile(r"^-?\d{1,3}(\.\d{3})+(,\d+)?$|^-?\d+,\d+$")
# English grouping, as an English-language Excel copies it: 4,265.37 / 1,234,567.
# "1,234" alone stays Turkish (bir virgül iki yüz otuz dört): _TR_NUMBER is tried first.
_EN_GROUPED = re.compile(r"^-?\d{1,3}(,\d{3})+(\.\d+)?$")


def to_number(value) -> float | None:
    """Sayiya cevirir. Cevrilemezse None. Turkce bicim (1.234,56), Ingilizce Excel'in
    bicimi (1,234.56) ve muhasebe bicimindeki eksi (1.234,56) desteklenir."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        s = value.strip().replace(" ", "").replace(" ", "").replace(" ", "")
        for sym in ("₺", "$", "€", "TL", "%"):
            s = s.replace(sym, "")
        if len(s) > 2 and s.startswith("(") and s.endswith(")"):
            s = "-" + s[1:-1]
        if not s:
            return None
        if _TR_NUMBER.match(s):
            s = s.replace(".", "").replace(",", ".")
        elif _EN_GROUPED.match(s):
            s = s.replace(",", "")
        try:
            return float(s)
        except ValueError:
            return None
    return None


def to_member(value) -> str:
    """Hucre degerini boyut elemani adina cevirir."""
    if value is None or (isinstance(value, str) and value.strip() == ""):
        return EMPTY_MEMBER
    if isinstance(value, bool):
        return "Evet" if value else "Hayır"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, dt.datetime):
        if value.time() == dt.time(0, 0):
            return value.date().isoformat()
        return value.isoformat(sep=" ", timespec="minutes")
    if isinstance(value, (dt.date, dt.time)):
        return value.isoformat()
    text = str(value).strip()
    m = _TEXT_DATE.match(text)
    if m:   # 02.01.2026 / 2.1.2026 / 02/01/2026 (gün önce) -> 2026-01-02, tarih boyutu olabilsin
        try:
            return dt.date(int(m.group(3)), int(m.group(2)), int(m.group(1))).isoformat()
        except ValueError:
            pass
    return text


_TEXT_DATE = re.compile(r"^(\d{1,2})[./](\d{1,2})[./](\d{4})$")


# ----------------------------------------------------------------------
# Column types
# ----------------------------------------------------------------------

_DATE_TEXT = re.compile(r"^(\d{1,2})[./-](\d{1,2})[./-](\d{4}|\d{2})(?:\s+\d{1,2}:\d{2}(?::\d{2})?)?$")
_ISO_DATE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})(?:[T ]\d{2}:\d{2}.*)?$")
_PERCENT_NAME = re.compile(r"%|yüzde|percent|\bpct\b", re.IGNORECASE)
_CURRENCY = {"try": r"₺|TL|TRY", "usd": r"\$|USD", "eur": r"€|EUR"}


def _is_blank(value) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _is_plain_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def is_month_first(values) -> bool:
    """04/13/2026: only when the column itself proves it; otherwise the day comes first."""
    parts = [m for m in (_DATE_TEXT.match(v.strip()) for v in values if isinstance(v, str)) if m]
    return any(int(m.group(2)) > 12 for m in parts) and not any(int(m.group(1)) > 12 for m in parts)


def to_date(value, month_first: bool = False) -> str | None:
    """YYYY-MM-DD, or None when it is not a full date (03.04 has no year: nothing is made up)."""
    if isinstance(value, dt.datetime):
        return value.date().isoformat()
    if isinstance(value, dt.date):
        return value.isoformat()
    if not isinstance(value, str):
        return None
    text = value.strip()
    iso, m = _ISO_DATE.match(text), _DATE_TEXT.match(text)
    if iso:
        year, month, day = (int(g) for g in iso.groups())
    elif m:
        day, month, year = (int(g) for g in m.groups())
        if month_first:
            day, month = month, day
        if len(m.group(3)) == 2:                # as Excel: 00-29 -> 20xx, 30-99 -> 19xx
            year += 2000 if year < 30 else 1900
    else:
        return None
    try:
        return dt.date(year, month, day).isoformat()
    except ValueError:
        return None


def to_text(value, fmt: str | None = None) -> str:
    """As written in the file. 123 shown as 00123 by its Excel format stays 00123."""
    if isinstance(value, str) and value.strip():
        return value.strip()
    if fmt and re.fullmatch(r"0{2,}", fmt) and _is_plain_number(value) and float(value).is_integer():
        return f"{int(value):0{len(fmt)}d}"
    return to_member(value)


def _percent_is_fraction(values, fmt: str | None) -> bool:
    """True: 0.0792 means 7.92%. False: the file holds 7.92 for 7.92%."""
    if fmt and "%" in fmt:
        return True
    numbers = [abs(v) for v in values if _is_plain_number(v)]
    return bool(numbers) and max(numbers) <= 1


def _currency_sign(header: str, values, fmt: str | None) -> str | None:
    """try / usd / eur, or None: no sign in the file, or more than one."""
    fmt = re.sub(r"\[\$([^\]\-]*)(?:-[^\]]*)?\]", r"\1", fmt or "")      # [$€-2], [$-41F]
    in_name = " ".join(re.findall(r"\(([^)]*)\)", header))                # Tutar (TL)
    in_cells = " ".join(v for v in values if isinstance(v, str) and to_number(v) is not None)
    for text in (fmt, in_cells, in_name):
        found = [code for code, sign in _CURRENCY.items() if re.search(sign, text)]
        if found:
            return found[0] if len(found) == 1 else None
    return None


def guess_types(header: str, values, written, fmt: str | None) -> dict[str, str]:
    """{"dimension": type, "measure": type}. written: the cells before a CSV number is read."""
    filled = [v for v in values if not _is_blank(v)]
    written = [v for v in written if not _is_blank(v)]
    month_first = is_month_first(written)

    def full_date(v):
        return to_date(v, month_first) and not (isinstance(v, str) and re.search(r"[./-]\d{2}$", v.strip())
                                                and not _ISO_DATE.match(v.strip())) and ":" not in to_member(v)

    if filled and all(full_date(v) for v in written):
        dimension = "date"
    elif filled and all(_is_plain_number(v) for v in filled) and not re.fullmatch(r"0{2,}", fmt or ""):
        dimension = "number"
    else:
        dimension = "text"
    percent_cells = sum(isinstance(v, str) and "%" in v for v in filled)
    if "%" in (fmt or "") or _PERCENT_NAME.search(header) or (filled and percent_cells * 2 > len(filled)):
        measure = "percent"
    else:
        measure = "currency" if _currency_sign(header, written, fmt) else "number"
    return {"dimension": dimension, "measure": measure}


def _samples_by_type(header: str, values, written, fmt: str | None) -> dict[str, list[str]]:
    """The first different values, as each type would bring them in."""
    month_first, fraction = is_month_first(written), _percent_is_fraction(values, fmt)
    sign = {"try": "₺", "usd": "$", "eur": "€"}.get(_currency_sign(header, written, fmt), "")

    def number(v):
        n = to_number(v)
        return to_member(v) if n is None else to_member(n)

    def percent(v):
        n = _measure_value(v, "percent", fraction)
        return to_member(v) if n is None else to_member(round(n * 100 if fraction else n, 4)) + "%"

    show = {
        "text": lambda v, w: to_text(w, fmt),
        "number": lambda v, w: number(v),
        "currency": lambda v, w: number(v) if to_number(v) is None else sign + number(v),
        "percent": lambda v, w: percent(v),
        "date": lambda v, w: to_date(w, month_first) or to_text(w, fmt),
    }
    out = {}
    for kind, text in show.items():
        samples = out[kind] = []
        for v, w in zip(values, written):
            if _is_blank(w):
                continue
            sample = text(v, w)
            if sample not in samples:
                samples.append(sample)
                if len(samples) >= SAMPLE_VALUES:
                    break
    return out


def _measure_value(value, kind: str | None, fraction: bool) -> float | None:
    n = to_number(value)
    if n is not None and kind == "percent" and fraction and isinstance(value, str) and "%" in value:
        return n / 100          # "5%" typed as text among 0.05 values
    return n


def _format_code(header: str, values, kind: str | None, fmt: str | None) -> str | None:
    """How a Currency / Percent measure is shown (app/services/numformats.py)."""
    if kind == "percent":
        if not _percent_is_fraction(values, fmt):
            return "pctv"
        return numformats.from_excel(fmt) if fmt and "%" in fmt else "pct2"
    if kind == "currency":
        sign = _currency_sign(header, values, fmt)
        if sign is None:
            return "dec2"       # no sign in the file: none is made up
        whole = fmt and fmt != "General" and "0.0" not in fmt
        return sign if whole else sign + "2"
    return None


# ----------------------------------------------------------------------
# Rol tahmini
# ----------------------------------------------------------------------

def suggest_role(header: str, values: list) -> str:
    filled = [v for v in values if v is not None and not (isinstance(v, str) and v.strip() == "")]
    if not filled:
        return ROLE_IGNORE
    numeric = [to_number(v) for v in filled if not isinstance(v, (dt.date, dt.datetime, dt.time))]
    numeric_ok = [n for n in numeric if n is not None]
    if len(numeric_ok) / len(filled) < 0.9:
        return ROLE_DIMENSION
    if DIMENSION_NAME_HINTS.search(header):
        return ROLE_DIMENSION
    # Written as text with leading zeros or 16+ digits: a code; adding it up would lose digits
    if any(isinstance(v, str) and re.fullmatch(r"0\d+|\d{16,}", v.strip()) for v in filled):
        return ROLE_DIMENSION
    # Yil gibi gorunen tam sayilar (1900-2100, az sayida farkli deger)
    if all(n.is_integer() and 1900 <= n <= 2100 for n in numeric_ok) and len(set(numeric_ok)) <= 50:
        return ROLE_DIMENSION
    return ROLE_MEASURE


def _preview_columns(headers, rows, written=None, formats=None) -> list[dict]:
    columns = []
    for i, h in enumerate(headers):
        values = [r[i] for r in rows]
        raw = [r[i] for r in written] if written else values
        fmt = formats[i] if formats else None
        role = suggest_role(h, values)
        if role == ROLE_MEASURE and re.fullmatch(r"0{2,}", fmt or ""):
            role = ROLE_DIMENSION       # shown as 00123: a code
        types = guess_types(h, values, raw, fmt)
        by_type = _samples_by_type(h, values, raw, fmt)
        kind = types["measure" if role == ROLE_MEASURE else "dimension"]
        columns.append({
            "name": h, "role": role, "samples": by_type[kind], "type": kind,
            "types": types, "samples_by_type": by_type,
            "total": "average" if kind == "percent" else "sum",
        })
    return columns


def preview(path: str | Path, sheet: str | None = None) -> dict:
    """Rol tahmini. Sayfa verilmezse ilk "veri sayfasi" secilir: sayisal (olcu) sutunu
    olan ilk sayfa (Aciklama / Not gibi yazi sayfalari atlanir); yoksa ilk sayfa."""
    kind = source_kind(path)
    names, chosen, headers, rows = read_table(path, sheet, max_rows=PREVIEW_ROWS)
    columns = _preview_columns(headers, rows)
    if kind == "excel" and sheet is None and not any(c["role"] == ROLE_MEASURE for c in columns):
        for other in names[1:]:
            _, _, h2, r2 = read_sheet(path, other, max_rows=PREVIEW_ROWS)
            c2 = _preview_columns(h2, r2)
            if any(c["role"] == ROLE_MEASURE for c in c2):
                chosen, headers, rows, columns = other, h2, r2, c2
                break
    sheet = chosen
    if headers and kind != "sql":
        written = read_csv(path, PREVIEW_ROWS, headers)[1] if kind == "csv" else None
        formats = column_formats(path, sheet, len(headers)) if kind == "excel" else None
        columns = _preview_columns(headers, rows, written, formats)

    warnings = []
    if not headers:
        warnings.append("Bu sayfa boş görünüyor.")
    elif not any(c["role"] == ROLE_MEASURE for c in columns):
        warnings.append("Sayısal (ölçü) sütun bulunamadı. En az bir sütunu 'Ölçü' olarak işaretleyin.")
    uncached = count_uncached_formulas(path, sheet) if headers and kind == "excel" else 0
    if uncached:
        warnings.append(
            f"İlk {PREVIEW_ROWS} satırda hesaplanmış değeri olmayan {uncached} formül hücresi var. "
            "Dosyayı Excel'de açıp kaydederseniz değerleri gelir; aksi halde boş kalırlar."
        )
    return {"sheets": names, "sheet": sheet, "source": kind, "columns": columns,
            "preview_row_count": len(rows), "warnings": warnings}


# ----------------------------------------------------------------------
# Aktarma
# ----------------------------------------------------------------------

def import_to_hyper(
    excel_path: str | Path,
    hyper_path: str | Path,
    roles: dict[str, str],
    sheet: str | None = None,
    types: dict[str, str] | None = None,
    totals: dict[str, str] | None = None,
) -> dict:
    """Excel sayfasini yeni bir .hyper dosyasina aktarir. Istatistik dondurur.

    types: {sutun: text / number / currency / percent / date}; totals: {olcu: sum / average / none}.
    Verilmeyen sutunlar eskisi gibi aktarilir."""
    types, how = types or {}, totals or {}
    for h, kind in types.items():
        allowed = {ROLE_DIMENSION: DIMENSION_TYPES, ROLE_MEASURE: MEASURE_TYPES}.get(roles.get(h), TYPES)
        if kind not in allowed:
            raise ExcelImportError(f"'{h}' sütunu için geçersiz tip: {kind}")
    if any(t not in TOTALS for t in how.values()):
        raise ExcelImportError("Toplama yalnızca sum, average ya da none olabilir")
    names, sheet, headers, rows = read_table(
        excel_path, sheet, as_written={h for h, kind in types.items() if kind in ("text", "date")})
    formats = [None] * len(headers)
    if types and headers and source_kind(excel_path) == "excel":
        formats = column_formats(excel_path, sheet, len(headers))
    unknown = set(roles) - set(headers)
    if unknown:
        raise ExcelImportError(f"Excel'de olmayan sütun: {', '.join(sorted(unknown))}")
    bad = {r for r in roles.values() if r not in ROLES}
    if bad:
        raise ExcelImportError(f"Geçersiz rol: {', '.join(sorted(bad))}")

    dim_cols = [(i, h) for i, h in enumerate(headers) if roles.get(h) == ROLE_DIMENSION]
    measure_cols = [(i, h) for i, h in enumerate(headers) if roles.get(h) == ROLE_MEASURE]
    if not measure_cols:
        raise ExcelImportError("En az bir sütun 'Ölçü' olarak işaretlenmeli")

    taken = {h.lower() for _, h in dim_cols}
    measure_dim = next((n for n in MEASURE_DIMENSION_NAMES if n.lower() not in taken), None)
    if measure_dim is None:
        raise ExcelImportError("Ölçü boyutu için uygun bir isim bulunamadı; bir boyut sütununu yeniden adlandırın")

    # Elemanlar (gorulme sirasiyla) ve toplanmis degerler
    members: list[OrderedDict] = [OrderedDict() for _ in dim_cols]
    totals: dict[tuple, float] = {}
    counts: Counter = Counter()             # source rows behind an Average cell
    conflicts: set[tuple] = set()           # No total: different values for the same cell
    skipped_text = 0
    unread_dates = 0
    month_first = {i: is_month_first(r[i] for r in rows) for i, h in dim_cols if types.get(h) == "date"}
    fraction = {h: _percent_is_fraction([r[i] for r in rows], formats[i])
                for i, h in measure_cols if types.get(h) == "percent"}

    def member(i: int, h: str, value) -> str:
        nonlocal unread_dates
        kind = types.get(h)
        if kind is None or _is_blank(value):
            return to_member(value)
        if kind == "date":
            day = to_date(value, month_first[i])
            if day is None:
                unread_dates += 1           # kept as written
            return day or to_text(value, formats[i])
        if kind == "number":
            n = to_number(value)
            return to_member(value if n is None else n)
        return to_text(value, formats[i])

    numbers_in = {h: 0 for _, h in measure_cols}
    first_text: dict[str, str] = {}
    for row in rows:
        key = []
        for k, (i, h) in enumerate(dim_cols):
            m = member(i, h, row[i])
            members[k].setdefault(m.lower(), m)
            key.append(members[k][m.lower()])
        key = tuple(key)
        for i, h in measure_cols:
            raw = row[i]
            if raw is None or (isinstance(raw, str) and raw.strip() == ""):
                continue  # veri yok
            n = _measure_value(raw, types.get(h), fraction.get(h, False))
            if n is None:
                skipped_text += 1
                first_text.setdefault(h, str(raw))
                continue
            numbers_in[h] += 1
            cell = key + (h,)
            if how.get(h) == "none":
                if totals.setdefault(cell, n) != n:
                    conflicts.add(cell)
                continue
            if how.get(h) == "average":
                counts[cell] += 1
            totals[cell] = totals.get(cell, 0.0) + n
    for cell, count in counts.items():
        if count > 1:
            totals[cell] /= count
    for cell in conflicts:
        del totals[cell]

    # A measure column with no number at all would give a model with no data (an empty pivot):
    # say so instead.
    for h, count in numbers_in.items():
        if count == 0 and h in first_text:
            raise ExcelImportError(
                f"'{h}' sütununda sayı bulunamadı (örnek değer: '{first_text[h]}'), "
                "bu yüzden ölçü olamaz. Sütunu Dimension olarak işaretleyin ya da sayıları düzeltin.")

    hyper_path = Path(hyper_path)
    f = HyperFile.create(hyper_path)
    try:
        for k, (_, h) in enumerate(dim_cols):
            f.add_dimension(h, list(members[k].values()))
        f.add_dimension(measure_dim, [h for _, h in measure_cols])
        f.set_meta("measure_dimension", measure_dim)
        f.set_meta("source_file", Path(excel_path).name)
        f.set_meta("source_sheet", sheet)
        dim_names = [h for _, h in dim_cols] + [measure_dim]
        f.set_cells((({n: v for n, v in zip(dim_names, cell)}, value) for cell, value in totals.items()),
                    row_counts=[counts.get(cell, 1) for cell in totals])
        f.set_totals(measure_dim, {h: how[h] for _, h in measure_cols if h in how})
        written = rows
        if "currency" in types.values() and source_kind(excel_path) == "csv":
            written = read_csv(excel_path, PREVIEW_ROWS, headers)[1]    # with their ₺ / $ / €
        codes = {h: _format_code(h, [r[i] for r in (written if types.get(h) == "currency" else rows)],
                                 types.get(h), formats[i]) for i, h in measure_cols}
        codes = {h: code for h, code in codes.items() if code}
        if codes:
            f.set_meta("formats", json.dumps({"members": {}, "dims": {}, "numbers": {measure_dim: codes}},
                                             ensure_ascii=False))
    except Exception:
        f.close()
        hyper_path.unlink(missing_ok=True)
        raise
    f.close()

    return {
        "sheet": sheet,
        "source_rows": len(rows),
        "cells": len(totals),
        "dimensions": [h for _, h in dim_cols],
        "measure_dimension": measure_dim,
        "measures": [h for _, h in measure_cols],
        "skipped_text_values": skipped_text,
        "unread_dates": unread_dates,
        "no_total_conflicts": len(conflicts),
    }
