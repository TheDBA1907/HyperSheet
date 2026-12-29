"""Formül taraması: tablo düzeni tanınmasa da her sayfadaki her formülü inceler.

Röntgenin tablo modeli tek başlık satırı ve solda etiket sütunu bekler. Bu tarama beklemez:
hücreyi, aynı satır ya da sütunda HEMEN YANINDAKİ formüllerle karşılaştırır.

  * iki yanında aynı formül süren hücre farklıysa (elle rakam ya da başka formül) -> şüpheli
  * formülde #REF! varsa -> kesin hata
  * komşularında tekrarı olmayan formül "karşılaştırılamadı" sayılır; sağlam denmez
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time

from openpyxl.utils import get_column_letter

MIN_SIDE = 2          # sapmanın her iki yanında en az bu kadar aynı formül
MIN_TOTAL = 4         # iki yanda toplam
MAX_COUNTER = 12      # formüle eklenen bu kadar küçük tam sayı sayaç, ay ya da gündür
STRUCTURAL = 3        # yan yana bu kadar hücre aynı biçimde sapıyorsa bilinçli düzendir


@dataclass
class Finding:
    sheet: str
    cells: list[tuple[int, int]]
    kind: str                       # "sabit" | "formul" | "ref"
    value: object                   # hücredeki değer / formül
    expected_at: tuple[int, int] | None = None
    support: int = 0


@dataclass
class SheetScan:
    name: str
    formulas: int = 0
    compared: set[tuple[int, int]] = field(default_factory=set)   # komşusuyla karşılaştırılabilen formüller
    verified: set[tuple[int, int]] = field(default_factory=set)   # sapsaydı uyarı verilecek (ya da verilen) formüller
    findings: list[Finding] = field(default_factory=list)
    groups: list[tuple[str, list[tuple[int, int]]]] = field(default_factory=list)
    keys: dict[tuple[int, int], str] = field(default_factory=dict)         # hücre -> göreli formül anahtarı
    parsed: dict[tuple[int, int], tuple] = field(default_factory=dict)     # hücre -> (şablon, başvurular)


def formula_text(v):
    """Hücre değeri formülse metni, değilse None (dizi formülleri dahil)."""
    if isinstance(v, str):
        return v if v.startswith("=") and len(v) > 1 else None
    text = getattr(v, "text", None)          # openpyxl ArrayFormula
    if isinstance(text, str) and text:
        return text if text.startswith("=") else "=" + text
    return None


def _norm(key: str) -> str:
    """'=+A1' ile '=A1', boşluk ve $ farkı gibi anlamı değiştirmeyen farkları siler."""
    parts = re.split(r'("(?:[^"]|"")*")', key)
    parts[::2] = [re.sub(r"\s+", "", p).upper() for p in parts[::2]]
    out = "".join(parts)
    return re.sub(r"^=\++", "=", out)


def read_cells(ws) -> dict:
    return {(c.row, c.column): c.value for row in ws.iter_rows() for c in row if c.value is not None}


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def scan(name: str, cells: dict, parse) -> SheetScan:
    out = SheetScan(name)
    keys, absolute, refs_of = {}, {}, {}
    for (r, c), v in cells.items():
        t = formula_text(v)
        if t is None:
            continue
        key, refs, tpl = parse(t, r, c)
        keys[(r, c)] = _norm(key)
        # aynı hücrelere bakan formül $ olsun olmasın aynıdır
        absolute[(r, c)] = _norm(re.sub(r"\x00(\d+)\x00", lambda m: "{%s%s%s}" % (
            refs[int(m.group(1))].sheets, refs[int(m.group(1))].a, refs[int(m.group(1))].b), tpl))
        refs_of[(r, c)] = refs
        out.parsed[(r, c)] = (tpl, refs)
    out.formulas, out.keys = len(keys), keys
    if not keys:
        return out

    def run(r, c, dr, dc, k):
        n = 0
        while keys.get((r + dr * (n + 1), c + dc * (n + 1))) == k:
            n += 1
        return n

    compared = set()
    suspects = {}                                   # hücre -> (eksen, destek, örnek)
    for (r, c), v in cells.items():
        k = keys.get((r, c))
        if k is None and not _num(v):
            continue
        if k and "#REF!" in k:
            continue
        for axis, (dr, dc) in (("col", (1, 0)), ("row", (0, 1))):
            kb, ka = keys.get((r - dr, c - dc)), keys.get((r + dr, c + dc))
            if k and k in (kb, ka):
                compared.add((r, c))
                if all(keys.get((r + i * dr, c + i * dc)) == k for i in range(-MIN_SIDE, MIN_SIDE + 1)):
                    out.verified.add((r, c))
            if k and _totals_the_line(refs_of[(r, c)], k, r, c, axis):
                continue                            # satırın kendi (ara) toplamı
            if not kb or kb != ka or kb == k or "#REF!" in kb:
                continue
            a, b = run(r, c, -dr, -dc, kb), run(r, c, dr, dc, kb)
            if a < MIN_SIDE or b < MIN_SIDE or a + b < MIN_TOTAL:
                continue
            if k:
                compared.add((r, c))
            suspects.setdefault((r, c), []).append((axis, a + b, (r - dr, c - dc)))

    for (r, c), hits in list(suspects.items()):
        k = keys.get((r, c))
        keep = []
        for axis, support, at in hits:
            pr, pc = (0, 1) if axis == "col" else (1, 0)          # dik yön
            if k:
                # dik yönde aynı formül sürüyorsa toplam satırı / ayrı bir hesap satırıdır
                if k in (keys.get((r - pr, c - pc)), keys.get((r + pr, c + pc))):
                    continue
                # komşusunun kalıbıyla yazılsaydı aynı hücrelere bakacaktı: yalnızca $ farkı
                if absolute[(r, c)] == _expected_abs(parse, cells[at], at, (r, c)):
                    continue
            else:
                n = 1
                for s in (-1, 1):
                    q = (r + s * pr, c + s * pc)
                    while _num(cells.get(q)) and any(h[0] == axis for h in suspects.get(q, ())):
                        n += 1
                        q = (q[0] + s * pr, q[1] + s * pc)
                if n >= STRUCTURAL:
                    continue
            keep.append((axis, support, at))
        if keep:
            suspects[(r, c)] = keep
        else:
            suspects[(r, c)] = []
    for (r, c), hits in sorted(suspects.items()):
        if hits:
            axis, support, at = max(hits, key=lambda h: h[1])
            out.findings.append(Finding(name, [(r, c)], "formul" if (r, c) in keys else "sabit",
                                        cells[(r, c)], at, support))

    broken = defaultdict(list)
    for p, k in keys.items():
        if "#REF!" in k:
            broken[k].append(p)
            compared.add(p)
    for ps in broken.values():
        ps.sort()
        out.findings.append(Finding(name, ps, "ref", cells[ps[0]]))

    groups = defaultdict(list)
    for p, k in sorted(keys.items()):
        groups[k].append(p)
    out.groups = sorted(groups.items(), key=lambda kv: -len(kv[1]))
    out.compared = compared
    out.verified |= {p for f in out.findings for p in f.cells if p in keys}
    return out


def _totals_the_line(refs, key, r, c, axis) -> bool:
    """=SUM(C47:E47), F47'de: yanındaki hücreleri toplar, onlarla aynı olması beklenmez."""
    if not re.match(r"=\(?(SUM|SUBTOTAL|AVERAGE)\(", key):
        return False
    for ref in refs:
        if ref.sheets or ref.b is None:
            continue
        (ra, ca), (rb, cb) = ref.a, ref.b
        if axis == "row" and ra == rb == r and cb > ca and (cb == c - 1 or ca == c + 1):
            return True
        if axis == "col" and ca == cb == c and rb > ra and (rb == r - 1 or ra == r + 1):
            return True
    return False


