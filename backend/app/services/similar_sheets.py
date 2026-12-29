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
MAX_SHIFT = 10             # araya giren ya da silinen satır/sütunun kaydırdığı formül bu uzaklığa kadar aranır
_CROSS = "@"


@dataclass
class Deviation:
    sheet: str
    cell: tuple[int, int]
    peer: str                       # beklenen formülün örnek alındığı sayfa
    support: int                    # aynı formülü taşıyan benzer sayfa sayısı
    certain: bool                   # örnekteki adresler bu sayfa için de geçerli mi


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
    numbers, kinds = {}, []                        # (konum, formül) -> sıra no; sıra no -> formül
    formulas = {}
    for n in names:
        formulas[n] = ids = set()
        for item in keys[n].items():
            if item not in numbers:
                numbers[item] = len(kinds)
                kinds.append(item[1])
            ids.add(numbers[item])
    peers = defaultdict(dict)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            small, big = sorted((len(formulas[a]), len(formulas[b])))
            if small < SIMILAR * big:
                continue
            common = formulas[a] & formulas[b]
            if len(common) < max(MIN_COMMON, SIMILAR * big):
                continue
            total = small + big - len(keys[a].keys() & keys[b].keys())
            if len(common) < SIMILAR * total or not _varied(common, kinds):
                continue
            strong = len(common) >= ONLY_ONE[0] * total and len(common) >= ONLY_ONE[1]
            peers[a][b] = peers[b][a] = strong
    return peers


def _varied(common, kinds) -> bool:
    seen = set()
    for i in common:
        seen.add(kinds[i])
        if len(seen) >= MIN_KINDS:
            return True
    return False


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


def _continues(p, key, own, scan, peer) -> bool:
    """Örnek sayfadaki formül bu sayfada da bitişik bir hücrede sürüyor mu? (başka sayfaya giden adres serbest)"""
    def relative(s, q):
        return [x.sheets is None and x.key for x in s.parsed[q][1]]

    near = [q for q in _around(p) if q in own and own[q][0] == key[0]]
    if not near:
        return False
    wanted = relative(peer, p)
    return any(relative(scan, q) == wanted for q in near)


def _same_surroundings(p, own, peer) -> bool:
    """İki adım ötesine kadar bütün formüller iki sayfada aynı mı (en az biri var ve hiçbiri farklı değil)?"""
    r, c = p
    found = False
    for q in ((rr, cc) for rr in range(r - 2, r + 3) for cc in range(c - 2, c + 3)):
        a, b = own.get(q), peer.get(q)
        if q == p or a is b is None:
            continue
        if a != b:
            return False
        found = True
    return found


def _input_moved(p, cells, peer, peer_cells) -> bool:
    """Beklenen formülün baktığı bir hücre burada boş, örnek sayfada dolu: araya boş satır girmiş olabilir."""
    return any(not x.sheets and x.b is None and x.a not in cells and x.a in peer_cells for x in peer.parsed[p][1])


class _RowLabels:
    """Hücrenin solundaki en yakın metin (sayı ve boş hücre etiket sayılmaz)."""

    def __init__(self, cells):
        self.rows = defaultdict(list)
        for (r, c), v in cells.items():
            if isinstance(v, str) and formula_scan.formula_text(v) is None and any(ch.isalpha() for ch in v):
                self.rows[r].append((c, " ".join(v.split()).casefold()))
        for texts in self.rows.values():
            texts.sort()

    def of(self, p):
        texts = self.rows.get(p[0], ())
        return next((text for c, text in reversed(texts) if c < p[1]), None)


def _totals_own_line(p, scan) -> bool:
    """Formül kendi satırının ya da sütununun bir parçasını mı topluyor (ara toplam)?"""
    r, c = p
    return any(not x.sheets and x.b and (x.a[1] == x.b[1] == c or x.a[0] == x.b[0] == r) for x in scan.parsed[p][1])


