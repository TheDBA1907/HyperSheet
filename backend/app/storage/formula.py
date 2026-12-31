"""Adlandirilmis formuller (Lotus Improv tarzi).

Bir formul, bir boyutun elemanidir ve ayni boyuttaki diger elemanlara
isimleriyle basvurur:

    Kâr        = Gelir - Gider
    Kâr Marjı  = Kâr / Gelir
    Fark       = Gerçekleşen - Bütçe

Dil: sayilar (1.5 ya da 1,5), + - * /, parantez, eleman adlari.
Ad bir islem isareti ya da parantez iceriyorsa [Köşeli Parantez] icine yazilir.
Bastaki "=" istege baglidir.

Piyasa verisi de adiyla kullanilabilir (Market Data sayfasindaki kodlar):

    Gelir USD  = Gelir / USDTRY
    Altın (gr) = Tutar / GOLDGRAMTRY

Ayni adda bir eleman varsa eleman onceliklidir. Piyasa degeri, kaynagin en
son degeridir (tarihe gore degil); veri gelmezse sonuc "veri yok" olur.

Olculer donemler arasi karsilastirilabilir (Compare dugmesi bunlari yazar). Donem, verinin
Yil ve Ay boyutlarindan okunur (hyperfile.py, _comparison):

    PY(Gelir)   gecen yilin ayni donemi     YOY(Gelir)  gecen yila gore degisim orani
    PM(Gelir)   onceki ay                   MOM(Gelir)  onceki aya gore degisim orani
    YTD(Gelir)  yil basindan bu aya kadar

Tutarlar dolara cevrilebilir (+ USD dugmesi yazar). Her ay kendi ayinin ortalama TCMB kuruyla
cevrilir, toplamlar cevrilmis aylarin toplamidir (hyperfile.py, _usd_join):

    USD(Gelir)

Formul, eleman id'leri uzerinden saklanir (tokens); boylece eleman yeniden
adlandirilinca formul bozulmaz, metni yeni adla gosterilir.
"""

from __future__ import annotations

import re
from typing import Callable

_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
_OPS = "+-*/"
_NEEDS_BRACKETS = re.compile(r"[+\-*/()\[\]=]|^\d")


class FormulaError(Exception):
    pass


# ----------------------------------------------------------------------
# Metin <-> token
# ----------------------------------------------------------------------

_WORD = re.compile(r"[A-Za-z0-9_]+")
COMPARISONS = ("PY", "YOY", "PM", "MOM", "YTD")
USD = "USD"
_FUNCTION = re.compile(rf"({'|'.join((*COMPARISONS, USD))})\s*\(", re.IGNORECASE)


def tokenize(text: str, names: dict[str, int], market: set[str] | frozenset[str] = frozenset()) -> list:
    """Metni token listesine cevirir. names: kucuk harfli ad -> eleman id.
    market: kullanilabilir piyasa kodlari (buyuk harf), ornek USDTRY.

    Tokenlar JSON'a yazilabilir: ["num", 1.5], ["ref", 12], ["mkt", "USDTRY"], ["fn", "PY"], ["op", "+"], ["(", ""], [")", ""]
    """
    s = text.strip()
    if s.startswith("="):
        s = s[1:]
    if not s.strip():
        raise FormulaError("Formül boş olamaz")
    by_length = sorted(names.items(), key=lambda kv: -len(kv[0]))
    tokens, i = [], 0
    while i < len(s):
        ch = s[i]
        if ch.isspace():
            i += 1
            continue
        if ch in _OPS:
            tokens.append(["op", ch])
            i += 1
            continue
        if ch in "()":
            tokens.append([ch, ""])
            i += 1
            continue
        if ch == "[":
            end = s.find("]", i)
            if end < 0:
                raise FormulaError("Kapanmayan köşeli parantez")
            name = s[i + 1:end].strip()
            mid = names.get(name.lower())
            if mid is not None:
                tokens.append(["ref", mid])
            elif name.upper() in market:
                tokens.append(["mkt", name.upper()])
            else:
                raise FormulaError(f"Bilinmeyen ad: {name}")
            i = end + 1
            continue
        m = _NUMBER.match(s, i)
        if m:
            tokens.append(["num", float(m.group(0).replace(",", "."))])
            i = m.end()
            continue
        # En uzun eslesen eleman adi (kelime sinirinda biten)
        rest = s[i:].lower()
        fn = _FUNCTION.match(s, i)
        if fn and not any("(" in name and rest.startswith(name) for name in names):
            tokens.append(["fn", fn.group(1).upper()])
            i = fn.end() - 1
            continue
        for name, mid in by_length:
            if rest.startswith(name):
                after = s[i + len(name):i + len(name) + 1]
                if not after or not (after.isalnum() or after == "_"):
                    tokens.append(["ref", mid])
                    i += len(name)
                    break
        else:
            code = _WORD.match(s, i)
            if code and code.group(0).upper() in market:
                tokens.append(["mkt", code.group(0).upper()])
                i = code.end()
                continue
            word = re.match(r"[^\s+\-*/()\[\]]+(?:\s+[^\s+\-*/()\[\]]+)*", s[i:])
            raise FormulaError(f"Bilinmeyen ad: {word.group(0).strip() if word else s[i:]}")
    parse(tokens)  # sozdizimi kontrolu
    return tokens


