"""Untangle Data: messy CSV -> clean table + report (docs/untangle.md).

  first = clean_csv(path)
  first.headers, first.rows       the clean table (text, Decimal, date or None)
  first.report                    rows and totals before/after, changes, questions
  answers = {question["id"]: answer, ...}         see question["options"]
  second = clean_csv(path, answers, first.report["sha256"])

Only SAFE fixes are applied: extra spaces, blank rows, text that is clearly a number
or a date. Anything unsure stays exactly as written and becomes a question; nothing is
guessed or dropped. Answers never patch an earlier result: the source file is read and
cleaned again from the start, with all answers given so far. The source is only read.
Numbers are Decimal, so no digit is rounded.

A number format is decided per column, from cells that can be read in only one way:
"1.234" is 1234 next to "1.234,56", but a question when nothing in the column tells.
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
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
    source: list[str]    # as in the file
    raw: list[str]       # the same, or as the user corrected a row with too many cells
    long: bool = False   # more cells than the header, not answered yet: never converted
    total: bool = False  # has a "Toplam" label (and the user did not say it is data)
    removed: str = ""    # "total" / "subtotal": confirmed by the user, not data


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
_DATE = re.compile(r"([0-9]{1,2})([./-])([0-9]{1,2})\2([0-9]{4}|[0-9]{2})(?:\s+([0-9]{1,2}):([0-9]{2})(?::([0-9]{2}))?)?")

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
    return bool(inner) and "-" not in inner and "+" not in inner and _money(inner.strip()) is not None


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


def _read(path: Path) -> tuple[list[tuple[int, list[str]]], str, str, str]:
    """All records as raw text: [(line, cells)], encoding, delimiter, sha256 of the file."""
    try:
        data = path.read_bytes()
    except OSError as error:
        raise UntangleError(f"CSV dosyası okunamadı: {error}")
    text, encoding = _decode(data)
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
    return records, encoding, delimiter, hashlib.sha256(data).hexdigest()


# ---------------------------------------------------------------- questions and answers

class _Questions:
    """Asks a question, or returns the answer the caller already gave to it."""

    def __init__(self, answers: dict | None):
        self.answers = dict(answers or {})
        self.open: list[dict] = []
        self.answered: list[dict] = []
        self._seen: set[str] = set()

    def ask(self, kind: str, key: tuple, text: str, lines: list[int], values: list[str],
            options: dict[str, str], column: str | None = None):
        """options: {answer: meaning}. An answer named "replace", "cells" or "names" carries
        a value: {"replace": "12,50"}. Returns None while the question is open."""
        qid = ":".join([kind, *map(str, key)])
        if qid in self._seen:
            raise UntangleError(f"Aynı soru iki kez oluştu: {qid}")
        self._seen.add(qid)
        if qid not in self.answers:
            self.open.append({"id": qid, "kind": kind, "column": column, "text": text, "lines": lines,
                              "values": values, "options": options})
            return None
        answer = self.answers[qid]
        if not _valid_answer(answer, options):
            raise UntangleError(f"'{qid}' sorusuna geçersiz cevap: {answer!r}. Seçenekler: {', '.join(options)}")
        self.answered.append({"id": qid, "text": text, "answer": answer})
        return answer

    def check_all_used(self) -> None:
        unused = [qid for qid in self.answers if qid not in self._seen]
        if unused:
            raise UntangleError(f"Bu cevapların sorusu yok ya da artık geçerli değil: {', '.join(unused)}")


_VALUE_ANSWERS = {
    "replace": lambda v: isinstance(v, str) and bool(v.strip()),
    "cells": lambda v: isinstance(v, list) and all(isinstance(c, str) for c in v) and any(c.strip() for c in v),
    "names": lambda v: isinstance(v, dict) and bool(v)
    and all(isinstance(x, str) and x.strip() for pair in v.items() for x in pair),
}


def _valid_answer(answer, options: dict[str, str]) -> bool:
    if isinstance(answer, str):
        return answer in options and answer not in _VALUE_ANSWERS
    if isinstance(answer, dict) and len(answer) == 1:
        (name, value), = answer.items()
        return name in options and name in _VALUE_ANSWERS and _VALUE_ANSWERS[name](value)
    return False


# ---------------------------------------------------------------- one column

class _Column:
    """Decides what a column is. Unsure and not answered -> a question, and its cells stay text."""

    def __init__(self, name: str, cells: list[tuple[_Row, str]], questions: _Questions):
        self.name = name
        self.cells = cells      # (row, trimmed text), without empty cells, long rows and total labels
        self.questions = questions
        self.type = "text"
        self.reason = ""
        self.style: str | None = None       # number format: tr / en
        self.order: str | None = None       # date order: dmy / mdy
        self.century: int | None = None     # for years written with two digits
        self.negatives = False              # (50,00) and 50,00- mean -50,00
        self.fix: dict[str, str] = {}       # answered values: text in the file -> text to read ("" = empty)
        self.rename: dict[str, str] = {}    # answered names
        self._asked: set[str] = set()       # values left as they are: open question, or "keep"
        self._decide()

    def ask(self, kind: str, text: str, cells, options: dict[str, str], *key: str):
        return self.questions.ask(kind, (self.name, *key), f"'{self.name}' sütunu: {text}",
                                  [r.line for r, _ in cells], [t for _, t in cells], options, self.name)

    def _ask_values(self, kind: str, text: str, cells, readable) -> None:
        """One question per different value; answers apply to that value in the whole column."""
        groups: dict[str, list] = {}
        for r, t in cells:
            if t not in self._asked:
                groups.setdefault(t, []).append((r, t))
        for value, same in groups.items():
            answer = self.ask(kind, f"'{value}' {text}", same, {
                "empty": "boş bırak", "keep": "olduğu gibi metin kalsın", "replace": "doğru değeri yaz"}, value)
            new = None
            if answer == "empty":
                new = ""
            elif isinstance(answer, dict):
                new = answer["replace"].strip()
                if not readable(new):
                    raise UntangleError(f"'{self.name}' sütununda '{value}' yerine yazılan '{new}' okunamadı")
            else:
                self._asked.add(value)
            if new is not None:     # also when the value itself came from an earlier answer
                self.fix.update({old: new for old, text in self.fix.items() if text == value})
                self.fix[value] = new
        self.cells = [(r, new) for r, t in self.cells if (new := self.fix.get(t, t))]

    def _decide(self) -> None:
        if not self.cells:
            self.type = "empty"
            return
        words = _words(self.name)
        if words and (words[-1] in _CODE_WORDS or "iban" in words):
            self.type, self.reason = "code", "sütun adı kod / numara diyor"
            amounts = [(r, t) for r, t, (n, _) in self._money_cells() if "," in n]
            if not amounts or self._code_or_number("adı kod gibi ama tutar gibi değerler var.", amounts) != "number":
                return
            self.type, self.reason = "text", ""
            self._numbers(sure_number=True)
        elif not self._dates():
            self._numbers()

    def _code_or_number(self, text: str, cells):
        return self.ask("code_or_number", f"{text} Kod mu, sayı mı?", cells,
                        {"code": "kod, metin kalsın", "number": "sayı"})

    # --- dates

    def _dates(self) -> bool:
        def matching():
            return [(r, t) for r, t in self.cells if _DATE.fullmatch(t)]

        if not matching():
            return False
        self.type = "date"
        self._ask_values("not_a_date", "tarihlerin arasında ama tarih gibi değil. Ne olmalı?",
                         [(r, t) for r, t in self.cells if not _DATE.fullmatch(t)], _DATE.fullmatch)
        short = [(r, t) for r, t in matching() if len(_DATE.fullmatch(t)[4]) == 2]
        if short:
            answer = self.ask("century", "yıllar iki haneli. Hangi yüzyıl?", short, {"2000": "20..", "1900": "19.."})
            self.century = int(answer) if answer else None

        def orders(text):
            return {o for o in ("dmy", "mdy") if _read_date(text, o, self.century or 2000)}

        def ask_invalid(cells):
            self._ask_values("invalid_date", "takvimde böyle bir tarih yok. Doğrusu ne?", cells, _DATE.fullmatch)

        ask_invalid([(r, t) for r, t in matching() if not orders(t)])
        cells = [(r, t) for r, t in matching() if orders(t)]
        if not cells:
            return True
        known = {o for _, t in cells if len(found := orders(t)) == 1 for o in found}
        if len(known) == 1:
            self.order = known.pop()
        else:
            self.order = self.ask(
                "date_order",
                "hem gün/ay hem ay/gün sırası görünüyor. Hangisi doğru?" if known
                else "gün mü önce, ay mı? Sütunda bunu belli eden bir tarih yok.",
                cells, {"dmy": "gün/ay/yıl", "mdy": "ay/gün/yıl"})
        if self.order:
            self.reason = "gün/ay/yıl" if self.order == "dmy" else "ay/gün/yıl"
            ask_invalid([(r, t) for r, t in matching() if self.order not in orders(t)])
        return True

    # --- numbers

    def money(self, text: str) -> tuple[str, str | None] | None:
        if self.negatives and _is_odd_negative(text):
            number, currency = _money(text.strip("()-").strip())
            return "-" + number, currency
        return _money(text)

    def _money_cells(self):
        return [(r, t, m) for r, t in self.cells if (m := self.money(t))]

    def _numbers(self, sure_number: bool = False) -> None:
        numbers = self._money_cells()
        if not sure_number:
            zeros = [(r, t) for r, t in self.cells if _LEADING_ZERO.fullmatch(t)]
            long = [(r, t) for r, t, (n, _) in numbers if _PLAIN.fullmatch(n) and len(n.lstrip("+-")) >= MAYBE_CODE]
            sure = zeros + [(r, t) for r, t in long if len(t) >= LONG_CODE]
            if sure and len(sure) == len(self.cells):
                self.type, self.reason = "code", "baştaki sıfırlar ya da çok uzun numara"
                return
            if sure or long:
                answer = self._code_or_number("kod gibi görünen değerler var (baştaki sıfır ya da uzun numara).",
                                              sure or long)
                if answer == "code":
                    self.type, self.reason = "code", "cevabınız"
                if answer != "number":
                    return
                sure_number = True

        negatives = [(r, t) for r, t in self.cells if _is_odd_negative(t)]
        others = [(r, t) for r, t in self.cells if not _money(t) and not _is_odd_negative(t)]
        if not sure_number:
            looks_numeric = len(numbers) + len(negatives)
            if not looks_numeric:
                return
            if looks_numeric <= len(others) and self.ask(
                    "mixed_column", "yazıların arasında sayılar var. Bu bir sayı sütunu mu?",
                    [(r, t) for r, t, _ in numbers] + negatives,
                    {"number": "evet, sayı sütunu", "text": "hayır, metin kalsın"}) != "number":
                return
        not_a_number = "sayıların arasında ama sayı değil. Ne olmalı?"
        self._ask_values("not_a_number", not_a_number, others, _money)
        if negatives:
            self.negatives = self.ask("negative", "bu yazım eksi sayı mı demek?", negatives,
                                      {"yes": "evet, eksi", "no": "hayır, metin kalsın"}) == "yes"
        numbers = self._money_cells()
        if not numbers:
            return
        if len({c for _, _, (_, c) in numbers}) > 1:
            answer = self.ask("currency", "para birimleri aynı değil ya da bazılarında yazmıyor. Hepsi aynı birim mi?",
                              [(r, t) for r, t, _ in numbers],
                              {"same": "evet, hepsi aynı", "text": "hayır, metin kalsın"})
            if answer == "text":
                self.type, self.reason = "code", "cevabınız"
            if answer != "same":
                return
        style = self._number_style(numbers)
        if style == "text":
            self.type, self.reason = "code", "cevabınız"
        elif style:
            self._ask_values("not_a_number", "seçilen sayı biçimine uymuyor. Ne olmalı?",
                             [(r, t) for r, t, (n, _) in numbers if _parse(n, style) is None],
                             lambda text: (m := _money(text)) and _parse(m[0], style) is not None)
            self.type, self.style = "number", style
            currencies = {c for _, _, (_, c) in numbers if c}
            self.reason = f"para birimi {', '.join(sorted(currencies))}" if currencies else ""

    def _number_style(self, numbers) -> str | None:
        """tr / en, "text" (answered: not a number), or None while it is not known."""
        def ask(text, cells):
            return self.ask("number_format", text, cells, {
                "tr": "1.234,56 (nokta binlik)", "en": "1,234.56 (nokta ondalık)", "text": "sayı değil, metin kalsın"})

        grouped = [(r, t, n) for r, t, (n, _) in numbers if _GROUPED.fullmatch(n)]
        clear = [(r, t, n) for r, t, (n, _) in numbers if not _GROUPED.fullmatch(n) and not _PLAIN.fullmatch(n)]
        styles = {s for _, _, n in clear for s in _STYLES if _STYLES[s].fullmatch(n)}
        if len(styles) == 2:
            return ask("hem 1.234,56 hem 1,234.56 biçimi var. Hangisi doğru?", [(r, t) for r, t, _ in clear])
        if not styles:
            if grouped:
                return ask("nokta / virgül binlik mi, ondalık mı, yoksa bu bir kod mu?", [(r, t) for r, t, _ in grouped])
            return "tr"     # only whole numbers: both styles read them the same
        style = styles.pop()
        # "1.234" next to "12.50": 1.234 or 1234? Sure only if the column really has 3 decimals.
        decimal_mark = "," if style == "tr" else "."
        three = any(_THREE_DECIMALS.fullmatch(n) for _, _, n in clear)
        unsure = [(r, t) for r, t, n in grouped
                  if _parse(n, style) is None or (decimal_mark in n and not three)]
        if unsure:
            return ask("bu sayılar sütunun geri kalanına uymuyor. Binlik mi, ondalık mı?", unsure)
        return style

    def value(self, text: str):
        """Clean value of one cell (trimmed text, answers already applied)."""
        value = None
        if self.type == "number" and (money := self.money(text)):
            value = _parse(money[0], self.style)
        elif self.type == "date" and self.order and (m := _DATE.fullmatch(text)):
            if len(m[4]) == 4 or self.century:
                value = _read_date(text, self.order, self.century)
        return text if value is None else value


def _read_date(text: str, order: str, century: int | None) -> date | None:
    """A real date (with a time: datetime), or None if the calendar has no such day."""
    m = _DATE.fullmatch(text)
    day, month = (int(m[1]), int(m[3])) if order == "dmy" else (int(m[3]), int(m[1]))
    year = int(m[4]) + (century if len(m[4]) == 2 else 0)
    try:
        if m[5]:
            return datetime(year, month, day, int(m[5]), int(m[6]), int(m[7] or 0))
        return date(year, month, day)
    except ValueError:
        return None


# ---------------------------------------------------------------- the whole file

def clean_csv(path: str | Path, answers: dict | None = None, sha256: str | None = None) -> CleanTable:
    """Clean the file from the start. answers: {question id: answer}, all answers given so far.
    sha256: report["sha256"] of the result that asked, so that answers never meet another file."""
    path = Path(path)
    records, encoding, delimiter, digest = _read(path)
    if answers and sha256 is None:
        raise UntangleError("Cevaplarla birlikte soruları üreten raporun sha256 değeri de verilmeli")
    if sha256 is not None and sha256 != digest:
        raise UntangleError("Dosya, sorular sorulduktan sonra değişmiş. Baştan başlayın.")
    filled = [i for i, (_, cells) in enumerate(records) if any(c.strip() for c in cells)]
    if not filled:
        raise UntangleError("CSV dosyası boş")

    questions = _Questions(answers)
    changes: list[dict] = []

    def changed(kind, line, column, before, after):
        changes.append({"kind": kind, "line": line, "column": column, "before": before, "after": after})

    # --- header
    first = filled[0]
    header_line, header = records[first]
    header = list(header)
    while not header[-1].strip():
        header.pop()
    body = records[first + 1:]
    if any(_money(h.strip()) for h in header) and questions.ask(
            "header", (), "İlk satır başlık mı, yoksa veri mi? İçinde sayı var.", [header_line], header,
            {"header": "başlık", "data": "veri"}) == "data":
        header = [""] * len(header)
        body = records[first:]

    rows = _rows(body, len(header), delimiter, questions, changed)
    width = max([len(header)] + [len(r.raw) for r in rows])
    for r in rows:
        r.raw += [""] * (width - len(r.raw))
    raw_header = header + [""] * (width - len(header))
    headers = _unique_headers(raw_header)
    for before, after in zip(raw_header, headers):
        if before != after:
            changed("header", header_line, after, before, after)

    # --- columns
    columns = []
    for i, name in enumerate(headers):
        cells = [(r, t) for r in rows if not r.long and (t := r.raw[i].strip())
                 and not (r.total and _is_total_label(t))]
        columns.append(_Column(name, cells, questions))

    # --- clean cells
    cleaned: list[list] = []        # every row, also the total rows that are taken out below
    for r in rows:
        out = []
        for raw, col in zip(r.raw, columns):
            text = raw.strip()
            fixed = text if r.long else col.fix.get(text, text)
            if col.type != "code":
                fixed = re.sub(r"[ \t\u00a0]+", " ", fixed)
            value = (fixed if r.long else col.value(fixed)) if fixed else None     # empty is not zero
            if text and not r.removed:
                if text in col.fix and not r.long:
                    changed("answer", r.line, col.name, text, value)
                else:
                    if fixed != raw:
                        changed("spaces", r.line, col.name, raw, fixed)
                    if not isinstance(value, str):
                        changed("date" if isinstance(value, date) else "number", r.line, col.name, fixed, value)
            out.append(value)
        cleaned.append(out)

    for i, col in enumerate(columns):
        if col.type == "text":
            _same_names(i, col, rows, cleaned, changed)

    with localcontext() as context:
        context.prec = 200
        total_rows = _compare_total_rows(rows, columns, cleaned, questions)
        totals = _check(rows, columns, cleaned)
    questions.check_all_used()

    clean = [out for r, out in zip(rows, cleaned) if not r.removed]
    for r in rows:
        if r.removed:
            changed("total_row", r.line, None, delimiter.join(r.source), None)
    blank = sum(c["kind"] == "blank_row" for c in changes)
    removed = sum(c["kind"] == "total_row" for c in changes)
    if len(body) != len(clean) + blank + removed:
        raise UntangleError(f"Satır sayısı tutmuyor: {len(body)} satırdan {len(clean)} satır kaldı, "
                            f"{blank} boş satır, {removed} toplam satırı")
    ready = not questions.open
    report = {
        "source": path.name, "sha256": digest, "encoding": encoding, "delimiter": delimiter,
        "rows": {"before": len(body), "after": len(clean), "blank_removed": blank, "total_rows_removed": removed},
        "columns": [{"name": c.name, "type": c.type, "reason": c.reason} for c in columns],
        "totals": totals,
        "total_rows": total_rows,
        "changes": changes,
        "answers": questions.answered,
        "questions": questions.open,
        "ready": ready,
        "message": "Yüklemeye hazır" if ready else f"Yüklemeye hazır değil: {len(questions.open)} soru var",
    }
    return CleanTable(headers, clean, report)


def _rows(body, width: int, delimiter: str, questions: _Questions, changed) -> list[_Row]:
    """Only blank rows go. Cells beyond the header are kept (in columns of their own) and asked."""
    rows = []
    for line, source in body:
        if not any(c.strip() for c in source):
            changed("blank_row", line, None, None, None)
            continue
        cells = list(source)
        while len(cells) > width and not cells[-1].strip():
            cells.pop()
        row = _Row(line, source, cells)
        if len(cells) < width:
            changed("short_row", line, None, len(cells), width)
        elif len(cells) > width:
            answer = questions.ask(
                "long_row", (line,), "Bu satırda başlıktan fazla hücre var; değerler kaymış olabilir. "
                                     "Fazlası ayrı sütuna kondu, satırdaki sayılar çevrilmedi. Doğrusu ne?",
                [line], [delimiter.join(cells)],
                {"drop_extra": "fazla hücreleri at, gerisi doğru", "keep": "hepsi doğru, ayrı sütunda kalsın",
                 "cells": "satırın doğru hücrelerini yaz"})
            if answer is None:
                row.long = True
            elif answer != "keep":
                row.raw = cells[:width] if answer == "drop_extra" else list(answer["cells"])
                changed("answer", line, None, delimiter.join(cells), delimiter.join(row.raw))
        if any(_is_total_label(c) for c in row.raw):
            answer = questions.ask(
                "total_row", (line,), "Bu bir ara toplam / toplam satırı mı? Öyleyse tutarlar iki kez sayılıyor.",
                [line], [delimiter.join(cells)],
                {"total": "toplam: üstündeki bütün satırların toplamı",
                 "subtotal": "ara toplam: önceki toplam satırından beri olan satırların toplamı",
                 "no": "hayır, veri satırı"})
            row.total = answer != "no"
            row.removed = answer if answer in ("total", "subtotal") else ""
        rows.append(row)
    return rows


def _same_names(i: int, col: _Column, rows, cleaned, changed) -> None:
    """IŞIK / ışık: asked once, the answer goes to the whole column."""
    groups: dict[str, dict[str, list[int]]] = defaultdict(lambda: defaultdict(list))
    for r, out in zip(rows, cleaned):
        if isinstance(out[i], str) and not r.removed and not (r.total and _is_total_label(out[i])):
            groups[_fold(out[i])][out[i]].append(r.line)
    for key, spellings in groups.items():
        if len(spellings) < 2:
            continue
        names = list(spellings)
        answer = col.questions.ask(
            "same_name", (col.name, key), f"'{col.name}' sütunu: {' / '.join(names)} aynı ad mı?",
            sorted(line for lines in spellings.values() for line in lines), names,
            {"same": f"evet, hepsi '{names[0]}' olsun (dosyadaki ilk yazım)", "different": "hayır, ayrı kalsın",
             "names": "hangi yazımın ne olacağını yaz: {yazım: doğru ad}"}, col.name)
        if answer == "same":
            col.rename.update({n: names[0] for n in names[1:]})
        elif isinstance(answer, dict):
            unknown = set(answer["names"]) - set(names)
            if unknown:
                raise UntangleError(f"'{col.name}' sütununda bu soruda olmayan ad: {', '.join(sorted(unknown))}")
            col.rename.update({n: new.strip() for n, new in answer["names"].items() if n != new.strip()})
    for r, out in zip(rows, cleaned):
        if not r.removed and isinstance(out[i], str) and out[i] in col.rename:
            before, out[i] = out[i], col.rename[out[i]]
            changed("answer", r.line, col.name, before, out[i])


def tr_number(value: Decimal) -> str:
    """1234.5 -> 1.234,5"""
    return format(value, ",f").translate(str.maketrans(",.", ".,"))


def _likely_cause(i: int, col: _Column, difference: Decimal, scope, subtotals) -> tuple[str, list[int]]:
    """Why a total row may differ from its rows: (text, lines). Only a hint; it changes nothing."""
    amounts = [(r.line, out[i]) for r, out in scope if isinstance(out[i], Decimal) and out[i]]
    missing = [line for line, v in amounts if v == -difference]
    twice = [line for line, v in amounts if v == difference]
    unread = [r.line for r, out in scope if not isinstance(out[i], Decimal) and i < len(r.source) and r.source[i].strip()]

    def lines(numbers, one, many):
        shown = ", ".join(f"{n}." for n in numbers[:5]) + (" …" if len(numbers) > 5 else "")
        return f"{shown} {one if len(numbers) == 1 else many}"

    amount = tr_number(abs(difference))
    if missing:
        return f"Fark, {lines(missing, 'satırdaki', 'satırlardan birindeki')} tutarla ({tr_number(-difference)}) aynı: dosyadaki toplam bu satırı içermiyor olabilir.", missing
    if subtotals and sum((v for _, v in subtotals), Decimal(0)) == difference:
        return "Fark, ara toplamların toplamıyla aynı: dosyadaki toplam ara toplamları da saymış olabilir.", [n for n, _ in subtotals]
    if twice:
        return f"Fark, {lines(twice, 'satırdaki', 'satırlardan birindeki')} tutarla ({tr_number(difference)}) aynı: dosyadaki toplam bu satırı iki kez saymış olabilir.", twice
    if unread:
        return f"{lines(unread, 'satırda', 'satırlarda')} sayı olarak okunmayan ya da boş bırakılan bir değer var; fark ({amount}) oradan gelebilir.", unread
    if abs(difference) <= Decimal("0.01") * max(len(amounts), 1):
        return "Fark çok küçük: yuvarlama farkı olabilir.", []
    return "Belli bir neden bulunamadı.", []


def _compare_total_rows(rows, columns, cleaned, questions: _Questions) -> list[dict]:
    """Confirmed total rows against the sum of their rows. A difference must be accepted by the
    user, but it is asked last: other answers can still change the calculated total."""
    result, data, start, different = [], [], 0, []
    subtotals: list[tuple[_Row, list]] = []
    for r, out in zip(rows, cleaned):
        if not r.removed:
            data.append((r, out))
            continue
        scope = data if r.removed == "total" else data[start:]
        start = len(data)
        compared = []
        for i, col in enumerate(columns):
            if col.type != "number" or out[i] is None or r.long:
                continue
            calculated = sum((d[i] for _, d in scope if isinstance(d[i], Decimal)), Decimal(0))
            difference = out[i] - calculated if isinstance(out[i], Decimal) else None
            cause, lines = "", []
            if difference:
                before = [(s.line, o[i]) for s, o in subtotals if isinstance(o[i], Decimal)] if r.removed == "total" else []
                cause, lines = _likely_cause(i, col, difference, scope, before)
            if difference != 0:
                different.append((r, col, out[i], calculated, difference, cause, lines))
            compared.append({"column": col.name, "file_total": out[i], "calculated_total": calculated,
                             "difference": difference, "likely_cause": cause})
        subtotals.append((r, out))
        result.append({"line": r.line, "type": r.removed, "rows": len(scope), "columns": compared})
    others_open = bool(questions.open)
    for r, col, file_total, calculated, difference, cause, lines in different:
        # the amount is part of the id: accepting one difference never accepts another
        key = (r.line, col.name, difference)
        if others_open and ":".join(["total_difference", *map(str, key)]) not in questions.answers:
            continue
        questions.ask("total_difference", key,
                      f"'{col.name}' sütunu: {r.line}. satırdaki toplam, satırların toplamını tutmuyor. "
                      f"{cause} Fark kabul edilsin mi?", [*lines, r.line], [str(file_total), str(calculated), str(difference)],
                      {"accept": "evet, hesaplanan toplam doğru"}, col.name)
    return result


def source_rows(path: str | Path, lines: set[int]) -> list[tuple[int, list[str]]]:
    """Rows as written in the file, to show next to a question."""
    return [(line, cells) for line, cells in _read(Path(path))[0] if line in lines]


# ---------------------------------------------------------------- check against the source

def _digits(text: str) -> str:
    return re.sub(r"[^0-9]", "", text)


def _matches(value, text: str, col: _Column) -> bool:
    """Does the clean value still say what the text said?"""
    if value is None or not text:
        return value is None and not text
    if isinstance(value, Decimal):
        negative = any(c in text for c in "-\u2212(")
        return _digits(format(value, "f")) == _digits(text) and value.is_signed() == negative
    if isinstance(value, date):
        numbers = [int(n) for n in re.findall(r"[0-9]+", text)]
        day, month = numbers[:2] if col.order == "dmy" else numbers[1::-1]
        time = [value.hour, value.minute, value.second] if isinstance(value, datetime) else []
        return ([value.day, value.month] == [day, month] and value.year % 100 == numbers[2] % 100
                and (numbers[2] < 100 or value.year == numbers[2]) and time[:len(numbers) - 3] == numbers[3:])
    return _digits(value) == _digits(text)


def _check(rows: list[_Row], columns: list[_Column], cleaned: list[list]) -> dict:
    """Compare the clean table with the raw text again; any unexplained difference -> UntangleError.
    Returns, for the number columns: before + by_answers - total_rows_removed = after."""
    totals = {}
    for i, col in enumerate(columns):
        before = by_answers = removed = after = without = Decimal(0)
        left_out = []
        for r, out in zip(rows, cleaned):
            text, value = r.raw[i].strip(), out[i]
            if not r.long:
                text = col.fix.get(text, text)
            if not r.removed:
                text = col.rename.get(re.sub(r"[ \t\u00a0]+", " ", text), text)
            if not _matches(value, text, col):
                raise UntangleError(f"{r.line}. satır, '{col.name}': '{text}' değeri korunamadı. Tablo yüklenmedi.")
            if col.type != "number":
                continue
            if not r.long:
                source = _money(r.source[i].strip()) if i < len(r.source) else None
                source = (_parse(source[0], col.style) if source else None) or Decimal(0)
                money = col.money(text)
                before += source
                by_answers += ((_parse(money[0], col.style) if money else None) or Decimal(0)) - source
            if isinstance(value, Decimal):
                if r.removed:
                    removed += value
                else:
                    after += value
                    without += 0 if r.total else value
            elif value is not None and not r.removed:
                left_out.append({"line": r.line, "value": value})
        if before + by_answers - removed != after:
            raise UntangleError(f"'{col.name}' toplamı tutmuyor: önce {before}, cevaplarla {by_answers}, "
                                f"toplam satırları {removed}, sonra {after}. Tablo yüklenmedi.")
        if col.type == "number":
            totals[col.name] = {"before": before, "by_answers": by_answers, "total_rows_removed": removed,
                                "after": after, "without_total_rows": without, "not_counted": left_out}
    return totals