class _Family:
    """Birbirine benzeyen sayfalar kümesi: her konumda hangi sayfada ne var (küme başına bir kez sayılır)."""

    def __init__(self, sheets, scans, keys, sheet_cells):
        self.sheets, self.scans, self.keys, self.cells = sheets, scans, keys, sheet_cells
        self.names = [n for n in keys if n in sheets]              # dosyadaki sıra
        self.votes = defaultdict(lambda: defaultdict(list))        # konum -> {formül / None (rakam): sayfalar}
        self.zeros = defaultdict(set)                              # konum -> 0 yazılı sayfalar (oy vermez)
        for n in self.names:
            for p, key in keys[n].items():
                self.votes[p][key].append(n)
        for n in self.names:
            for p, v in sheet_cells[n].items():
                if p in self.votes and formula_scan._num(v):
                    if v == 0:
                        self.zeros[p].add(n)
                    else:
                        self.votes[p][None].append(n)
        self.targets = {}
        self.labels = {n: _RowLabels(sheet_cells[n]) for n in self.names}
        shapes = defaultdict(Counter)                              # konum -> {formül biçimi: sayfa sayısı}
        for n in self.names:
            for p, key in keys[n].items():
                shapes[p][key[0]] += 1
        others = len(self.names) - 1
        self.usual = {(p, k) for p, ks in shapes.items() for k, n in ks.items() if 2 * n >= others}
        self.odd = {n: [(p, key[0]) for p, key in keys[n].items() if 2 * (shapes[p][key[0]] - 1) < others]
                    for n in self.names}
        self.shifts = {}
        self.linked = any(s in sheets for n in self.names for _, refs in scans[n].parsed.values()
                          for x in refs if x.sheets for s in x.sheets)     # üyeler birbirine bakıyor mu

    def formula_elsewhere(self, p, sheet) -> bool:
        """Başka bir sayfada burada formül var mı? (orada kaymış sayfanınki sayılmaz)"""
        return any(k is not None and any(o != sheet and p not in self._shifts(o)[1] for o in ns)
                   for k, ns in self.votes.get(p, {}).items())

    def expected(self, p, sheet, single):
        """(formül, onu taşıyan öbür sayfa sayısı) ya da None. single: tek tanık olarak yeten sayfalar."""
        own = self.keys[sheet].get(p)
        if own is None and formula_scan._num(self.cells[sheet].get(p)) and self.cells[sheet][p] != 0:
            mine = {None}
        else:
            mine = {own} if own is not None else set()
        total = sum(map(len, self.votes[p].values())) - len(mine)
        best = None
        for k, ns in self.votes[p].items():
            n = len(ns) - (k in mine)
            if n and (best is None or n > best[1] or n == best[1] and self._before(p, k, best[0], sheet)):
                best = k, n
        if best is None or best[0] is None or not best[0][1]:
            return None                                            # girdi ya da hücreye bakmayan formül
        key, n = best
        if n < total:                                  # formülün baktığı kaynak sayfa ve burada kaymış sayfa oy vermez
            sources = {s for x in self.scans[self.first(p, key, sheet)].parsed[p][1] for s in x.sheets or ()}
            voters = n + sum(o != sheet and o not in sources and not self._moved(p, key, o)
                             for k, ns in self.votes[p].items() if k != key for o in ns)
            if n < AGREE * voters:
                return None
        if n == 1 and (total > 1 or self.first(p, key, sheet) not in single or self.zeros[p] - {sheet}):
            return None
        return key, n

    def _before(self, p, a, b, sheet) -> bool:
        return self.names.index(self.first(p, a, sheet)) < self.names.index(self.first(p, b, sheet))

    def first(self, p, key, sheet) -> str:
        sheets = self.votes[p][key]
        return sheets[0] if sheets[0] != sheet else sheets[1]

    def _others(self, p, key, sheet, what):
        """Aynı formülü taşıyan öbür sayfaların what(başvurular) değerleri, yinelenmeden."""
        if (p, key, what) not in self.targets:
            self.targets[(p, key, what)] = Counter(what(self.scans[o].parsed[p][1]) for o in self.votes[p][key])
        counts = self.targets[(p, key, what)]
        if self.keys[sheet].get(p) != key:
            return counts.keys()
        mine = what(self.scans[sheet].parsed[p][1])
        return counts.keys() - {mine} if counts[mine] == 1 else counts.keys()

    def chained(self, p, key, sheet) -> bool:
        """Formül benzer sayfaların birine bakıyor ve her sayfada başkasına (Şubat -> Ocak): devir zinciri."""
        if not self.linked or _CROSS not in key[1]:
            return False
        targets = self._others(p, key, sheet, _sheets_read)
        return len(targets) > 1 and any(s in self.sheets for t in targets for names in t for s in names)

    def shifted(self, p, key, sheet, first) -> bool:
        """Satır ya da sütun kayması şüphesi: hücre burada öbür sayfalardakinden başka bir şeyi anlatıyor olabilir."""
        if self.labels[sheet].rows.get(p[0]) != self.labels[first].rows.get(p[0]) and (
                mine := self.labels[sheet].of(p)) is not None and mine != self.labels[first].of(p):
            theirs = {self.labels[o].of(p) for o in self.votes[p][key] if o != sheet}
            if len(theirs) == 1 and None not in theirs:
                return True
        return self._moved(p, key, sheet)

    def _moved(self, p, key, sheet) -> bool:
        nearby, moved = self._shifts(sheet)
        return p in moved or (p, key[0]) in nearby

    def _shifts(self, sheet):
        if sheet not in self.shifts:
            self.shifts[sheet] = self._find_shifts(sheet)
        return self.shifts[sheet]

    def _find_shifts(self, sheet):
        """({(konum, biçim)}: yakınında o biçim yalnız bu sayfada olan yerler, yerinden kaymış formüllerin çevresi)

        Kaymış: biçim olağan yerinde yok, aynı satır/sütunda yakında var ve o çizgide ondan başka yerde olağan
        değil. Her hücrede geçen bir biçim (=Veri!A1 dizisi) yer değiştirmiş sayılmaz.
        """
        own = self.keys[sheet]
        nearby, moved = set(), set()
        for q, shape in self.odd[sheet]:
            nearby.update((p, shape) for p in _line(q))
            for axis in (0, 1):
                usual = [p for p in _line(q, axis) if (p, shape) in self.usual]
                if len(usual) == 1 and (usual[0] not in own or own[usual[0]][0] != shape):
                    for p in (q, usual[0]):
                        moved.add(p)
                        moved.update(_line(p))
        return nearby, moved

    def same_addresses(self, p, key, sheet) -> bool:
        return _CROSS not in key[1] or len(self._others(p, key, sheet, _cross_addresses)) == 1


