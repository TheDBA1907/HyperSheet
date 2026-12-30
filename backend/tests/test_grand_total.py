"""En alttaki Grand Total: her ölçü kendi kuralıyla; formül toplamdan sonra hesaplanır."""
import pytest

from app.storage.hyperfile import HyperFile
from test_tab_and_formula_save import function, run

M = "Measures"


@pytest.fixture
def book(tmp_path):
    with HyperFile.create(tmp_path / "t.hyper") as f:
        f.add_dimension("Şehir", ["Ankara", "İzmir", "Van"])
        f.add_dimension("Tarih", ["2026-01-05", "2026-02-05", "(Boş)"])
        f.add_dimension(M, ["Net Satış", "Brüt Kâr", "Fiyat", "Stok"])
        rows = [("Ankara", "2026-01-05", 100, 50, 10, 7), ("Ankara", "2026-02-05", 100, 10, 20, 8),
                ("İzmir", "2026-01-05", 800, 40, 60, 9), ("İzmir", "(Boş)", 0, 0, 30, 9)]
        f.set_cells([({"Şehir": s, "Tarih": t, M: m}, float(v)) for s, t, *vs in rows
                     for m, v in zip(f.members(M), vs)])
        f.set_totals(M, {"Fiyat": "average", "Stok": "none"})
        f.set_formula(M, "Marj", "Brüt Kâr / Net Satış")
        f.set_meta("measure_dimension", M)
        yield f


def total(book, **q):
    g = book.pivot(**q)["grand_total"]
    return g["row_headers"], g["values"]


ALL = [1000, 100, 30, None, 0.1]


def test_each_measure_keeps_its_own_rule(book):
    assert total(book, rows=["Şehir"], columns=[M]) == ([["Grand Total"]], [ALL])
    # not the sum or the average of the rows: Marj is 0,3 and 0,05; Fiyat 15 and 45
    assert total(book, rows=["Şehir", "Tarih"], columns=[M]) == ([["Grand Total", ""]], [ALL])


def test_it_agrees_with_the_table_by_month_with_an_empty_date(book):
    p = book.pivot(rows=["Tarih › Month"], columns=[M], filters={M: ["Net Satış", "Brüt Kâr"]})
    assert len(p["values"]) == 3
    assert p["grand_total"]["values"] == [[sum(r[c] for r in p["values"]) for c in range(2)]] == [[1000, 100]]


def test_filters_and_columns_are_the_tables_own(book):
    p = book.pivot(rows=["Şehir"], columns=["Tarih", M], filters={"Şehir": ["Ankara"], M: ["Fiyat", "Marj"]})
    assert len(p["grand_total"]["values"][0]) == len(p["column_headers"])
    assert dict(zip(map(tuple, p["column_headers"]), p["grand_total"]["values"][0])) == {
        ("2026-01-05", "Fiyat"): 10, ("2026-01-05", "Marj"): 0.5, ("2026-02-05", "Fiyat"): 20, ("2026-02-05", "Marj"): 0.1}


def test_different_measures_on_the_rows_are_not_added_together(book):
    names = ["Net Satış", "Brüt Kâr", "Fiyat", "Stok", "Marj"]
    assert total(book, rows=["Şehir", M]) == ([["Grand Total", n] for n in names], [[v] for v in ALL])
    assert total(book, rows=[M, "Şehir"]) == ([], [])       # each measure's own row is its total
    assert total(book, rows=[M, "Şehir"], filters={M: ["Net Satış"]}) == ([["Grand Total", ""]], [[1000]])


def test_no_rows_no_total(book):
    assert "grand_total" not in book.pivot(rows=[], columns=[M])
    assert "grand_total" not in book.pivot(rows=["Şehir"], columns=[M], totals=False)


GRID = 'const HS_SEP = "\\u0000"; const hsGroups = { key: "", open: new Set() }; const hsState = { file: "a", layout: { rows: %s, columns: ["M"] }, model: { dimensions: [] } };'


def test_the_row_is_the_last_one_with_open_and_closed_groups():
    out = run(GRID % '["A", "B"]' + function("pivot.js", "hsGroupedResult") + function("pivot.js", "hsWithGrandTotal") + """
const raw = { row_headers: [["x", "1"], ["y", "2"]], values: [[1], [2]],
    row_subtotals: [{ row_headers: [["x"], ["y"]], values: [[1], [2]] }],
    grand_total: { row_headers: [["Grand Total", ""]], values: [[3]] } };
const closed = hsGroupedResult(raw); hsGroups.open.add("x"); const open = hsGroupedResult(raw);
console.log(JSON.stringify([closed.row_headers, closed.values, closed.sub, open.sub]));""")
    assert out == [[["x", ""], ["y", ""], ["Grand Total", ""]], [[1], [2], [3]], [1, 1, -1], [1, 0, 1, -1]]


def test_one_dimension_on_rows_keeps_its_rows_editable():
    out = run(GRID % '["A"]' + function("pivot.js", "hsGroupedResult") + function("pivot.js", "hsWithGrandTotal") + """
const raw = { row_headers: [["x"], ["y"]], values: [[1], [2]], grand_total: { row_headers: [["Grand Total"]], values: [[3]] } };
const r = hsGroupedResult(raw); r.values[0][0] = 9;
console.log(JSON.stringify([r.row_headers, r.sub, raw.values[0], raw.values.length]));""")
    assert out == [[["x"], ["y"], ["Grand Total"]], [0, 0, -1], [9], 2]


def test_the_total_keeps_its_columns_when_a_column_lost_its_last_number():
    out = run(GRID % '["A"]' + function("pivot.js", "hsKeepEmptied") + """
const before = { layoutKey: "k", row_headers: [["x"]], column_headers: [["1"], ["2"]] };
const now = { layoutKey: "k", row_headers: [["x"]], column_headers: [["2"]], values: [[5]],
    grand_total: { row_headers: [["Grand Total"]], values: [[5]] } };
console.log(JSON.stringify(hsKeepEmptied(now, before).grand_total.values));""")
    assert out == [[None, 5]]