def render(tokens: list, name_of: Callable[[int], str]) -> str:
    """Tokenlari okunur metne cevirir: 'Gelir - Gider'."""
    out = []
    for n, (kind, value) in enumerate(tokens):
        if kind == "ref":
            name = name_of(value)
            out.append(f"[{name}]" if _NEEDS_BRACKETS.search(name) else name)
        elif kind in ("mkt", "fn"):
            out.append(value)
        elif kind == "(" and out and tokens[n - 1][0] == "fn":
            out[-1] += "("
        elif kind == "num":
            out.append(f"{value:g}".replace(".", ","))
        elif kind == "op":
            out.append(value)
        else:
            out.append(kind)
    text = " ".join(out)
    return text.replace("( ", "(").replace(" )", ")")


def references(tokens: list) -> set[int]:
    return {value for kind, value in tokens if kind == "ref"}


def compared(tokens: list) -> set[int]:
    """Members inside PY( ), YOY( ) ..."""
    return {tokens[i + 2][1] for i, (kind, fn) in enumerate(tokens) if kind == "fn" and fn != USD}


def converted(tokens: list) -> set[int]:
    """Members inside USD( )"""
    return {tokens[i + 2][1] for i, (kind, fn) in enumerate(tokens) if kind == "fn" and fn == USD}


def is_amount(node, formula_of: Callable[[int], object]) -> bool:
    """Can it be converted to another currency? Amounts added, subtracted, or multiplied / divided by a
    plain number. A ratio (margin, unit price) cannot: its parts would be converted one by one.
    formula_of: member id -> its parsed formula, None for a measure with numbers of its own."""
    def kind(node):
        if node[0] == "num":
            return "number"
        if node[0] == "ref":
            inner = formula_of(node[1])
            return "amount" if inner is None else kind(inner)
        if node[0] == "neg":
            return kind(node[1])
        if node[0] != "bin":
            return None                                     # a market value, a comparison, USD( ) itself
        left, right = kind(node[2]), kind(node[3])
        if node[1] in "+-":
            return left if left == right else None
        if node[1] == "*" and left == "number":
            return right
        return left if right == "number" else None

    return kind(node) == "amount"


def market_codes(tokens: list) -> set[str]:
    return {value for kind, value in tokens if kind == "mkt"}


# ----------------------------------------------------------------------
# Ayristirma (recursive descent) -> AST
# ----------------------------------------------------------------------

def parse(tokens: list):
    pos = 0

    def peek():
        return tokens[pos] if pos < len(tokens) else None

    def take():
        nonlocal pos
        tok = tokens[pos]
        pos += 1
        return tok

    def expr():
        node = term()
        while peek() and peek()[0] == "op" and peek()[1] in "+-":
            op = take()[1]
            node = ("bin", op, node, term())
        return node

    def term():
        node = unary()
        while peek() and peek()[0] == "op" and peek()[1] in "*/":
            op = take()[1]
            node = ("bin", op, node, unary())
        return node

    def unary():
        tok = peek()
        if tok and tok[0] == "op" and tok[1] in "+-":
            take()
            inner = unary()
            return ("neg", inner) if tok[1] == "-" else inner
        return atom()

    def atom():
        tok = peek()
        if tok is None:
            raise FormulaError("Formül eksik bitiyor")
        if tok[0] == "num":
            take()
            return ("num", tok[1])
        if tok[0] == "ref":
            take()
            return ("ref", tok[1])
        if tok[0] == "mkt":
            take()
            return ("mkt", tok[1])
        if tok[0] == "fn":
            inner = tokens[pos + 1:pos + 4]
            if [t[0] for t in inner] != ["(", "ref", ")"]:
                raise FormulaError(f"{tok[1]}( ) içine tek bir ölçü adı yazılır, örnek: {tok[1]}(Gelir)")
            for _ in range(4):
                take()
            return ("cmp", tok[1], inner[1][1])
        if tok[0] == "(":
            take()
            node = expr()
            if not peek() or peek()[0] != ")":
                raise FormulaError("Kapanmayan parantez")
            take()
            return node
        raise FormulaError("Formülde beklenmeyen işaret: " + (tok[1] or tok[0]))

    node = expr()
    if pos != len(tokens):
        tok = tokens[pos]
        if tok[0] in ("ref", "num", "mkt", "fn"):
            raise FormulaError("Formülde beklenmeyen ifade: iki değer arasında + - * / eksik olabilir")
        raise FormulaError("Formülde beklenmeyen işaret: " + (tok[1] or tok[0]))
    return node


# ----------------------------------------------------------------------
# Hesaplama
# ----------------------------------------------------------------------

def evaluate(
    node,
    value_of: Callable[[int], float | None],
    market_of: Callable[[str], float | None] | None = None,
    compare_of: Callable[[str, int], float | None] | None = None,
) -> float | None:
    """None = veri yok. market_of: piyasa kodu -> son deger (yoksa None).
    compare_of: ("PY", olcu) -> karsilastirma degeri.

    - Toplama/cikarmada eksik taraf 0 sayilir; iki taraf da yoksa sonuc yok.
    - Carpma/bolmede eksik taraf varsa sonuc yok.
    - Sifira bolme: sonuc yok.
    """
    kind = node[0]
    if kind == "num":
        return node[1]
    if kind == "ref":
        return value_of(node[1])
    if kind == "mkt":
        return market_of(node[1]) if market_of else None
    if kind == "cmp":
        return compare_of(node[1], node[2]) if compare_of else None
    if kind == "neg":
        v = evaluate(node[1], value_of, market_of, compare_of)
        return None if v is None else -v
    _, op, left, right = node
    a = evaluate(left, value_of, market_of, compare_of)
    b = evaluate(right, value_of, market_of, compare_of)
    if op in "+-":
        if a is None and b is None:
            return None
        a = a or 0.0
        b = b or 0.0
        return a + b if op == "+" else a - b
    if a is None or b is None:
        return None
    if op == "*":
        return a * b
    if b == 0:
        return None
    return a / b