def _expected_abs(parse, value, at, here):
    """'at' hücresindeki formül 'here' hücresine kopyalansaydı hangi hücrelere bakardı."""
    from openpyxl.formula.translate import Translator
    a = f"{get_column_letter(at[1])}{at[0]}"
    b = f"{get_column_letter(here[1])}{here[0]}"
    try:
        text = Translator(formula_text(value), origin=a).translate_formula(b)
    except Exception:
        return None
    _, refs, tpl = parse(text, *here)
    return _norm(re.sub(r"\x00(\d+)\x00", lambda m: "{%s%s%s}" % (
        refs[int(m.group(1))].sheets, refs[int(m.group(1))].a, refs[int(m.group(1))].b), tpl))


# --------------------------------------------------------------------------- formüle eklenmiş rakam

_TOKEN = re.compile(r"""\s*(?:(?P<text>"(?:[^"]|"")*")|(?P<ref>\x00\d+\x00)|(?P<num>(?:\d+\.?\d*|\.\d+)(?:E[+-]?\d+)?%?)
                        |(?P<func>[^\W\d][\w.]*)\(|(?P<name>[^\W\d][\w.]*)|(?P<op><=|>=|<>|[-+*/^(),;<>=&]))""", re.X | re.I)
# sonucu adet, sıra ya da tarih olan işlevler: bunlara eklenen sayı hesabın parçasıdır
_COUNTING = {"ROW", "ROWS", "COLUMN", "COLUMNS", "MATCH", "COUNT", "COUNTA", "COUNTIF", "COUNTIFS", "LEN", "FIND",
             "SEARCH", "DATE", "YEAR", "MONTH", "DAY", "TODAY", "NOW", "WEEKDAY", "EOMONTH", "EDATE", "HOUR", "MINUTE"}
