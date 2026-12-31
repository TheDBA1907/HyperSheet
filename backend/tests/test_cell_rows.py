"""Sayıya çift tıklama: hücreyi oluşturan satırlar. Toplam, yalnızca gerçekten tutuyorsa yazılır."""
import json

import pytest

from app.storage.hyperfile import HyperFile
from test_compare_periods import AYLAR, M, book, gelir, total  # noqa: F401
from test_tab_and_formula_save import function, run


def rows(f, **filters):
    return f.cell_rows({k: [v] if isinstance(v, str) else v for k, v in filters.items()})


def every_cell(f, rows, columns=(), filters=None):
    """(tablodaki sayı, o hücrenin satırları): gövde, grup toplamları, Grand Total."""
    p = f.pivot(rows=rows, columns=columns, filters=filters)
    lines = [(h, 0, v) for h, v in zip(p["row_headers"], p["values"])]
    for k, level in enumerate(p.get("row_subtotals", []), 1):
        lines += [(h, k, v) for h, v in zip(level["row_headers"], level["values"])]
    lines += [(h, -1, v) for h, v in zip(p["grand_total"]["row_headers"], p["grand_total"]["values"])]
    for h, sub, values in lines:
        at = dict(zip(rows, h if sub == 0 else h[:sub])) if sub >= 0 else {
            r: x for r, x in list(zip(rows, h))[1:] if x}
        for c, value in zip(p["column_headers"], values):
            cell = {**(filters or {}), **{k: [v] for k, v in {**at, **dict(zip(columns, c))}.items()}}
            yield value, f.cell_rows(cell)


def test_only_the_rows_of_the_cell(book):
    got = rows(book, Ürün="A", Yıl="2025", Ay=["Ocak", "Şubat"], Measures="Gelir")
    assert got["columns"] == ["Ürün", "Yıl", "Ay", M]
    assert got["rows"] == [["A", "2025", "Ocak", "Gelir", gelir(2025, 1, "A")],
                           ["A", "2025", "Şubat", "Gelir", gelir(2025, 2, "A")]]
    assert (got["count"], got["total"], got["rule"], got["formulas"]) == (2, total(2025, [1, 2], "A"), "sum", {})


@pytest.mark.parametrize("layout", [
    dict(rows=["Ürün"], columns=["Yıl", M], filters={"Ay": ["Ocak"], M: ["Gelir", "Gider"]}),
    dict(rows=["Ürün", "Yıl"], columns=["Ay"], filters={M: ["Gelir"]}),
    dict(rows=["Yıl", "Ürün", M], filters={M: ["Gelir", "Gider"], "Ay": ["Ocak", "Mart"]}),
])
def test_the_total_is_the_number_in_every_cell(book, layout):
    cells = list(every_cell(book, **layout))
    assert len(cells) > 5
    for value, got in cells:
        assert got["total"] == value


def test_date_levels(tmp_path):
    with HyperFile.create(tmp_path / "d.hyper") as f:
        f.add_dimension("Tarih", ["2025-01-05", "2026-01-05", "2026-01-09", "2026-02-05"])
        f.add_dimension("Şube", ["X", "Y"])
        f.set_cells([({"Tarih": t, "Şube": s}, 10.0 ** i * k) for i, t in enumerate(f.members("Tarih"))
                     for k, s in ((1, "X"), (2, "Y"))])
        for value, got in every_cell(f, ["Tarih › Year", "Tarih › Month"], ["Şube"]):
            assert got["total"] == value


def test_average_and_no_total(book):
    fiyat = rows(book, Yıl="2025", Measures="Fiyat")
    assert (fiyat["rule"], fiyat["average"], fiyat["weighted"]) == (
        "average", book.pivot(rows=[], filters={"Yıl": ["2025"], M: ["Fiyat"]})["values"][0][0], False)
    assert rows(book, Yıl="2025", Measures="Stok")["rule"] == "none"
    assert rows(book, Yıl="2025")["rule"] == "mixed"


def test_average_counts_the_rows_of_the_file(tmp_path):
    with HyperFile.create(tmp_path / "w.hyper") as f:
        f.add_dimension("Şube", ["X", "Y"])
        f.add_dimension(M, ["Fiyat"])
        f.set_cells([({"Şube": "X", M: "Fiyat"}, 10.0), ({"Şube": "Y", M: "Fiyat"}, 20.0)], row_counts=[3, 1])
        f.set_totals(M, {"Fiyat": "average"})
        got = rows(f, Measures="Fiyat")
        assert (got["average"], got["weighted"]) == (12.5, True)
        assert f.pivot(rows=[], filters={M: ["Fiyat"]})["values"] == [[12.5]]


def test_a_formula_gives_the_rows_it_uses(book):
    book.set_formula(M, "Kâr", "Gelir - Gider")
    got = rows(book, Ürün="A", Yıl="2025", Ay="Mart", Measures="Kâr")
    assert [r[-2:] for r in got["rows"]] == [["Gelir", gelir(2025, 3, "A")], ["Gider", 50]]
    assert got["formulas"] == {"Kâr": "Gelir - Gider"}


