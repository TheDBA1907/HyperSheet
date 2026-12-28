"""Untangle Data, step 1: messy CSV -> clean table + report (docs/untangle.md).

  result = clean_csv(path)
  result.headers, result.rows     the clean table (text, Decimal or None)
  result.report                   rows and totals before/after, changes, questions

Only SAFE fixes are applied: extra spaces, blank rows, text that is clearly a number.
Anything unsure stays exactly as written and becomes a question; nothing is guessed or
dropped. The source file is only read. Numbers are Decimal, so no digit is rounded.

A number format is decided per column, from cells that can be read in only one way:
"1.234" is 1234 next to "1.234,56", but a question when nothing in the column tells.
"""

from __future__ import annotations

import csv
import io
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, localcontext
from pathlib import Path

from app.services.import_service import _sniff_delimiter, _unique_headers
from app.storage.hyperfile import HyperFileError


class UntangleError(HyperFileError):
    """The file cannot be read safely, or the result does not match the source."""


@dataclass
class CleanTable:
    headers: list[str]
    rows: list[list]
    report: dict


@dataclass
class _Row:
    line: int            # line in the file, as a text editor shows it
    raw: list[str]
    long: bool           # more cells than the header: may be shifted, never converted
    total: bool = False  # has a "Toplam" label


# ---------------------------------------------------------------- patterns

_INT = r"(?:0|[1-9][0-9]*)"
_STYLES = {
    "tr": re.compile(rf"[+-]?(?:{_INT}|[1-9][0-9]{{0,2}}(?:\.[0-9]{{3}})+)(?:,[0-9]+)?"),
    "en": re.compile(rf"[+-]?(?:{_INT}|[1-9][0-9]{{0,2}}(?:,[0-9]{{3}})+)(?:\.[0-9]+)?"),
}
_PLAIN = re.compile(rf"[+-]?{_INT}")
# 1.234 / 1.234.567 / 1,234: thousands, decimals or a code (120.001)
_GROUPED = re.compile(r"[+-]?[1-9][0-9]{0,2}(?:(?:\.[0-9]{3})+|(?:,[0-9]{3})+)")
_THREE_DECIMALS = re.compile(r"[+-]?(?:0|[1-9][0-9]{3,})[.,][0-9]{3}")
_LEADING_ZERO = re.compile(r"0[0-9]+")
_CURRENCIES = {"₺": "TL", "TL": "TL", "TRY": "TL", "$": "USD", "USD": "USD", "€": "EUR", "EUR": "EUR"}
_SYMBOL = "|".join(re.escape(s) for s in _CURRENCIES)
_MONEY = re.compile(rf"(?P<a>{_SYMBOL})?\s*(?P<n>[+-]?[0-9.,]+)\s*(?P<b>{_SYMBOL})?")
_DATE = re.compile(r"([0-9]{1,2})([./-])([0-9]{1,2})\2([0-9]{4}|[0-9]{2})(?:\s+[0-9]{1,2}:[0-9]{2}(?::[0-9]{2})?)?")

LONG_CODE = 16      # digits: longer than any amount, and Excel / float would lose the end
MAYBE_CODE = 10     # digits: phone, tax or account number? ask

# compared after _fold(), against the LAST word of the header ("Hesap No", not "Telefon Gideri")
_CODE_WORDS = {"no", "nr", "kod", "kodu", "code", "id", "numara", "numarasi", "number", "iban", "vkn", "tckn",
               "hesap", "hesabi", "account", "telefon", "tel", "gsm", "barkod", "sku"}
_TOTAL_WORDS = {"toplam", "toplami", "toplamlar", "total", "totals", "subtotal", "yekun"}


def _fold(text: str) -> str:
    """Loose key, only for noticing similar names (IŞIK, ışık, Işık); it never changes data."""
    text = text.replace("I", "ı").replace("İ", "i").lower().replace("ı", "i")
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def _words(text: str) -> list[str]:
    return re.findall(r"\w+", _fold(text))


def _is_total_label(text: str) -> bool:
    return bool(_TOTAL_WORDS & set(_words(text)))


def _money(text: str) -> tuple[str, str | None] | None:
    """'₺1.234,56' -> ('1.234,56', 'TL'); None if this is not written like a number."""
    m = _MONEY.fullmatch(text.replace("\u2212", "-"))
    if not m or (m["a"] and m["b"]):
        return None
    if not any(p.fullmatch(m["n"]) for p in _STYLES.values()):
        return None
    symbol = m["a"] or m["b"]
    return m["n"], _CURRENCIES[symbol] if symbol else None


def _parse(number: str, style: str) -> Decimal | None:
    if not _STYLES[style].fullmatch(number):
        return None
    if style == "tr":
        return Decimal(number.replace(".", "").replace(",", "."))
    return Decimal(number.replace(",", ""))


