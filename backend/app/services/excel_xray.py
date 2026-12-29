"""Excel röntgeni (prototip).

Bir Excel dosyasına bakar ve "bu dosya ne hesaplıyor" sorusunu cevaplar:
  * aynı düzendeki sayfaları tek tabloya bağlar (12 ay sayfası -> Ay boyutu),
  * yüzlerce hücre formülünü birkaç okunur kurala çevirir (=B4-B5 -> Kâr = Gelir − Gider),
  * kalıbı bozan hücreleri gösterir (formül yerine elle yazılmış rakam, eksik ay, eksik bölge).

Kullanım:  python -m app.services.excel_xray dosya.xlsx
API:       POST /api/v1/hyper/import/xray  (önce /import/preview ile yüklenen dosya)
"""
from __future__ import annotations

import re
import sys
from bisect import bisect_left
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, time

from openpyxl import load_workbook
from openpyxl.formula.translate import Translator
from openpyxl.styles.numbers import is_date_format
from openpyxl.utils import column_index_from_string, get_column_letter

from app.services import formula_scan, similar_sheets

AYLAR = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz",
         "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]
MONTHS_EN = ["January", "February", "March", "April", "May", "June", "July",
             "August", "September", "October", "November", "December"]
FUNC_TR = {"SUM": "TOPLA", "IF": "EĞER", "SUMIFS": "ÇOKETOPLA", "AVERAGE": "ORTALAMA",
           "SUMPRODUCT": "TOPLA.ÇARPIM", "INDEX": "İNDİS", "MATCH": "KAÇINCI",
           "IFERROR": "EĞERHATA", "ROUND": "YUVARLA", "MIN": "MİN", "MAX": "MAK"}

# --------------------------------------------------------------------------- formül çözümleme

_SHEET = r"(?:'(?P<qs>(?:[^']|'')+)'|(?P<s>[A-Za-z_À-ɏ][\wÀ-ɏ.]*(?::[A-Za-z_À-ɏ][\wÀ-ɏ.]*)?))!"
_CELL = r"\$?[A-Z]{1,3}\$?\d+"
REF_RE = re.compile(rf"(?<![\w$.])(?:{_SHEET})?(?P<a>{_CELL})(?::(?P<b>{_CELL}))?(?![\w(])")
CELL_RE = re.compile(r"(\$?)([A-Z]{1,3})(\$?)(\d+)")


@dataclass(frozen=True)
class Ref:
    sheets: tuple[str, ...] | None      # None = aynı sayfa; (a,) tek sayfa; (a, b) 3B aralık
    a: tuple[int, int]                  # (satır, sütun) mutlak
    b: tuple[int, int] | None
    key: str                            # konumdan bağımsız (göreli) gösterim


def _cell(text: str, row: int, col: int):
    m = CELL_RE.fullmatch(text)
    ca, cl, ra, rn = m.groups()
    c, r = column_index_from_string(cl), int(rn)
    kc = f"C{c}" if ca else f"C[{c - col}]"
    kr = f"R{r}" if ra else f"R[{r - row}]"
    return (r, c), kr + kc


def parse_formula(text: str, row: int, col: int):
    """Formülü (göreli anahtar, referans listesi, şablon) olarak döndürür."""
    parts = re.split(r'("(?:[^"]|"")*")', text)          # metinleri ayır
    refs: list[Ref] = []
    out = []
    for i, part in enumerate(parts):
        if i % 2:
            out.append(part)
            continue

        def sub(m):
            sh = m.group("qs") or m.group("s")
            sheets = None
            if sh:
                sh = sh.replace("''", "'")
                sheets = tuple(sh.split(":")) if ":" in sh else (sh,)
            a, ka = _cell(m.group("a"), row, col)
            b, kb = (None, "")
            if m.group("b"):
                b, kb = _cell(m.group("b"), row, col)
            key = (("@" + ":".join(sheets) + "!") if sheets else "") + ka + ((":" + kb) if kb else "")
            refs.append(Ref(sheets, a, b, key))
            return "\x00%d\x00" % (len(refs) - 1)

        out.append(REF_RE.sub(sub, part))
    template = "".join(out)
    key = re.sub(r"\x00(\d+)\x00", lambda m: "{" + refs[int(m.group(1))].key + "}", template)
    return key, refs, template


# --------------------------------------------------------------------------- sayfa düzeni

@dataclass
class Grid:
    name: str
    header_row: int
    label_col: int
    col_labels: dict[int, str]
    row_labels: dict[int, str]
    corner: str | None
    data: dict[tuple[int, int], object] = field(default_factory=dict)   # (r,c) -> değer/formül

    def signature(self):
        return (tuple(sorted(self.col_labels.items())), tuple(sorted(self.row_labels.items())))


@dataclass
class Flat:
    name: str
    header_row: int
    columns: dict[int, str]
    dims: list[str]
    measures: list[str]
    nrows: int
    last_row: int
    formulas: int


def _is_formula(v):
    return isinstance(v, str) and v.startswith("=")


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _is_text(v):
    return isinstance(v, str) and not v.startswith("=") and v.strip() != ""


_REF = re.compile(r"\$?([A-Z]{1,3})\$?(\d+)")


def _looks_like_crosstab(cells, hr, below, dims, meas, hdr) -> bool:
    """Items down, periods / regions across (a budget), even with 10+ rows: not a flat list.

    Signs: a single label column and either the headers across are periods (Ocak 2026,
    2026 Q1 …) or formulas reach other rows of their own column (=B2-B3), as a budget does;
    a flat list's formulas stay on their row (=F2*G2).
    """
    if len(dims) != 1:
        return False
    from app.storage import datelevels
    labels = [str(v) for c, v in hdr.items() if v not in dims]
    if labels and all(datelevels.period_of(l) is not None for l in labels if l in meas):
        return True
    for r in below:
        for (rr, c), v in cells.items():
            if rr == r and _is_formula(v):
                if any(int(n) != r for _, n in _REF.findall(str(v).upper())):
                    return True
    return False


