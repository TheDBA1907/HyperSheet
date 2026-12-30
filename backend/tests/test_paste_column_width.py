"""Workbench'e yapıştırınca sütunlar içeriğe göre açılır (hsFitColumns, hypersheet.js)."""
import json

from test_tab_and_formula_save import function, run

GRID = """
const window = { hsSheetFormat: p => p.value };
const getComputedStyle = () => ({ fontWeight: 400, fontSize: "12px", fontFamily: "Inter" });
const document = { querySelector: () => ({}),
    createElement: () => ({ getContext: () => ({ measureText: t => ({ width: t.length * 10 }) }) }) };
const widths = { a: 64, b: 64, c: 200 };
const gridApi = { getDisplayedRowAtIndex: r => rows[r] && { data: rows[r], rowIndex: r },
    getColumn: f => ({ getColDef: () => ({ maxWidth: 400 }), getActualWidth: () => widths[f] }),
    setColumnWidths: list => list.forEach(w => { widths[w.key] = w.newWidth; }) };
""" + function("hypersheet.js", "hsFitColumns") + function("hypersheet.js", "hsFitSteps")


def fit(rows, first=0, last=None):
    last = len(rows) - 1 if last is None else last
    return run(f"const rows = {json.dumps(rows)};" + GRID +
               f'hsFitColumns(["a", "b", "c"], {first}, {last}); console.log(JSON.stringify(widths));')


def test_columns_grow_to_the_widest_row_and_never_shrink():
    rows = [{"a": "x", "b": "12", "c": "kısa"}] * 200 + [{"a": "Dizüstü Bilgisayar", "b": "1", "c": "z"}]
    assert fit(rows) == {"a": 192, "b": 64, "c": 200}


def test_width_has_a_limit():
    assert fit([{"a": "u" * 500, "b": "1"}])["a"] == 400


def test_a_title_alone_in_its_row_does_not_widen_but_a_number_does():
    assert fit([{"a": "Uzun bir rapor başlığı", "b": "", "c": ""}])["a"] == 64
    assert fit([{"a": "1.234.567.890,12", "b": "", "c": ""}])["a"] == 172


def test_only_the_pasted_rows_count():
    assert fit([{"a": "çok uzun eski bir yazı", "b": "1"}, {"a": "x", "b": "1"}], first=1)["a"] == 64