def _line(p, axis=None) -> list:
    """Aynı sütunda (axis 0), aynı satırda (axis 1) ya da ikisinde, MAX_SHIFT uzağa kadar olan konumlar."""
    r, c = p
    steps = [d for d in range(-MAX_SHIFT, MAX_SHIFT + 1) if d]
    return ([(r + d, c) for d in steps] if axis != 1 else []) + ([(r, c + d) for d in steps] if axis != 0 else [])


def _sheets_read(refs):
    return tuple(x.sheets for x in refs if x.sheets)


def _cross_addresses(refs):
    return tuple((x.sheets, x.a, x.b) for x in refs if x.sheets)


def compare(scans, sheet_cells, writable):
    """(sapmalar, denetlenen (sayfa, satır, sütun) formülleri, benzeri olan sayfalar)

    writable(örnek sayfa, sayfa, hücre, aynı mı): örnek sayfadaki formül o sayfaya da yazılabilir mi (girdisi var,
    döngü yok). aynı mı: sayfada zaten bu formül var.
    Denetlenen: yerine rakam yazılsaydı bu karşılaştırmanın bildireceği formül; susulacak hücre sayılmaz.
    """
    keys = {name: _keys(s) for name, s in scans.items() if s.formulas >= MIN_COMMON}
    peers = _peers(keys)
    families = {}
    deviations, checked = [], set()
    for name in keys:
        near = peers.get(name)
        if not near:
            continue
        members = frozenset((name, *near))
        if members not in families:
            families[members] = _Family(members, scans, keys, sheet_cells)
        family = families[members]
        cells, own, scan = sheet_cells[name], keys[name], scans[name]
        single = {o for o, strong in near.items() if strong}
        same, deviating = {}, {}
        for p in own.keys() | {p for p, v in cells.items() if formula_scan._num(v) and family.formula_elsewhere(p, name)}:
            if expected := family.expected(p, name, single):
                (same if own.get(p) == expected[0] else deviating)[p] = expected

        def differs(q):
            return q in deviating or formula_scan._num(cells.get(q)) and family.formula_elsewhere(q, name)

        def number_is_reported(p, key, n) -> bool:
            """Bu hücrede elle yazılmış bir rakam olsa (ya da varsa) bildirilir mi?"""
            first = family.first(p, key, name)
            peer = scans[first]
            if n == 1 and not _continues(p, key, own, scan, peer) and not (
                    _same_surroundings(p, own, keys[first])
                    and family.labels[name].of(p) == family.labels[first].of(p)):
                return False
            return not (_in_block(p, differs) or family.shifted(p, key, name, first) or family.chained(p, key, name) or _filled_by_hand(p, scan, peer)
                        or not writable(first, name, p, p in same))

        def formula_is_reported(p, key, n) -> bool:
            first = family.first(p, key, name)
            # tek tanıkta sayfadaki komşusu da öbür formülü taşımalı; ara toplam zaten komşusundan farklıdır
            if n == 1 and (not _beside(p, scan, scans[first].keys[p]) or _totals_own_line(p, scan)):
                return False
            return not (_in_block(p, differs) or family.shifted(p, key, name, first) or family.chained(p, key, name)
                        or _other_length(p, scan, cells, sheet_cells[first])
                        or _input_moved(p, cells, scans[first], sheet_cells[first])
                        or not writable(first, name, p, False))

        for p, (key, n) in same.items():
            if number_is_reported(p, key, n):
                checked.add((name, *p))
        for p, (key, n) in sorted(deviating.items()):
            if p in own:
                if not formula_is_reported(p, key, n):
                    continue
                checked.add((name, *p))
            elif cells[p] == 0 or not number_is_reported(p, key, n):
                continue
            deviations.append(Deviation(name, p, family.first(p, key, name), n,
                                        n > 1 and family.same_addresses(p, key, name)))
    return deviations, checked, set(peers)