def classify(ws):
    cells = {(c.row, c.column): c.value for row in ws.iter_rows() for c in row if c.value is not None}
    if not cells:
        return None
    # düz tablo: başlık satırı + en az 10 satır
    rows = sorted({r for r, _ in cells})
    for hr in rows[:5]:
        hdr = {c: v for (r, c), v in cells.items() if r == hr and _is_text(v)}
        if len(hdr) < 2:
            continue
        below = [r for r in rows if r > hr]
        if len(below) < 10:
            break
        dims, meas, cols = [], [], {}
        nform = 0
        for c, label in sorted(hdr.items()):
            vals = [cells.get((r, c)) for r in below]
            filled = [v for v in vals if v is not None]
            if len(filled) < 0.8 * len(below):
                continue
            cols[c] = label
            nform += sum(1 for v in filled if _is_formula(v))
            if sum(1 for v in filled if _is_text(v)) > 0.8 * len(filled):
                dims.append(label)
            else:
                meas.append(label)
        if dims and meas and not _looks_like_crosstab(cells, hr, below, dims, meas, hdr):
            return Flat(ws.title, hr, cols, dims, meas, len(below), max(below), nform)
        break
    # ızgara: sayısal / formül hücrelerinin solunda etiket sütunu, üstünde başlık satırı
    data = {k: v for k, v in cells.items() if _is_num(v) or _is_formula(v)}
    if not data:
        return None
    r0 = min(r for r, _ in data); r1 = max(r for r, _ in data)
    c0 = min(c for _, c in data); c1 = max(c for _, c in data)
    hr = next((r for r in range(r0 - 1, 0, -1)
               if any(_is_text(cells.get((r, c))) for c in range(c0, c1 + 1))), None)
    lc = next((c for c in range(c0 - 1, 0, -1)
               if any(_is_text(cells.get((r, c))) for r in range(r0, r1 + 1))), None)
    if hr is None or lc is None:
        return None
    col_labels = {c: str(cells[(hr, c)]).strip() for c in range(c0, c1 + 1) if _is_text(cells.get((hr, c)))}
    row_labels = {r: str(cells[(r, lc)]).strip() for r in range(r0, r1 + 1) if _is_text(cells.get((r, lc)))}
    corner = cells.get((hr, lc)) if _is_text(cells.get((hr, lc))) else None
    g = Grid(ws.title, hr, lc, col_labels, row_labels, corner)
    g.data = {k: v for k, v in data.items() if k[0] in row_labels and k[1] in col_labels}
    return g


# --------------------------------------------------------------------------- etiketle anlatma

class Describer:
    def __init__(self, grids: dict[str, Grid], flats: dict[str, Flat], groups: dict[str, list[str]]):
        self.grids, self.flats, self.groups = grids, flats, groups

    def label(self, sheet, r, c, here):
        g = self.grids.get(sheet)
        if g is None:
            return None
        hr, hc, hs = here
        rl, cl = g.row_labels.get(r), g.col_labels.get(c)
        if c == g.label_col and r in g.row_labels:
            return g.corner or "etiket"
        if sheet == hs:
            if c == hc and rl:
                return rl
            if r == hr and cl:
                return cl
        if rl and cl:
            return f"{rl}·{cl}"
        return None

    def ref(self, ref: Ref, sheet: str, row: int, col: int):
        here = (row, col, sheet)
        target = ref.sheets[0] if ref.sheets else sheet
        if ref.sheets and len(ref.sheets) == 2:          # 3B: Ocak:Aralık!B4
            first, last = ref.sheets
            inner = self.label(first, *ref.a, (row, col, first)) or get_column_letter(ref.a[1]) + str(ref.a[0])
            return f"{inner} [{first}…{last}]"
        if ref.b is None:
            lab = self.label(target, *ref.a, here)
            if ref.sheets:
                return f"{target}:{lab}" if lab else f"{target}!{get_column_letter(ref.a[1])}{ref.a[0]}"
            return lab or f"{get_column_letter(ref.a[1])}{ref.a[0]}"
        (ra, ca), (rb, cb) = ref.a, ref.b
        fl = self.flats.get(target)
        if fl and ca == cb and ra <= fl.header_row + 1 and rb >= fl.last_row - 1 and ca in fl.columns:
            return f"{target}[{fl.columns[ca]}]"
        g = self.grids.get(target)
        prefix = f"{target}:" if ref.sheets else ""
        if g:
            if ra == rb and ca in g.col_labels and cb in g.col_labels:
                names = [g.col_labels[c] for c in range(ca, cb + 1) if c in g.col_labels]
                return prefix + self._span(names)
            if ca == cb and ra in g.row_labels and rb in g.row_labels:
                names = [g.row_labels[r] for r in range(ra, rb + 1) if r in g.row_labels]
                return prefix + self._span(names)
        return f"{prefix}{get_column_letter(ca)}{ra}:{get_column_letter(cb)}{rb}"

    @staticmethod
    def _span(names):
        if len(names) <= 3:
            return ", ".join(names)
        return f"{names[0]}…{names[-1]} ({len(names)})"

    def formula(self, text, sheet, row, col):
        key, refs, tpl = parse_formula(text, row, col)
        # "Ocak!B4+Şubat!B4+..." -> tek ifade
        body = tpl.lstrip("=").strip()
        if refs and re.fullmatch(r"\x00\d+\x00(?:\s*\+\s*\x00\d+\x00)+", body):
            if all(r.sheets and len(r.sheets) == 1 and r.b is None and r.a == (row, col) for r in refs):
                used = [r.sheets[0] for r in refs]
                return f"sayfaların toplamı: {self._span(used)}", used
        words = [self.ref(r, sheet, row, col) for r in refs]
        parts = re.split(r'("(?:[^"]|"")*")', tpl.lstrip("="))
        for i in range(0, len(parts), 2):          # metin sabitlerine dokunma
            t = re.sub(r"\b([A-Z][A-Z.]+)\(", lambda m: FUNC_TR.get(m.group(1), m.group(1)) + "(", parts[i])
            t = t.replace("-", " − ").replace("+", " + ").replace("*", " × ").replace("/", " / ")
            parts[i] = re.sub(r"\s+", " ", t).replace("( ", "(").replace(" )", ")")
        out = "".join(parts)
        out = re.sub(r"\x00(\d+)\x00", lambda m: words[int(m.group(1))], out)
        return out.strip(), None