_WHOLES = {24, 30, 31, 60, 360, 365, 366}       # 24-B4, 30-B4: bir bütünün kalanı


def _is_scale(x: float) -> bool:
    """1, 12 ve 10'un kuvvetleri: birim ya da yüzde çevirir."""
    return x == 12 or (x > 0 and f"{x:e}".startswith("1.000000e"))


class _Unclear(Exception):
    pass


def _terms(tokens):
    """[(işaret, çarpanlar)]; çarpan: ("num", x) | ("ref",) | ("group", terimler) | ("func", ad, bağımsız değişkenler)"""
    out, sign, factors, dangling = [], 1, [], True
    while tokens:
        kind, value = tokens[-1]
        if kind == "op" and value in (")", ",", ";"):
            break
        tokens.pop()
        if kind == "op" and value in ("+", "-"):
            if dangling:                                # baştaki ya da ardışık işaret: =-(..., +-5, *-1
                sign = -sign if value == "-" else sign
            else:
                out.append((sign, factors))
                sign, factors, dangling = (-1 if value == "-" else 1), [], True
        elif kind == "op" and value not in ("(", "*", "/", "^"):
            if dangling:
                raise _Unclear
            out += [(sign, factors), (1, [("compare",)])]
            sign, factors, dangling = 1, [], True
        elif kind == "op" and value != "(":
            if dangling:
                raise _Unclear
            dangling = True
        else:
            if not dangling:
                raise _Unclear
            if kind == "op":                            # "("
                factors.append(("group", _terms(tokens)))
                if not tokens or tokens.pop()[1] != ")":
                    raise _Unclear
            elif kind == "func":
                args = [_terms(tokens)]
                while tokens and tokens[-1][1] in (",", ";"):
                    tokens.pop()
                    args.append(_terms(tokens))
                if not tokens or tokens.pop()[1] != ")":
                    raise _Unclear
                factors.append(("func", value, args))
            elif kind == "num":
                factors.append(("num", float(value[:-1]) / 100 if value.endswith("%") else float(value)))
            else:
                factors.append((kind,))
            dangling = False
    if factors:
        out.append((sign, factors))
    return out


def _collect(terms, sign, found, scales):
    """Toplama giren sayıları found'a, hücreye bakan terimlerin işaretlerini scales["signs"]'a yazar."""
    for s, factors in terms:
        s *= sign
        if factors[0][0] == "compare":
            raise _Unclear                              # sonuç toplam değil: karşılaştırma ya da metin
        numbers = [f[1] for f in factors if f[0] == "num"]
        rest = [f for f in factors if f[0] != "num"]
        if not rest:
            if len(factors) == 1:
                found.append((s, numbers[0]))
            continue
        scales["numbers"] += numbers
        scales["divided"] |= len(rest) > 1 or bool(numbers)
        only = rest[0]
        if len(rest) == 1 and only[0] == "group" and all(_is_scale(x) for x in numbers):
            _collect(only[1], s, found, scales)
        elif len(factors) == 1 and only[0] == "func" and only[1].upper() == "SUM":
            for arg in only[2]:
                _collect(arg, s, found, scales)
        else:
            scales["signs"].add(s)