def test_comparison_gives_the_rows_of_its_period(book):
    def periods(measure, **f):
        return {tuple(r[1:3]) for r in rows(book, Measures=measure, **f)["rows"]}

    assert periods("Gelir PY", Yıl="2025", Ay="Mart") == {("2024", "Mart")}
    assert periods("Gelir YoY", Yıl="2025", Ay="Mart") == {("2024", "Mart"), ("2025", "Mart")}
    assert periods("Gelir PM", Yıl="2025", Ay="Ocak") == {("2024", "Aralık")}
    assert periods("Gelir YTD", Yıl="2025", Ay="Mart") == {("2025", a) for a in AYLAR[:3]}
    assert periods("Gelir PY", Yıl="2026") == {("2025", a) for a in AYLAR[:3]}      # bitmemiş yıl
    assert periods("Gelir PY", Ürün="A") == set()                                   # yıl belli değil
    for measure in ("Gelir PY", "Gelir PM", "Gelir YTD"):
        for value, got in every_cell(book, ["Ürün", "Ay"], ["Yıl", M], {M: [measure]}):
            assert got["total"] == value
    book.set_formula(M, "Kâr", "Gelir - Gider")
    book.set_formula(M, "Kâr PY", "PY([Kâr])")
    got = rows(book, Ürün="A", Yıl="2025", Ay="Mart", Measures="Kâr PY")
    assert [r[1:4] for r in got["rows"]] == [["2024", "Mart", "Gelir"], ["2024", "Mart", "Gider"]]


def test_empty_cells_and_the_limit(book):
    empty = rows(book, Yıl="2026", Ay="Aralık", Measures="Gelir")
    assert (empty["rows"], empty["count"], empty["total"], empty["average"]) == ([], 0, None, None)
    some = book.cell_rows({M: ["Gelir"]}, limit=5)
    assert len(some["rows"]) == 5 and some["count"] == 54
    assert some["total"] == book.pivot(rows=[], filters={M: ["Gelir"]})["values"][0][0]


def test_api(tmp_path, monkeypatch):
    from app.api.v1 import hyper
    monkeypatch.setattr(hyper, "WORKBOOKS_DIR", tmp_path)
    with HyperFile.create(tmp_path / "k.hyper") as f:
        f.add_dimension("Ay", ["Ocak", "Mart"])
        f.set_cells([({"Ay": "Ocak"}, 3.0), ({"Ay": "Mart"}, 4.0)])
    got = hyper.file_cell_rows("k", hyper.RowsRequest(filters={"Ay": ["Mart"]}))
    assert (got["rows"], got["total"]) == ([["Mart", 4.0]], 4.0)
    assert hyper.file_cell_rows("k", hyper.RowsRequest(filters={"Ay": []}))["count"] == 2
    with pytest.raises(hyper.HTTPException):
        hyper.file_cell_rows("k", hyper.RowsRequest(filters={"Ay": ["Yok"]}))


def test_filters_of_a_cell():
    out = run(function("cell-rows.js", "hsCellFilters") + """
const result = { layout: { rows: ["Bölge", "M"], columns: ["Yıl"], filters: { "Ay": ["Ocak"], "Yıl": ["2022", "2023"], "X": [] } },
    column_headers: [["2022"], ["2023"]],
    row_headers: [["Marmara", ""], ["Marmara", "Gelir"], ["Grand Total", "Gelir"]], sub: [1, 0, -1] };
console.log(JSON.stringify([0, 1, 2].map(r => hsCellFilters(result, r, "c0"))));""")
    base = {"Ay": ["Ocak"], "Yıl": ["2022"]}
    assert out == [{**base, "Bölge": ["Marmara"]}, {**base, "Bölge": ["Marmara"], "M": ["Gelir"]}, {**base, "M": ["Gelir"]}]


def test_total_is_written_only_when_it_is_the_number():
    def summary(number, **found):
        found = {"count": 2, "total": 30, "average": 15, "rule": "sum", "formulas": {}, "weighted": False, **found}
        return run(function("cell-rows.js", "hsRowsSummary")
                   + f"console.log(JSON.stringify(hsRowsSummary({json.dumps(found)}, {json.dumps(number)})));")

    assert summary(30) == {"label": "Total", "value": 30, "note": ""}
    assert summary(0.3, total=0.1 + 0.2)["label"] == "Total"
    assert summary(15, rule="average")["label"] == "Average"
    for got in (summary(None, rule="none"), summary(10, formulas={"Kâr": "Gelir - Gider"}), summary(31),
                summary(99, rule="mixed"), summary(None, count=0, total=None)):
        assert got["label"] == "" and got["value"] is None and got["note"]


def test_a_cell_that_can_be_typed_in_does_not_open_the_list():
    out = run("""const window = { hsPivotMode: true }; const HS_API = ""; const asked = []; let typing = false, hsRowsRequestId = 0;
const hsIsTyping = () => typing; const hsShowMessage = () => {}; const hsCellFilters = () => ({});
const hsFetchJson = async url => { asked.push(url); throw new Error("x"); };
""" + function("cell-rows.js", "hsShowCellRows") + """
const cell = editable => ({ data: { _r: 0, _result: { file: "f" }, c0: 1 }, colDef: { field: "c0", editable: () => editable } });
(async () => { const n = []; await hsShowCellRows(cell(true)); n.push(asked.length); await hsShowCellRows(cell(false)); n.push(asked.length);
typing = true; await hsShowCellRows(cell(false)); n.push(asked.length); console.log(JSON.stringify(n)); })();""")
    assert out == [0, 1, 1]