# --------------------------------------------------------------------------- analiz

@dataclass
class Rule:
    name: str
    expr: str
    count: int
    where: str


@dataclass
class Issue:
    sheet: str
    cell: str
    context: str
    found: str
    expected: str
    at: tuple[int, int] | None = None      # yalnız "elle eklenmiş rakam": yan yana olanlar özetlenir


def _dim_name(names):
    if set(names) <= set(AYLAR) or set(names) <= set(MONTHS_EN):
        return "Ay"
    return "Sayfa"


MIN_PEERS = 3              # beklenti için aynı formülü taşıyan en az bu kadar benzer hücre
PEER_SHARE = 0.9           # benzer hücrelerin en az bu kadarı aynı olmalı


def _agree(n: int, total: int) -> bool:
    return n >= MIN_PEERS and n >= PEER_SHARE * total


def _cells_key(text, r, c) -> str:
    """Aynı konumdaki iki formül aynı hücrelere bakıyorsa aynı anahtar ($ farkı önemsiz)."""
    _, refs, tpl = parse_formula(text, r, c)
    return formula_scan._norm(re.sub(r"\x00(\d+)\x00", lambda m: "{%s%s%s}" % (
        refs[int(m.group(1))].sheets, refs[int(m.group(1))].a, refs[int(m.group(1))].b), tpl))


def _adds_sheets(text, r, c) -> bool:
    """=Ocak!B4+Şubat!B4 ya da =SUM(Ocak:Aralık!B4): başka sayfaların aynı hücresini birleştirir."""
    refs = parse_formula(text, r, c)[1]
    return (bool(refs) and all(x.sheets and x.b is None and x.a == (r, c) for x in refs)
            and len({s for x in refs for s in x.sheets}) > 1)


def _has_inputs(text, r, c, cells) -> bool:
    """Formül bu sayfada yazılsaydı hesaplayacak bir şey bulur muydu? (kırılım boşsa toplam elle girilir)"""
    return _any_filled(parse_formula(text, r, c)[1], cells)


def _any_filled(refs, cells) -> bool:
    own = [x for x in refs if not x.sheets]
    if not own or any(x.a in cells for x in own):
        return True
    for x in own:
        if x.b is None:
            continue
        (r1, c1), (r2, c2) = x.a, x.b
        if (r2 - r1 + 1) * (c2 - c1 + 1) <= len(cells):
            if any((rr, cc) in cells for rr in range(r1, r2 + 1) for cc in range(c1, c2 + 1)):
                return True
        elif any(r1 <= rr <= r2 and c1 <= cc <= c2 for rr, cc in cells):
            return True
    return False


_QUOTED = r"'(?:[^']|'')+'!"
_NAME_RE = re.compile(rf"{_QUOTED}|(?<![\w.$!\[\]'])([^\W\d][\w.]*)(?![\w.(!:\[\]])")
_WHOLE_RE = re.compile(rf"(?<![\w.$:!'\]])({_QUOTED}|[^\W\d][\w.]*(?::[^\W\d][\w.]*)?!)?"
                       rf"(?:\$?([A-Z]{{1,3}}):\$?([A-Z]{{1,3}})|\$?(\d+):\$?(\d+))(?![\w.(:!])|{_QUOTED}")


class _Precedents:
    """Bir formülün baktığı hücreleri, dosyadaki öbür formüllerin üzerinden de geçerek izler."""

    def __init__(self, sheet_cells, defined_names):
        self.index = {n.casefold(): i for i, n in enumerate(sheet_cells)}     # dosyadaki sıra: 3B aralık için
        self.names = {n.casefold(): x.attr_text for n, x in defined_names.items() if x.attr_text}
        self.formulas, self.rows = {}, [defaultdict(list) for _ in sheet_cells]
        for i, cells in enumerate(sheet_cells.values()):
            for (r, c), v in sorted(cells.items(), key=lambda kv: kv[0]):
                if text := formula_scan.formula_text(v):
                    self.formulas[(i, r, c)] = text
                    self.rows[i][c].append(r)
        self.areas, self.loops = {}, {}            # önbellek

    def _expand(self, text) -> str:
        """Adları hedefiyle, B:C ve 8:9 biçimini hücre aralığıyla yazar."""
        def whole(m):
            sheet, c1, c2, r1, r2 = m.groups()
            if c1:
                return f"{sheet or ''}{c1}1:{c2}1048576"
            return f"{sheet or ''}A{r1}:XFD{r2}" if r1 else m.group(0)

        parts = re.split(r'("(?:[^"]|"")*")', text)
        for i in range(0, len(parts), 2):
            part = _NAME_RE.sub(lambda m: self.names.get((m.group(1) or "").casefold(), m.group(0)), parts[i])
            parts[i] = _WHOLE_RE.sub(whole, part)
        return "".join(parts)

    def _areas(self, text, i, r, c) -> list:
        out = []
        for x in parse_formula(self._expand(text), r, c)[1]:
            ends = [self.index.get(s.casefold()) for s in x.sheets] if x.sheets else [i]
            if None in ends:
                continue                           # başka dosya ya da olmayan sayfa
            (r1, c1), (r2, c2) = x.a, x.b or x.a
            out += [(j, min(r1, r2), min(c1, c2), max(r1, r2), max(c1, c2))
                    for j in range(min(ends), max(ends) + 1)]
        return out

    def _new_formulas(self, area, skip):
        """Alandaki, bu gezide henüz görülmemiş formüller; skip görülenlerin üzerinden atlatır."""
        j, r1, c1, r2, c2 = area
        columns = self.rows[j]
        for c in ([c1] if c1 == c2 else [c for c in columns if c1 <= c <= c2]):
            rows, jump = columns.get(c, ()), skip[(j, c)]
            n = bisect_left(rows, r1)
            while True:
                path = []
                while n in jump:
                    path.append(n)
                    n = jump[n]
                jump.update(dict.fromkeys(path, n))
                if n >= len(rows) or rows[n] > r2:
                    break
                jump[n] = n + 1
                yield j, rows[n], c

    def reaches_itself(self, text, sheet, r, c) -> bool:
        """Formül (r,c) hücresine yazılsaydı döngü olur muydu?"""
        home = self.index[sheet.casefold()]
        todo, seen, skip = [self._areas(text, home, r, c)], set(), defaultdict(dict)
        while todo:
            for area in todo.pop():
                if area in seen:
                    continue
                seen.add(area)
                j, r1, c1, r2, c2 = area
                if j == home and r1 <= r <= r2 and c1 <= c <= c2:
                    return True
                for p in self._new_formulas(area, skip):
                    if p not in self.areas:
                        self.areas[p] = self._areas(self.formulas[p], *p)
                    todo.append(self.areas[p])
        return False

    def is_source(self, text, sheet, r, c, peer) -> bool:
        """Beklenen formül bu hücrenin kendisine mi bakıyor? Öyleyse hücre kaynaktır, rakam girdidir.

        peer: formülün örnek alındığı (metin, sayfa, satır, sütun). Orada da döngü varsa dosya zaten
        döngülüdür; bu, hücrenin kaynak olduğunu göstermez.
        """
        if not self.reaches_itself(text, sheet, r, c):
            return False
        if peer not in self.loops:
            self.loops[peer] = self.reaches_itself(*peer)
        return not self.loops[peer]