def _is_odd_negative(text: str) -> bool:
    """(50,00) or 50,00-"""
    inner = text[1:-1] if text.startswith("(") and text.endswith(")") else text[:-1] if text.endswith("-") else ""
    return bool(inner) and _money(inner.strip()) is not None


# ---------------------------------------------------------------- reading

def _decode(raw: bytes) -> tuple[str, str]:
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        encodings = ("utf-16",)
    else:
        encodings = ("utf-8-sig", "cp1254")
    for encoding in encodings:
        try:
            return raw.decode(encoding), encoding
        except UnicodeDecodeError:
            continue
    raise UntangleError("Dosyanın karakter kodlaması tanınmadı. UTF-8 olarak kaydedip yeniden deneyin.")


def _read(path: Path) -> tuple[list[tuple[int, list[str]]], str, str]:
    """All records as raw text: [(line, cells)], encoding, delimiter."""
    try:
        text, encoding = _decode(path.read_bytes())
    except OSError as error:
        raise UntangleError(f"CSV dosyası okunamadı: {error}")
    delimiter = _sniff_delimiter(text)
    # strict: an unclosed quote would otherwise swallow the rows after it without a word
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True)
    records, line = [], 1
    try:
        for cells in reader:
            records.append((line, cells))
            line = reader.line_num + 1
    except csv.Error as error:
        raise UntangleError(f"CSV {line}. satırdan sonra okunamadı (tırnak hatası olabilir): {error}")
    return records, encoding, delimiter


# ---------------------------------------------------------------- one column

