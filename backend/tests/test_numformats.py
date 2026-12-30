"""Sayı biçimleri: kodlar, Excel karşılıkları, Workbench -> Excel -> röntgen -> ölçü biçimi."""
import json

from openpyxl import Workbook, load_workbook

from app.services import numformats, workbench, xray_import
from app.storage.hyperfile import HyperFile


def test_roundtrip_excel_formats():
    for code, fmt in numformats.TO_EXCEL.items():
        assert numformats.from_excel(fmt) == code
    assert numformats.from_excel("General") is None and numformats.from_excel(None) is None


def test_workbench_writes_number_formats(tmp_path):
    path = tmp_path / "w.xlsx"
    workbench.write_xlsx([["Kalem", "Ocak"], ["Oran", "=1/2"]], path, "W", {"1,1": "pct1"})
    assert load_workbook(path)["W"]["B2"].number_format == "0.0%"


def test_xray_takes_percent_format_to_the_measure(tmp_path):
    wb = Workbook()
    ws = wb.active
    ws.title = "Bütçe"
    ws.append(["Kalem", "Marmara", "Ege"])
    ws.append(["Gelir", 1000, 800])
    ws.append(["Gider", 600, 500])
    ws.append(["Kâr", "=B2-B3", "=C2-C3"])
    ws.append(["Marj", "=B4/B2", "=C4/C2"])
    for c in ("B", "C"):
        ws[f"{c}2"].number_format = "#,##0"
        ws[f"{c}5"].number_format = "0.0%"
    src = tmp_path / "b.xlsx"
    wb.save(src)
    out = tmp_path / "b.hyper"
    xray_import.import_grid(src, out, "Bölge")
    with HyperFile.open(out) as f:
        numbers = json.loads(f.get_meta("formats"))["numbers"]
        dim = f.get_meta("measure_dimension")
    assert numbers[dim]["Marj"] == "pct1" and numbers[dim]["Gelir"] == "int"


def test_the_bracket_of_a_currency_is_not_a_dollar():
    for fmt, code in {"[$€-2] #,##0.00": "eur", "#,##0.00 [$€-1]": "eur", "[$€-407]#,##0;[Red]-[$€-407]#,##0": "eur", "[$$-409]#,##0": "usd",
                      "[$₺-41F]#,##0.00": "try", "#,##0 [$TL-41F]": "try", "[$-409]#,##0": "int", "[$£-809]#,##0.00": "dec2"}.items():
        assert numformats.from_excel(fmt) == code, fmt