def _moved(text, at, to) -> str:
    """at hücresindeki formül to hücresine kopyalansaydı nasıl yazılırdı (çözümlenemiyorsa olduğu gibi)."""
    try:
        return Translator(text, origin=f"{get_column_letter(at[1])}{at[0]}").translate_formula(
            f"{get_column_letter(to[1])}{to[0]}")
    except Exception:
        return text


def _check_siblings(grids, groups, totals, sheet_cells, d, precedents, issues, checked) -> None:
    """Formül beklenen yerdeki elle rakamı, aynı düzendeki diğer sayfalara bakarak bulur.

      * diğer sayfalarda aynı hücre aynı formülse bu sayfada da o beklenir,
      * özet sayfada, üyelerin girdi hücresi için aynı satır/sütundaki gibi sayfaların toplamı beklenir.
    Yan yana STRUCTURAL kadar hücre elle yazılmışsa bilinçli düzendir. Denetlenen formüller checked'e eklenir.
    """
    known = {(i.sheet, i.cell) for i in issues}
    for gname, ms in groups.items():
        at = defaultdict(dict)                     # (r,c) -> {üye sayfa: formül anahtarı / None}
        for s in ms:
            for (r, c), v in grids[s].data.items():
                at[(r, c)][s] = _cells_key(v, r, c) if _is_formula(v) else None
        for s in ms + [t for t, gn in totals.items() if gn == gname]:
            data = grids[s].data
            expected = {}                          # (r,c) -> (beklenen formül, gerekçe)
            for (r, c), v in data.items():
                others = {n: k for n, k in at[(r, c)].items() if n != s}
                key, n = Counter(others.values()).most_common(1)[0] if others else (None, 0)
                if key is None or not _agree(n, len(others)):
                    continue
                if _is_formula(v):
                    if _cells_key(v, r, c) == key:
                        checked.add((s, r, c))
                    continue
                es = next(name for name, k in others.items() if k == key)
                text = grids[es].data[(r, c)]
                if _has_inputs(text, r, c, sheet_cells[s]) and not precedents.is_source(
                        text, s, r, c, (text, es, r, c)):
                    expected[(r, c)] = (d.formula(text, es, r, c)[0], f"diğer {n} sayfada bu hücre böyle")
            if s in totals:
                inputs = {p for p in data if at[p] and not any(at[p].values())}
                sums = {p for p in inputs if _is_formula(data[p]) and _adds_sheets(data[p], *p)}
                for r, c in inputs:
                    if _is_formula(data[(r, c)]):
                        continue
                    row = {p for p in inputs if p[0] == r and p[1] != c}
                    col = {p for p in inputs if p[1] == c and p[0] != r}
                    # iki yön de desteklemeli: toplanmayan bir satır (fiyat gibi) hata değildir
                    if not (row & sums and col & sums):
                        continue
                    line = next((x for x in (row, col) if _agree(len(x & sums), len(x))), None)
                    if line:
                        expected[(r, c)] = (f"{len(ms)} sayfanın toplamı ({ms[0]}…{ms[-1]})",
                                            f"aynı satır/sütunda {len(line & sums)} hücre böyle")
            for (r, c), (text, why) in sorted(expected.items()):
                cell = f"{get_column_letter(c)}{r}"
                if (s, cell) in known or _run_length(expected, r, c) >= formula_scan.STRUCTURAL:
                    continue
                g = grids[s]
                issues.append(Issue(s, cell, " · ".join((s, g.col_labels[c], g.row_labels[r])),
                                    f"elle yazılmış rakam: {_number(data[(r, c)])}", f"{text} ({why})"))


def _run_length(cells, r, c) -> int:
    """(r,c) hücresinden geçen kesintisiz satır ya da sütun parçasının uzunluğu (uzun olanı)."""
    best = 1
    for dr, dc in ((1, 0), (0, 1)):
        n = 1
        for sign in (-1, 1):
            i = 1
            while (r + sign * i * dr, c + sign * i * dc) in cells:
                n, i = n + 1, i + 1
        best = max(best, n)
    return best