class _Column:
    """Decides what a column is. Unsure -> a question, and its cells stay text."""

    def __init__(self, name: str, cells: list[tuple[_Row, str]], ask):
        self.name = name
        self.cells = cells      # (row, trimmed text), without empty cells, long rows and total labels
        self._ask = ask
        self.type = "text"
        self.reason = ""
        self.style: str | None = None
        self._decide()

    def ask(self, kind: str, text: str, cells) -> None:
        self._ask(kind, self.name, f"'{self.name}' sütunu: {text}", [r.line for r, _ in cells], [t for _, t in cells])

    def _decide(self) -> None:
        if not self.cells:
            self.type = "empty"
            return
        numbers = [(r, t, m) for r, t in self.cells if (m := _money(t))]
        words = _words(self.name)
        if words and (words[-1] in _CODE_WORDS or "iban" in words):
            self.type, self.reason = "code", "sütun adı kod / numara diyor"
            amounts = [(r, t) for r, t, (n, _) in numbers if "," in n]
            if amounts:
                self.ask("code_or_number", "adı kod gibi ama tutar gibi değerler var. Kod mu, sayı mı?", amounts)
            return
        if self._dates():
            return
        self._numbers(numbers)

    # --- dates: never converted here, only the order is asked

    def _dates(self) -> bool:
        dates = [(r, t, m) for r, t in self.cells if (m := _DATE.fullmatch(t))]
        if not dates:
            return False
        cells = [(r, t) for r, t, _ in dates]
        orders, invalid = set(), []
        for r, t, m in dates:
            a, b, year = int(m[1]), int(m[3]), int(m[4])
            year += 2000 if year < 100 else 0
            valid = {o for o, (d, mo) in {"dmy": (a, b), "mdy": (b, a)}.items() if _valid_date(year, mo, d)}
            if not valid:
                invalid.append((r, t))
            elif len(valid) == 1:
                orders |= valid
        if invalid:
            self.ask("invalid_date", "takvimde olmayan tarih var. Doğrusu ne?", invalid)
        if len(orders) == 2:
            self.ask("date_order", "hem gün/ay hem ay/gün sırası görünüyor. Hangisi doğru?", cells)
        elif not orders and len(invalid) < len(dates):
            self.ask("date_order", "gün mü önce, ay mı? Sütunda bunu belli eden bir tarih yok.", cells)
        self.type = "date"
        if len(orders) == 1:
            self.reason = "gün/ay/yıl" if orders == {"dmy"} else "ay/gün/yıl"
        others = [(r, t) for r, t in self.cells if not _DATE.fullmatch(t)]
        if others:
            self.ask("mixed_column", "tarihlerin arasında başka biçimde değerler var. Bunlar ne?", others)
        return True

    # --- numbers

    def _numbers(self, numbers) -> None:
        zeros = [(r, t) for r, t in self.cells if _LEADING_ZERO.fullmatch(t)]
        plain_long = [(r, t) for r, t, (n, _) in numbers if _PLAIN.fullmatch(n) and len(n.lstrip("+-")) >= MAYBE_CODE]
        sure = zeros + [(r, t) for r, t in plain_long if len(t) >= LONG_CODE]
        if sure:
            if len(sure) == len(self.cells):
                self.type, self.reason = "code", "baştaki sıfırlar ya da çok uzun numara"
            else:
                self.ask("code_or_number", "kod gibi görünen değerler var (baştaki sıfır ya da çok uzun numara). "
                                           "Kod mu, sayı mı?", sure)
            return
        if plain_long:
            self.ask("code_or_number", "uzun numaralar var. Kod mu, sayı mı?", plain_long)
            return

        negatives = [(r, t) for r, t in self.cells if _is_odd_negative(t)]
        others = [(r, t) for r, t in self.cells if not _money(t) and not _is_odd_negative(t)]
        looks_numeric = len(numbers) + len(negatives)
        if not looks_numeric:
            return
        if looks_numeric <= len(others):
            self.ask("mixed_column", "yazıların arasında sayılar var. Bu bir sayı sütunu mu?",
                     [(r, t) for r, t, _ in numbers] + negatives)
            return
        if others:
            self.ask("not_a_number", "sayıların arasında sayı olmayan değerler var. Bunlar ne olmalı?", others)
        if negatives:
            self.ask("negative", "bu yazım eksi sayı mı demek?", negatives)
        if not numbers:
            return
        if len({c for _, _, (_, c) in numbers}) > 1:
            self.ask("currency", "para birimleri aynı değil ya da bazılarında yazmıyor. Hepsi aynı birim mi?",
                     [(r, t) for r, t, _ in numbers])
            return
        self.style = self._number_style(numbers)
        if self.style:
            self.type = "number"
            currency = numbers[0][2][1]
            self.reason = f"para birimi {currency}" if currency else ""

    def _number_style(self, numbers) -> str | None:
        grouped = [(r, t, n) for r, t, (n, _) in numbers if _GROUPED.fullmatch(n)]
        clear = [(r, t, n) for r, t, (n, _) in numbers if not _GROUPED.fullmatch(n) and not _PLAIN.fullmatch(n)]
        styles = {s for _, _, n in clear for s in _STYLES if _STYLES[s].fullmatch(n)}
        if len(styles) == 2:
            self.ask("number_format", "hem 1.234,56 hem 1,234.56 biçimi var. Hangisi doğru?", [(r, t) for r, t, _ in clear])
            return None
        if not styles:
            if grouped:
                self.ask("number_format", "nokta / virgül binlik mi, ondalık mı, yoksa bu bir kod mu?",
                         [(r, t) for r, t, _ in grouped])
                return None
            return "tr"     # only whole numbers: both styles read them the same
        style = styles.pop()
        # "1.234" next to "12.50": 1.234 or 1234? Sure only if the column really has 3 decimals.
        decimal_mark = "," if style == "tr" else "."
        three = any(_THREE_DECIMALS.fullmatch(n) for _, _, n in clear)
        unsure = [(r, t) for r, t, n in grouped
                  if _parse(n, style) is None or (decimal_mark in n and not three)]
        if unsure:
            self.ask("number_format", "bu sayılar sütunun geri kalanına uymuyor. Binlik mi, ondalık mı?", unsure)
            return None
        return style

    def value(self, text: str):
        """Clean value of one trimmed cell."""
        if self.type == "number" and (money := _money(text)):
            return _parse(money[0], self.style)
        return text


def _valid_date(year: int, month: int, day: int) -> bool:
    try:
        date(year, month, day)
        return True
    except ValueError:
        return False


# ---------------------------------------------------------------- the whole file

