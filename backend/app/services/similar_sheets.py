"""Benzer sayfalar: formülleri aynı yerlerde aynı işi yapan sayfaları bulur ve birbiriyle karşılaştırır.

Tablo modeline ve etiketlere bakmaz; başlıkta ay/tarih farkı, solda metin yerine sayı, sona eklenmiş
satırlar engel olmaz. Benzerlik ölçüsü formüllerin kendisidir:

  * aynı konumda aynı formül ($ farkı önemsiz) ortak sayılır; başka sayfaya giden adres sayfadan sayfaya
    değişebildiği için (Veri!A24, Veri!A44) yalnızca "başka sayfa" olarak karşılaştırılır,
  * ortak formüller iki sayfadaki bütün formül konumlarının en az SIMILAR kadarıysa sayfalar benzerdir.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass

from app.services import formula_scan

SIMILAR = 0.6              # ortak formül / iki sayfadaki bütün formül konumları
MIN_COMMON = 10            # bundan az ortak formülle benzerlik rastlantı olabilir
MIN_KINDS = 5              # ortak formüller en az bu kadar farklı olmalı (yalnız =Veri!A1 dizisi benzerlik değildir)
AGREE = 0.9                # benzer sayfaların en az bu kadarı aynı formülü taşımalı
ONLY_ONE = 0.75, 20        # tek benzer sayfa tanıksa gereken benzerlik ve ortak formül
_CROSS = "@"


@dataclass
class Deviation:
    sheet: str
    cell: tuple[int, int]
    peer: str                       # beklenen formülün örnek alındığı sayfa
    support: int                    # aynı formülü taşıyan benzer sayfa sayısı


def _keys(scan) -> dict:
    norm = {}
    out = {}
    for p, (tpl, refs) in scan.parsed.items():
        if tpl not in norm:
            norm[tpl] = formula_scan._norm(tpl)
        out[p] = (norm[tpl], tuple(_CROSS if x.sheets else (x.a, x.b) for x in refs))
    return out


def _peers(keys) -> dict:
    """Sayfa -> {benzer sayfa: tek başına kanıt sayılacak kadar benzer mi}"""
    names = [n for n in keys if len(keys[n]) >= MIN_COMMON]
    peers = defaultdict(dict)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            small, big = sorted((keys[a], keys[b]), key=len)
            if len(small) < SIMILAR * len(big):
                continue
            both = small.keys() & big.keys()
            total = len(small) + len(big) - len(both)
            if len(both) < max(MIN_COMMON, SIMILAR * total):
                continue
            common = [small[p] for p in both if small[p] == big[p]]
            if len(common) < max(MIN_COMMON, SIMILAR * total) or len(set(common)) < MIN_KINDS:
                continue
            strong = len(common) >= ONLY_ONE[0] * total and len(common) >= ONLY_ONE[1]
            peers[a][b] = peers[b][a] = strong
    return peers


def _chained(sheet, p, agreeing, scans, family) -> bool:
    """Formül benzer sayfaların birine bakıyor ve her sayfada başkasına (Şubat -> Ocak): devir zinciri."""
    targets = {tuple(x.sheets for x in scans[o].parsed[p][1] if x.sheets) for o in agreeing}
    return len(targets) > 1 and any(s in family for t in targets for names in t for s in names)


def _in_block(p, differs) -> bool:
    """Hücre, differs koşulunu sağlayan STRUCTURAL ya da daha uzun bitişik bir parçanın içinde mi? (bilinçli düzen)"""
    for dr, dc in ((1, 0), (0, 1)):
        n = 1
        for sign in (-1, 1):
            q = (p[0] + sign * dr, p[1] + sign * dc)
            while differs(q):
                n, q = n + 1, (q[0] + sign * dr, q[1] + sign * dc)
        if n >= formula_scan.STRUCTURAL:
            return True
    return False


def _around(p):
    r, c = p
    return (r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)


def _beside(p, scan, key) -> bool:
    """Bitişik hücrelerden birinde bu göreli formül var mı?"""
    return any(scan.keys.get(q) == key for q in _around(p))


def _filled_by_hand(p, scan, peer) -> bool:
    """Benzer sayfada aynı formülün sürdüğü bitişik hücrelerin hiçbiri burada formül değil: burası girdi alanı."""
    same = [q for q in _around(p) if peer.keys.get(q) == peer.keys[p]]
    return bool(same) and not any(q in scan.keys for q in same)


def _other_length(p, scan, cells, peer_cells) -> bool:
    """Tablo bu sayfada uzun ya da kısa: formül komşusunun devamı ya da burada biten tablonun son satırı."""
    r, c = p
    return (any(q not in cells and q in peer_cells for q in ((r + 1, c), (r, c + 1)))
            or _beside(p, scan, scan.keys[p]))


def _by_place(peers, keys, sheet_cells):
    """(konum, formül) -> onu taşıyan sayfalar; konum -> formül ya da 0 olmayan rakam taşıyan sayfalar"""
    holders, filled = defaultdict(set), defaultdict(set)
    for name in peers:
        for p, key in keys[name].items():
            holders[(p, key)].add(name)
            filled[p].add(name)
    for name in peers:
        for p, v in sheet_cells[name].items():
            if p in filled and v != 0 and formula_scan._num(v):
                filled[p].add(name)
    return holders, filled


def compare(scans, sheet_cells):
    """(sapmalar, bir beklentiyle karşılaştırılan (sayfa, satır, sütun) formülleri)"""
    keys = {name: _keys(s) for name, s in scans.items() if s.formulas >= MIN_COMMON}
    peers = _peers(keys)
    holders, filled = _by_place(peers, keys, sheet_cells)
    deviations, checked = [], set()
    for name, near in peers.items():
        cells, own = sheet_cells[name], keys[name]
        deviating = {}
        formula_places = set().union(*(keys[o] for o in near))
        for p in formula_places:
            if p in own:                                        # sık durum: benzer sayfaların hepsi aynı
                same = holders[(p, own[p])] & near.keys()
                if len(same) > 1 and own[p][1] and len(same) == len(filled[p] & near.keys()):
                    checked.add((name, *p))
                    continue
            value = cells.get(p)
            number = formula_scan._num(value)
            if not number and p not in own:
                continue                                        # boş ya da metin
            seen = {o: keys[o].get(p) for o in near             # 0 boş yer tutucudur, oy vermez
                    if p in keys[o] or formula_scan._num(sheet_cells[o].get(p)) and sheet_cells[o][p] != 0}
            key, n = Counter(seen.values()).most_common(1)[0] if seen else (None, 0)
            if key is None or not key[1]:
                continue                                        # girdi ya da hücreye bakmayan formül
            if n < len(seen):                                   # formülün baktığı kaynak sayfa oy vermez
                first = next(o for o, k in seen.items() if k == key)
                sources = {s for x in scans[first].parsed[p][1] for s in x.sheets or ()}
                if n < AGREE * sum(k == key or o not in sources for o, k in seen.items()):
                    continue
            if n == 1:
                only = next(iter(seen))
                if len(seen) > 1 or not near[only] or any(sheet_cells[o].get(p) == 0 for o in near):
                    continue
                # iki formülden hangisinin yanlış olduğu ancak sayfadaki komşusu da tanıksa bilinir
                if not number and own[p] != key and not _beside(p, scans[name], scans[only].keys[p]):
                    continue
            if own.get(p) == key:
                checked.add((name, *p))
                continue
            deviating[p] = [o for o, k in seen.items() if k == key]
        family = {name, *near}

        def differs(q):
            return q in deviating or q in formula_places and formula_scan._num(cells.get(q))

        for p, agreeing in sorted(deviating.items()):
            if cells[p] == 0 or _in_block(p, differs) or _chained(name, p, agreeing, scans, family):
                continue
            if p not in own and _filled_by_hand(p, scans[name], scans[agreeing[0]]):
                continue
            if p in own and _other_length(p, scans[name], cells, sheet_cells[agreeing[0]]):
                continue
            deviations.append(Deviation(name, p, agreeing[0], len(agreeing)))
    return deviations, checked