def analyze(path):
    wb = load_workbook(path)                       # formüller (değerler değil)
    grids, flats, other = {}, {}, []
    unmapped = []                                  # formülü var ama tablo modeli çıkarılamadı
    scans, sheet_cells = {}, {}
    total_formulas = 0
    for ws in wb.worksheets:
        k = classify(ws)
        sheet_cells[ws.title] = formula_scan.read_cells(ws)
        scans[ws.title] = formula_scan.scan(ws.title, sheet_cells[ws.title], parse_formula)
        n = scans[ws.title].formulas
        total_formulas += n
        if isinstance(k, Grid):
            grids[ws.title] = k
        elif isinstance(k, Flat):
            flats[ws.title] = k
        else:
            (unmapped if n else other).append(ws.title)

    # aynı düzendeki ızgaraları grupla
    by_sig = defaultdict(list)
    for name, g in grids.items():
        by_sig[g.signature()].append(name)
    groups = {}
    totals = {}                        # özet sayfa -> grup adı
    for names in by_sig.values():
        if len(names) < 2:
            continue
        # diğer sayfaları toplayan sayfa (Yıllık gibi) üye değil, özet sayılır
        members = []
        for n in names:
            g = grids[n]
            cross = sum(1 for v in g.data.values() if _is_formula(v) and "!" in v)
            (totals.__setitem__(n, None) if cross >= 0.3 * len(g.data) else members.append(n))
        if not members:                # hepsi başka sayfaları okuyor: özetlenecek üye yok, ayrı raporlardır
            for n in names:
                del totals[n]
            continue
        gname = members[0]
        groups[gname] = members
        for n in names:
            if n in totals:
                totals[n] = gname
    member_of = {n: gname for gname, ms in groups.items() for n in ms}

    d = Describer(grids, flats, groups)
    precedents = _Precedents(sheet_cells, wb.defined_names)
    rules: list[Rule] = []
    issues: list[Issue] = []
    models = []
    checked = set()                                # (sayfa, r, c): bir beklentiyle karşılaştırılan formül

    # --- ızgara grupları ve tek ızgaralar
    units = [(gname, ms) for gname, ms in groups.items()]
    units += [(n, [n]) for n in grids if n not in member_of and n not in totals]
    for gname, ms in units:
        g0 = grids[ms[0]]
        # her konum için tür: formül anahtarı / 'sabit'
        kinds = defaultdict(dict)       # (r,c) -> {sheet: kind}
        texts = {}
        for s in ms:
            for (r, c), v in grids[s].data.items():
                if _is_formula(v):
                    key, _, _ = parse_formula(v, r, c)
                    kinds[(r, c)][s] = key
                    texts[(s, r, c)] = v
                else:
                    kinds[(r, c)][s] = "sabit"
        # satır ve sütun bazında baskın tür
        line_kind, line_count = {}, {}
        for axis in ("row", "col"):
            buckets = defaultdict(list)
            for (r, c), per in kinds.items():
                buckets[r if axis == "row" else c].extend(per.values())
            for idx, ks in buckets.items():
                line_count[(axis, idx)] = Counter(ks)
                k, n = line_count[(axis, idx)].most_common(1)[0]
                if n >= 0.6 * len(ks) and len(ks) >= 2:
                    line_kind[(axis, idx)] = (k, n, len(ks))

        # kurallar: aynı anahtar = aynı kural
        rule_cells = defaultdict(list)
        for (r, c), per in kinds.items():
            for s, k in per.items():
                if k != "sabit":
                    rule_cells[k].append((s, r, c))
        inputs = Counter()
        for (r, c), per in kinds.items():
            for s, k in per.items():
                if k == "sabit":
                    inputs[r] += 1
        for k, cl in sorted(rule_cells.items(), key=lambda kv: -len(kv[1])):
            rows = {r for _, r, _ in cl}; cols = {c for _, _, c in cl}
            # tek tük sapmaları kural sayma, onlar hata olarak çıkacak
            dominant = any(line_kind.get(("row", r), ("",))[0] == k for r in rows) or \
                any(line_kind.get(("col", c), ("",))[0] == k for c in cols)
            if not dominant and len(cl) < 2:
                continue
            s, r, c = cl[0]
            expr, _ = d.formula(texts[(s, r, c)], s, r, c)
            if len(rows) == 1:
                name = g0.row_labels.get(r, f"satır {r}")
                where = "her sütunda" if len(cols) == len(g0.col_labels) else f"{len(cols)} sütunda"
            elif len(cols) == 1:
                name = g0.col_labels.get(c, f"sütun {get_column_letter(c)}")
                where = "her satırda" if len(rows) == len(g0.row_labels) else f"{len(rows)} satırda"
            else:
                name = f"{g0.row_labels.get(r)}·{g0.col_labels.get(c)}"
                where = f"{len(rows)} satır × {len(cols)} sütun"
            if not dominant:
                continue
            rules.append(Rule(name, expr, len(cl), f"{gname if len(ms) == 1 else _dim_name(ms) + ' sayfaları'} · {where}"))

        # sapmalar: aynı düzendeki sayfalar birbiriyle karşılaştırılır (tek sayfayı formül taraması inceler)
        seen = set()
        for (r, c), per in (kinds.items() if len(ms) > 1 else ()):
            for s, k in per.items():
                for axis, idx in (("row", r), ("col", c)):
                    lk = line_kind.get((axis, idx))
                    if not lk or lk[0] == k or lk[0] == "sabit" or (s, r, c) in seen:
                        continue
                    # sütun kuralı ile satır kuralı çakışıyorsa (ör. Toplam sütunu) diğer ekseni de kontrol et
                    other_axis = line_kind.get(("col" if axis == "row" else "row", c if axis == "row" else r))
                    if other_axis and other_axis[0] == k:
                        continue
                    exp_cell = next((rc for rc, p in kinds.items()
                                     if (rc[0] if axis == "row" else rc[1]) == idx and lk[0] in p.values()), None)
                    es = next(ss for ss, kk in kinds[exp_cell].items() if kk == lk[0])
                    peer = (texts[(es, *exp_cell)], es, *exp_cell)
                    if precedents.is_source(_moved(peer[0], exp_cell, (r, c)), s, r, c, peer):
                        continue
                    seen.add((s, r, c))
                    exp_expr, _ = d.formula(texts[(es, *exp_cell)], es, *exp_cell)
                    ctx = " · ".join(x for x in (s if len(ms) > 1 else None,
                                                 g0.col_labels.get(c), g0.row_labels.get(r)) if x)
                    if k == "sabit":
                        val = grids[s].data[(r, c)]
                        found = f"elle yazılmış rakam: {val:,.0f}".replace(",", ".")
                    else:
                        found, _ = d.formula(texts[(s, r, c)], s, r, c)
                        found = "farklı formül: " + found
                    issues.append(Issue(s, f"{get_column_letter(c)}{r}", ctx, found,
                                        f"{exp_expr} (aynı satır/sütunda {lk[1]} hücre böyle)"))

        if len(ms) > 1:
            # denetlenen: kurala uyan ve yerine rakam yazılsaydı yukarıda uyarı verilecek olan
            for s, r, c in texts:
                k = kinds[(r, c)][s]
                counts = [line_count[("row", r)], line_count[("col", c)]]
                rule = any(n[k] - 1 >= 0.6 * n.total() for n in counts)
                typed = any(n["sabit"] + 1 >= 0.6 * n.total() for n in counts)
                if (s, r, c) in seen or (rule and not typed):
                    checked.add((s, r, c))

        # model önerisi
        derived_cols = {c for c in g0.col_labels if line_kind.get(("col", c), ("sabit",))[0] != "sabit"
                        and all(per.get(s, "sabit") != "sabit" for (rr, cc), per in kinds.items() if cc == c for s in ms)}
        derived_rows = {r for r in g0.row_labels
                        if line_kind.get(("row", r), ("sabit",))[0] != "sabit" or inputs[r] == 0}
        members_c = [g0.col_labels[c] for c in sorted(g0.col_labels) if c not in derived_cols]
        meas_in = [g0.row_labels[r] for r in sorted(g0.row_labels) if r not in derived_rows]
        meas_f = [g0.row_labels[r] for r in sorted(g0.row_labels) if r in derived_rows]
        if not any(k == "sabit" for per in kinds.values() for k in per.values()):
            srcs = sorted({r.sheets[0] for s in ms for (rr, cc), v in grids[s].data.items() if _is_formula(v)
                           for r in parse_formula(v, rr, cc)[1] if r.sheets})
            models.append({"unit": gname, "report": srcs})
            continue
        dims = []
        if len(ms) > 1:
            dims.append((_dim_name(ms), ms))
        dims.append(("(sütunlar, adını sen koy)", members_c))
        models.append({
            "unit": gname if len(ms) == 1 else f"{len(ms)} sayfa ({ms[0]}…{ms[-1]})",
            "sheets": list(ms),
            "dims": dims, "inputs": meas_in, "formulas": meas_f,
            "auto": [g0.col_labels[c] for c in sorted(derived_cols)],
            "totals": [t for t, gn in totals.items() if gn == gname],
        })

    # --- özet sayfalar (Yıllık): her hücre tüm üyeleri toplamalı
    for t, gname in totals.items():
        if gname is None:
            continue
        ms = groups[gname]; g = grids[t]
        cnt = 0
        for (r, c), v in g.data.items():
            if not _is_formula(v):
                continue
            expr, used = d.formula(v, t, r, c)
            if used is None:
                continue
            cnt += 1
            checked.add((t, r, c))
            missing = [m for m in ms if m not in used]
            if missing:
                issues.append(Issue(t, f"{get_column_letter(c)}{r}",
                                    f"{g.col_labels.get(c)} · {g.row_labels.get(r)}",
                                    f"{len(used)} sayfayı topluyor, eksik: {', '.join(missing)}",
                                    f"{len(ms)} sayfanın toplamı ({ms[0]}…{ms[-1]})"))
        if cnt:
            rules.append(Rule(f"{t} sayfası", f"{_dim_name(ms)} sayfalarının toplamı", cnt,
                              f"{t} · {cnt} hücre"))

    _check_siblings(grids, groups, totals, sheet_cells, d, precedents, issues, checked)
    similar, covered, related = similar_sheets.compare(scans, sheet_cells, _writable(scans, sheet_cells, precedents))
    compared = _add_scan_results(scans, sheet_cells, set(grids), {*member_of, *totals, *related}, checked | covered,
                                 rules, issues)
    _add_added_numbers(wb, scans, sheet_cells, issues)
    _add_similar(similar, sheet_cells, issues)

    return {
        "unmapped": unmapped, "compared": compared,
        "file": path, "sheets": len(wb.worksheets), "formulas": total_formulas,
        "grids": grids, "flats": flats, "other": other, "groups": groups, "totals": totals,
        "rules": rules, "issues": issues, "models": models,
    }