def clean_csv(path: str | Path) -> CleanTable:
    path = Path(path)
    records, encoding, delimiter = _read(path)
    filled = [i for i, (_, cells) in enumerate(records) if any(c.strip() for c in cells)]
    if not filled:
        raise UntangleError("CSV dosyası boş")

    questions: list[dict] = []
    changes: list[dict] = []

    def ask(kind, column, text, lines, values):
        questions.append({"kind": kind, "column": column, "text": text, "lines": lines, "values": values})

    def changed(kind, line, column, before, after):
        changes.append({"kind": kind, "line": line, "column": column, "before": before, "after": after})

    # --- header
    header_line, header = records[filled[0]]
    header = list(header)
    while not header[-1].strip():
        header.pop()
    if any(_money(h.strip()) for h in header):
        ask("header", None, "İlk satır başlık mı, yoksa veri mi? İçinde sayı var.", [header_line], header)

    # --- rows: only blank ones go; cells beyond the header get a column of their own
    body = records[filled[0] + 1:]
    rows: list[_Row] = []
    for line, cells in body:
        if not any(c.strip() for c in cells):
            changed("blank_row", line, None, None, None)
            continue
        cells = list(cells)
        while len(cells) > len(header) and not cells[-1].strip():
            cells.pop()
        if len(cells) < len(header):
            changed("short_row", line, None, len(cells), len(header))
        rows.append(_Row(line, cells, long=len(cells) > len(header),
                         total=any(_is_total_label(c) for c in cells)))
    width = max([len(header)] + [len(r.raw) for r in rows])
    for r in rows:
        r.raw += [""] * (width - len(r.raw))
    raw_header = header + [""] * (width - len(header))
    headers = _unique_headers(raw_header)
    for before, after in zip(raw_header, headers):
        if before != after:
            changed("header", header_line, after, before, after)

    long_rows = [r for r in rows if r.long]
    if long_rows:
        ask("long_row", None, "Bu satırlarda başlıktan fazla hücre var; değerler kaymış olabilir. "
                              "Fazlalar ayrı sütuna kondu, satırdaki sayılar çevrilmedi. Doğrusu ne?",
            [r.line for r in long_rows], [delimiter.join(r.raw).rstrip(delimiter) for r in long_rows])
    for r in rows:
        if r.total:
            ask("total_row", None, "Bu bir ara toplam / toplam satırı mı? Öyleyse tutarlar iki kez sayılıyor.",
                [r.line], [delimiter.join(r.raw)])

    # --- columns
    columns = []
    for i, name in enumerate(headers):
        cells = [(r, t) for r in rows if not r.long and (t := r.raw[i].strip()) and not _is_total_label(t)]
        columns.append(_Column(name, cells, ask))

    # --- clean cells
    clean: list[list] = []
    for r in rows:
        out = []
        for raw, col in zip(r.raw, columns):
            text = raw.strip()
            if not text:
                out.append(None)            # empty is not zero
                continue
            if col.type != "code":
                text = re.sub(r"[ \t\u00a0]+", " ", text)
            if text != raw:
                changed("spaces", r.line, col.name, raw, text)
            value = text if r.long else col.value(text)
            if isinstance(value, Decimal):
                changed("number", r.line, col.name, text, value)
            out.append(value)
        clean.append(out)

    # --- similar names
    for i, col in enumerate(columns):
        if col.type != "text":
            continue
        groups: dict[str, dict[str, list[int]]] = defaultdict(lambda: defaultdict(list))
        for r, out in zip(rows, clean):
            if isinstance(out[i], str) and not _is_total_label(out[i]):
                groups[_fold(out[i])][out[i]].append(r.line)
        for spellings in groups.values():
            if len(spellings) > 1:
                ask("same_name", col.name, f"'{col.name}' sütunu: {' / '.join(spellings)} aynı ad mı?",
                    sorted(line for lines in spellings.values() for line in lines), list(spellings))

    totals = _check(rows, columns, clean, len(body), sum(c["kind"] == "blank_row" for c in changes))
    report = {
        "source": path.name, "encoding": encoding, "delimiter": delimiter,
        "rows": {"before": len(body), "after": len(clean), "blank_removed": len(body) - len(clean)},
        "columns": [{"name": c.name, "type": c.type, "reason": c.reason} for c in columns],
        "totals": totals,
        "changes": changes,
        "questions": questions,
        "ready": not questions,     # load only when nothing is left to ask
    }
    return CleanTable(headers, clean, report)


def _digits(value) -> str:
    return re.sub(r"[^0-9]", "", format(value, "f") if isinstance(value, Decimal) else value)


def _check(rows: list[_Row], columns: list[_Column], clean: list[list], body_count: int, blank: int) -> dict:
    """Compare the clean table with the raw text again; any unexplained difference -> UntangleError.
    Returns the totals of the number columns."""
    if body_count != len(clean) + blank:
        raise UntangleError(f"Satır sayısı tutmuyor: {body_count} satırdan {len(clean)} satır kaldı, {blank} boş satır")
    totals = {}
    with localcontext() as context:
        context.prec = 200
        for i, col in enumerate(columns):
            before = after = without = Decimal(0)
            left_out = []
            for r, out in zip(rows, clean):
                raw, value = r.raw[i].strip(), out[i]
                if (value is None) != (not raw) or (value is not None and _digits(value) != _digits(raw)):
                    raise UntangleError(f"{r.line}. satır, '{col.name}': '{raw}' değeri korunamadı. Tablo yüklenmedi.")
                if col.type != "number" or value is None:
                    continue
                if not r.long and (money := _money(raw)):
                    before += _parse(money[0], col.style)
                if isinstance(value, Decimal):
                    after += value
                    without += 0 if r.total else value
                else:
                    left_out.append({"line": r.line, "value": value})
            if before != after:
                raise UntangleError(f"'{col.name}' toplamı tutmuyor: önce {before}, sonra {after}. Tablo yüklenmedi.")
            if col.type == "number":
                totals[col.name] = {"before": before, "after": after, "without_total_rows": without,
                                    "not_counted": left_out}
    return totals
