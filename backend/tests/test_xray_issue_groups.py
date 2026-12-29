"""Yan yana duran "elle eklenmiş rakam" uyarıları tek satırda özetlenir; hücre kayıtları aynen kalır."""
from openpyxl import Workbook
from openpyxl.utils import get_column_letter as L

from app.services import excel_xray


def book(**sheets):
    """sayfa=[adresler]: her adrese B sütununa bakan, içine ayrı bir rakam eklenmiş formül koyar."""
    wb = Workbook()
    wb.remove(wb.active)
    n = 0
    for name, addresses in sheets.items():
        ws = wb.create_sheet(name)
        for r in range(1, 61):
            ws.cell(r, 2, r)
        for a in addresses:
            n += 1
            ws[a] = f"=B{ws[a].row}+{300 + 7 * n}"
    return wb


def analyze(wb, tmp_path):
    wb.save(tmp_path / "x.xlsx")
    a = excel_xray.analyze(str(tmp_path / "x.xlsx"))
    return excel_xray.to_dict(a), excel_xray.report(a)


def groups(x):
    return [(g["sheet"], g["range"], len(g["issues"])) for g in x["issue_groups"]]


def column(c, first, last):
    return [f"{c}{r}" for r in range(first, last + 1)]


def test_adjacent_cells_become_one_group_and_records_stay(tmp_path):
    x, text = analyze(book(S=column("U", 31, 58)), tmp_path)
    assert groups(x) == [("S", "U31:U58", 28)]
    g = x["issue_groups"][0]
    assert g["title"] == "28 formülün içine elle rakam eklenmiş"
    assert [x["issues"][i]["cell"] for i in g["issues"]] == column("U", 31, 58)
    assert len(x["issues"]) == 28 and set(x["issues"][0]) == {"sheet", "cell", "context", "found", "expected"}
    assert "elle eklenmiş rakam: 307 (B31+307)" in x["issues"][0]["found"]
    assert "**28 şüpheli hücre.**" in text and "**S!U31:U58**: 28 formülün içine elle rakam eklenmiş" in text
    assert text.count("**S!U") == 29 and "(B31+307)" in text and "(B58+" in text


def test_rows_and_whole_tables_are_grouped_too(tmp_path):
    row = [f"{L(c)}5" for c in range(6, 12)]
    table = [f"{c}{r}" for c in "FGH" for r in range(20, 25)]
    x, _ = analyze(book(S=row + table), tmp_path)
    assert groups(x) == [("S", "F5:K5", 6), ("S", "F20:H24", 15)]


def test_one_cell_gap_does_not_split_a_group(tmp_path):
    """Araya giren ara toplam ya da boş satır aynı tablonun parçasıdır."""
    x, _ = analyze(book(S=column("F", 5, 9) + column("F", 11, 14)), tmp_path)
    assert groups(x) == [("S", "F5:F14", 9)]


def test_two_tables_and_two_sheets_stay_apart(tmp_path):
    """Boş satır + başlık ile ayrılan iki tablo iki özettir; sayfalar hiç birleşmez."""
    cells = column("F", 5, 9) + column("F", 12, 15)
    x, _ = analyze(book(Bir=cells, Two=column("F", 5, 9)), tmp_path)
    assert groups(x) == [("Bir", "F5:F9", 5), ("Bir", "F12:F15", 4), ("Two", "F5:F9", 5)]


def test_few_or_scattered_cells_stay_single(tmp_path):
    x, text = analyze(book(S=["F5", "F6", "J20", "M33", "P41", "Q42"]), tmp_path)
    assert len(x["issues"]) == 6 and x["issue_groups"] == []
    assert text.count("- **S!") == 6
    x, _ = analyze(book(S=["F5", "F6", "F7"]), tmp_path)
    assert groups(x) == [("S", "F5:F7", 3)]


def test_other_kinds_of_warnings_are_never_grouped(tmp_path):
    wb = book(S=column("F", 5, 12))
    ws = wb["S"]
    for r in range(5, 25):
        ws[f"H{r}"] = f"=B{r}*2"
    ws["H10"], ws["H15"] = 999, "=B15*3"
    ws["F13"], ws["F14"], ws["F15"] = "=SUM(#REF!)", "=B1+#REF!", "=B2*#REF!"
    x, text = analyze(wb, tmp_path)
    assert groups(x) == [("S", "F5:F12", 8)]
    grouped = {i for g in x["issue_groups"] for i in g["issues"]}
    rest = [i["cell"] for n, i in enumerate(x["issues"]) if n not in grouped]
    assert sorted(rest) == ["F13", "F14", "F15", "H10", "H15"]
    assert all(f"\n- **S!{c}** (" in text for c in rest)


def test_clean_workbook_has_no_groups(tmp_path):
    x, _ = analyze(book(S=[]), tmp_path)
    assert x["issues"] == [] and x["issue_groups"] == []