MAX_SCAN_RULES = 12        # tablo modeli olmayan sayfa başına gösterilecek kural


def _add_scan_results(scans, sheet_cells, grid_names, in_group, checked, rules, issues) -> int:
    """Formül taramasının bulgularını ekler; karşılaştırılabilen formül sayısını döndürür."""
    known = {(i.sheet, i.cell) for i in issues}
    # aynı düzendeki sayfalarda asıl denetim sayfalar arasıdır: tek bir aynı komşu yeterli sayılmaz
    compared = len(checked | {(name, r, c) for name, s in scans.items()
                              for r, c in (s.verified if name in in_group else s.compared)})
    for name, s in scans.items():
        if not s.formulas:
            continue
        labels = formula_scan.Labels(sheet_cells[name])
        for f in s.findings:
            r, c = f.cells[0]
            cell = f"{get_column_letter(c)}{r}"
            if (name, cell) in known:
                continue
            context = labels.context(r, c) or name
            if f.kind == "ref":
                more = f" (aynı hata {len(f.cells)} hücrede)" if len(f.cells) > 1 else ""
                issues.append(Issue(name, cell, context, f"#REF! hatası: silinmiş bir hücreye bakıyor{more}",
                                    "geçerli bir hücre adresi"))
                continue
            er, ec = f.expected_at
            expected = _readable(formula_scan.formula_text(sheet_cells[name][(er, ec)]), er, ec, labels)
            if f.kind == "sabit":
                found = f"elle yazılmış rakam: {_number(f.value)}"
            else:
                found = "farklı formül: " + formula_scan.formula_text(f.value)[:200]
            issues.append(Issue(name, cell, context, found,
                                f"{expected[:200]} (iki yanındaki {f.support} hücre böyle)"))
        if name in grid_names:
            continue
        for _, ps in [g for g in s.groups if len(g[1]) >= 3][:MAX_SCAN_RULES]:
            r, c = ps[0]
            rows, cols = {p[0] for p in ps}, {p[1] for p in ps}
            label = (labels.col(r, c) if len(cols) == 1 else labels.row(r, c)) or f"{get_column_letter(c)}{r}"
            rules.append(Rule(label, _readable(formula_scan.formula_text(sheet_cells[name][(r, c)]), r, c, labels)[:200],
                              len(ps), f"{name} · {len(rows)} satır × {len(cols)} sütun"))
    return compared