def added_numbers(template: str) -> list[float]:
    """Hücreye bakan formüle toplama/çıkarmayla eklenmiş, olağan sayılmayan rakamlar (belirsizse boş liste).

    Olağan sayılanlar: işlev bağımsız değişkeni (SUM dışında), 12'ye kadar tam sayı (sayaç), 1'den küçük
    (oran), yıl, bir bütünün kalanı (100-B4, 24-B4), yüzde farkı (B4/C4*100-100), 1/12/10'un kuvveti
    dışında bir çarpanı da olan formül (B4*9/5+32: birim çevirme, tarife), adet/sıra/tarih hesabı.
    """
    body = template.lstrip("=")
    if "\x00" not in body or not re.search(r"\d", re.sub(r"\x00\d+\x00", "", body)):
        return []
    tokens, at = [], 0
    while at < len(body.rstrip()):
        m = _TOKEN.match(body, at)
        if not m:
            return []                                   # dizi sabiti, hata değeri...
        tokens.append((m.lastgroup, m.group(m.lastgroup)))
        at = m.end()
    if any(k == "func" and v.upper() in _COUNTING for k, v in tokens):
        return []
    tokens.reverse()
    found, scales = [], {"numbers": [], "signs": set(), "divided": False}
    try:
        terms = _terms(tokens)
        if tokens:
            return []
        _collect(terms, 1, found, scales)
    except _Unclear:
        return []
    if not scales["signs"] or not all(_is_scale(x) for x in scales["numbers"]):
        return []

    def ordinary(s, x):
        whole = x.is_integer()
        return (x < 1 or whole and x <= MAX_COUNTER or whole and 1900 <= x <= 2100
                or s > 0 and scales["signs"] == {-1} and (x in _WHOLES or _is_scale(x))
                or x == 100 and scales["divided"])
    return [x for s, x in found if not ordinary(s, x)]


def find_added_numbers(scan: SheetScan, is_date) -> list[tuple[tuple[int, int], list[float]]]:
    """Sayfadaki eklenmiş rakamlar. Aynı biçim STRUCTURAL kez tekrarlanıyorsa kuraldır; tarihe gün eklemek olağandır."""
    by_template = defaultdict(list)
    for p, (tpl, refs) in scan.parsed.items():
        if refs:
            by_template[tpl].append(p)
    shapes = defaultdict(list)
    for tpl, ps in by_template.items():
        shapes[_norm(re.sub(r"\x00\d+\x00", "\x00", tpl))] += ps
    out = []
    for ps in shapes.values():
        if len(ps) >= STRUCTURAL:
            continue
        for p in ps:
            tpl, refs = scan.parsed[p]
            numbers = added_numbers(tpl)
            if numbers and not is_date(p) and not any(is_date(x.a) for x in refs if not x.sheets):
                out.append((p, numbers))
    return sorted(out)


# --------------------------------------------------------------------------- etiketler

class Labels:
    """Tablo tanınmasa da hücreye ad bulur: solundaki en yakın metin, üstündeki en yakın başlık."""

    def __init__(self, cells):
        self.rows, self.cols = defaultdict(list), defaultdict(list)
        for (r, c), v in cells.items():
            if isinstance(v, str) and not v.startswith("=") and re.search(r"\w", v) and len(v) <= 60:
                self.rows[r].append((c, " ".join(v.split())))
                self.cols[c].append((r, " ".join(v.split())))
            elif isinstance(v, (datetime, date)) and not isinstance(v, time):
                self.cols[c].append((r, f"{v.day:02d}.{v.month:02d}.{v.year}"))
        for d in (self.rows, self.cols):
            for k in d:
                d[k].sort()

    def row(self, r, c):
        left = [t for cc, t in self.rows.get(r, ()) if cc < c]
        return left[-1] if left else None

    def col(self, r, c):
        up = [t for rr, t in self.cols.get(c, ()) if rr < r]
        return up[-1] if up else None

    def context(self, r, c):
        return " · ".join(x for x in (self.col(r, c), self.row(r, c)) if x)