def _add_added_numbers(wb, scans, sheet_cells, issues) -> None:
    known = {(i.sheet, i.cell) for i in issues}
    for name, s in scans.items():
        ws, cells = wb[name], sheet_cells[name]

        def is_date(p):
            return isinstance(cells.get(p), (date, time)) or p in cells and is_date_format(ws.cell(*p).number_format)

        labels = None
        for (r, c), numbers in formula_scan.find_added_numbers(s, is_date):
            cell = f"{get_column_letter(c)}{r}"
            if (name, cell) in known:
                continue
            labels = labels or formula_scan.Labels(cells)
            text = formula_scan.formula_text(cells[(r, c)]).lstrip("=")[:200]
            issues.append(Issue(name, cell, labels.context(r, c) or name,
                                f"formülün içine elle eklenmiş rakam: {' ve '.join(map(_number, numbers))} ({text})",
                                "rakam ayrı bir hücrede dursun, formül o hücreye baksın", (r, c)))


MIN_GROUP = 3              # özet satır + açma, iki uyarıyı tek tek okumaktan kısa değildir
MAX_STEP = 2               # araya tek hücre girebilir (ara toplam, boş satır); boş satır + başlık iki ayrı tablodur


def _group_issues(issues) -> list[dict]:
    """Aynı sayfada aynı satır ya da sütunda yan yana duran "elle eklenmiş rakam" uyarılarını özetler.

    Hücre kayıtlarına dokunmaz; her grup, issues içindeki sıra numaralarını taşır.
    """
    left = {(i.sheet, *i.at): n for n, i in enumerate(issues) if i.at}
    groups = []
    for start in list(left):
        if start not in left:
            continue
        todo, members = [start], [left.pop(start)]
        while todo:
            sheet, r, c = todo.pop()
            for step in range(-MAX_STEP, MAX_STEP + 1):
                for q in ((sheet, r + step, c), (sheet, r, c + step)):
                    if q in left:
                        members.append(left.pop(q))
                        todo.append(q)
        if len(members) < MIN_GROUP:
            continue
        rows, cols = zip(*(issues[n].at for n in members))
        groups.append({
            "sheet": start[0],
            "range": f"{get_column_letter(min(cols))}{min(rows)}:{get_column_letter(max(cols))}{max(rows)}",
            "title": f"{len(members)} formülün içine elle rakam eklenmiş",
            "issues": sorted(members),
        })
    return groups


def _writable(scans, sheet_cells, precedents):
    """similar_sheets.compare için: örnek sayfadaki formül öbür sayfanın aynı hücresine de yazılabilir mi?"""
    index = precedents.index
    entries = defaultdict(set)                     # sayfa -> başka sayfaların onda baktığı alanlar
    for name, scan in scans.items():
        here = index[name.casefold()]
        for _, refs in scan.parsed.values():
            for x in refs:
                if x.sheets:
                    ends = [index[s.casefold()] for s in x.sheets if s.casefold() in index]
                    for j in range(min(ends), max(ends) + 1) if ends else ():
                        if j != here:
                            entries[j].add((*x.a, *(x.b or x.a)))

    exposed = {}

    def read_from_outside(sheet) -> set:
        """Başka bir sayfadan, sayfa içindeki formüller üzerinden de olsa, okunan formüller."""
        if sheet not in exposed:
            j, out, skip = index[sheet.casefold()], set(), defaultdict(dict)
            todo = list(entries[j])
            while todo:
                for _, r, c in precedents._new_formulas((j, *todo.pop()), skip):
                    out.add((r, c))
                    todo += [(*x.a, *(x.b or x.a)) for x in scans[sheet].parsed[(r, c)][1] if not x.sheets]
            exposed[sheet] = out
        return exposed[sheet]

    def check(peer, sheet, p, same) -> bool:
        refs = scans[peer].parsed[p][1]
        if not _any_filled(refs, sheet_cells[sheet]):
            return False
        # aynı formül zaten oradaysa yeni döngü ancak başka sayfa üzerinden geri gelerek oluşur
        if same and (all(not x.sheets for x in refs) or p not in read_from_outside(sheet)):
            return True
        text = formula_scan.formula_text(sheet_cells[peer][p])
        return not precedents.is_source(text, sheet, *p, (text, peer, *p))

    return check


def _add_similar(deviations, sheet_cells, issues) -> None:
    known = {(i.sheet, i.cell) for i in issues}
    labels = {}
    for x in deviations:
        r, c = x.cell
        cell, cells = f"{get_column_letter(c)}{r}", sheet_cells[x.sheet]
        if (x.sheet, cell) in known:
            continue
        if x.sheet not in labels:
            labels[x.sheet] = formula_scan.Labels(cells)
        own = formula_scan.formula_text(cells[x.cell])
        found = "farklı formül: " + own[:200] if own else f"elle yazılmış rakam: {_number(cells[x.cell])}"
        text = formula_scan.formula_text(sheet_cells[x.peer][x.cell]).lstrip("=")[:200]
        if x.support == 1:                         # iki sayfa: hangisinin yanlış olduğu bilinemez
            here = own.lstrip("=")[:200] if own else _number(cells[x.cell])
            found = f"{x.peer} ve {x.sheet} sayfaları bu hücrede farklı: burada {here}, {x.peer} sayfasında {text}"
            expected = "iki sayfada aynı hesap; hangisinin doğru olduğu dosyadan anlaşılmıyor, kontrol edin"
        elif x.certain:
            expected = f"{text} ({x.support} benzer sayfada bu hücre böyle)"
        else:
            expected = (f"bu hücrede formül olması; {x.support} benzer sayfada öyle. Örnek, {x.peer} sayfasında: {text}. "
                        "Oradaki adresler bu sayfa için farklı olabilir, kontrol edin")
        issues.append(Issue(x.sheet, cell, labels[x.sheet].context(r, c) or x.sheet, found, expected))


def _number(v) -> str:
    text = f"{v:,.0f}" if float(v).is_integer() else f"{v:,.4f}".rstrip("0")
    return text.replace(",", "X").replace(".", ",").replace("X", ".")


def _readable(text, row, col, labels) -> str:
    """Formülü, tablo modeli olmadan, en yakın etiketlerle okunur yazar; ad belirsizse adres kalır."""
    _, refs, tpl = parse_formula(text, row, col)
    names = []
    for ref in refs:
        address = f"{get_column_letter(ref.a[1])}{ref.a[0]}"
        if ref.b:
            address += f":{get_column_letter(ref.b[1])}{ref.b[0]}"
        name = None
        if not ref.sheets and not ref.b:
            name = labels.col(*ref.a) if ref.a[0] == row else labels.row(*ref.a) if ref.a[1] == col else None
        names.append((":".join(ref.sheets) + "!" if ref.sheets else "") + (name or address))
    if len({n for n in names}) < len({r.key for r in refs}):     # aynı ad iki hücreye düştü: adres yaz
        return text.lstrip("=")
    return re.sub(r"\x00(\d+)\x00", lambda m: names[int(m.group(1))], tpl).lstrip("=").strip()


# --------------------------------------------------------------------------- JSON (arayüz için)

def to_dict(a) -> dict:
    models = []
    grid_index = 0
    for m in a["models"]:
        if "report" in m:
            models.append({"kind": "report", "name": m["unit"], "sources": m["report"]})
        else:
            models.append({"kind": "grid", "name": m["unit"], "index": grid_index,
                           "dimensions": [{"name": n, "members": ms} for n, ms in m["dims"]],
                           "inputs": m["inputs"], "formulas": m["formulas"],
                           "auto_totals": m["auto"], "total_sheets": m["totals"]})
            grid_index += 1
    for f in a["flats"].values():
        models.append({"kind": "table", "name": f.name, "rows": f.nrows,
                       "dimensions": f.dims, "measures": f.measures})
    return {
        "sheets": a["sheets"],
        "formulas": a["formulas"],
        "models": models,
        "text_sheets": a["other"],
        "unmapped_sheets": a["unmapped"],
        "compared": a["compared"],
        "rules": [{"name": r.name, "expr": r.expr, "count": r.count, "where": r.where} for r in a["rules"]],
        "issues": [{"sheet": i.sheet, "cell": i.cell, "context": i.context,
                    "found": i.found, "expected": i.expected} for i in a["issues"]],
        "issue_groups": _group_issues(a["issues"]),
    }


# --------------------------------------------------------------------------- rapor

def coverage_text(formulas: int, compared: int) -> str:
    if not formulas:
        return "Bu dosyada formül yok."
    text = f"{formulas} formülün {compared} tanesi benzerleriyle karşılaştırıldı."
    if compared < formulas:
        text += f" {formulas - compared} formülün benzeri yok; bunları gözle kontrol edin."
    return text


def report(a) -> str:
    L = []
    w = L.append
    w(f"# Untangle Data: {a['file'].split('/')[-1]}\n")
    nrules = len(a["rules"])
    w(f"**{a['sheets']} sayfa, {a['formulas']} formül → {nrules} kural.** "
      f"**{len(a['issues'])} şüpheli hücre.**\n")

    w("## Bu dosya aslında ne?\n")
    for m in a["models"]:
        if "report" in m:
            src = " ve ".join(m["report"]) or "aynı sayfa"
            w(f"**{m['unit']}** bir rapor: elle girilmiş rakam yok, her şey {src} sayfalarından hesaplanıyor. "
              f"HyperSheet'te bu, bir pivot görünümü ve birkaç adlı formül olur.\n")
            continue
        w(f"**{m['unit']}** tek bir tablo olabilir:")
        for name, members in m["dims"]:
            w(f"- Boyut **{name}**: {', '.join(members)}")
        if m["inputs"]:
            w(f"- Elle girilen ölçüler: {', '.join(m['inputs'])}")
        if m["formulas"]:
            w(f"- Hesaplanan ölçüler: {', '.join(m['formulas'])}")
        if m["auto"]:
            w(f"- {', '.join(m['auto'])}: HyperSheet toplamları kendisi hesaplar, formül gerekmez.")
        if m["totals"]:
            w(f"- {', '.join(m['totals'])} sayfası: Ay boyutunun toplamı, HyperSheet kendisi hesaplar.")
        w("")
    for f in a["flats"].values():
        w(f"**{f.name}** zaten düzgün bir tablo: {f.nrows} satır. "
          f"Boyutlar: {', '.join(f.dims)}. Ölçüler: {', '.join(f.measures)}.\n")
    if a["other"]:
        w(f"Hesap içermeyen sayfalar: {', '.join(a['other'])}.\n")

    if a["unmapped"]:
        w(f"Tablo yapısı çıkarılamayan sayfalar (formülleri yine de incelendi): {', '.join(a['unmapped'])}.\n")
    w(coverage_text(a["formulas"], a["compared"]) + "\n")

    w("## Formüller, okunur halde\n")
    w("| Kural | Ne hesaplıyor | Kaç hücre | Nerede |")
    w("|---|---|---|---|")
    for r in a["rules"]:
        w(f"| **{r.name}** | `{r.expr}` | {r.count} | {r.where} |")
    w("")

    w("## Kalıbı bozan hücreler\n")
    if not a["issues"]:
        w("Karşılaştırılabilen formüllerde bulunamadı.")
    groups = _group_issues(a["issues"])
    summary = {g["issues"][0]: g for g in groups}          # özet, ilk hücresinin yerinde durur
    grouped = {n for g in groups for n in g["issues"]}
    for n, i in enumerate(a["issues"]):
        if n in summary:
            g = summary[n]
            w(f"- **{g['sheet']}!{g['range']}**: {g['title']}. Beklenen: {i.expected}.")
            for m in g["issues"]:
                x = a["issues"][m]
                w(f"  - **{x.sheet}!{x.cell}** ({x.context}): {x.found}.")
        elif n not in grouped:
            w(f"- **{i.sheet}!{i.cell}** ({i.context}): {i.found}. Beklenen: {i.expected}.")
    return "\n".join(L)


if __name__ == "__main__":
    print(report(analyze(sys.argv[1])))
