import datetime as dt

import pytest
from openpyxl import Workbook

from app.services import import_service as svc
from app.storage.hyperfile import HyperFile


def make_xlsx(path, rows, sheet="Veri", extra_sheets=()):
    wb = Workbook()
    ws = wb.active
    ws.title = sheet
    for r in rows:
        ws.append(r)
    for name in extra_sheets:
        wb.create_sheet(name)
    wb.save(path)
    return path


SALES = [
    ["Bölge", "Ürün", "Yıl", "Gelir", "Gider"],
    ["Marmara", "Kredi", 2025, 100, 60],
    ["Marmara", "Kart", 2025, 50, 20],
    ["Ege", "Kredi", 2025, 80, None],   # bos gider = veri yok
    ["Ege", "Kredi", 2025, 20, 0],      # ayni kombinasyon: toplanir; 0 gercek sifir
    ["Marmara", "Kredi", 2026, "1.250,50", 70],  # Turkce sayi bicimi
]


def test_preview_suggests_roles(tmp_path):
    p = make_xlsx(tmp_path / "a.xlsx", SALES, extra_sheets=["Notlar"])
    res = svc.preview(p)
    roles = {c["name"]: c["role"] for c in res["columns"]}
    assert roles == {"Bölge": "dimension", "Ürün": "dimension", "Yıl": "dimension", "Gelir": "measure", "Gider": "measure"}
    assert res["sheets"] == ["Veri", "Notlar"]
    assert res["columns"][0]["samples"] == ["Marmara", "Ege"]
    assert res["warnings"] == []


def test_duplicate_and_blank_headers_are_kept(tmp_path):
    p = make_xlsx(tmp_path / "a.xlsx", [["Tutar", "Tutar", None, "Bölge"], [1, 2, 3, "X"]])
    names = [c["name"] for c in svc.preview(p)["columns"]]
    assert names == ["Tutar", "Tutar (2)", "Sütun 3", "Bölge"]


def test_import_aggregates_and_keeps_empty_vs_zero(tmp_path):
    p = make_xlsx(tmp_path / "a.xlsx", SALES)
    roles = {c["name"]: c["role"] for c in svc.preview(p)["columns"]}
    stats = svc.import_to_hyper(p, tmp_path / "a.hyper", roles)
    assert stats["measure_dimension"] == "Measures"
    assert stats["source_rows"] == 5
    with HyperFile.open(tmp_path / "a.hyper") as f:
        assert f.get_meta("measure_dimension") == "Measures"
        assert f.members("Yıl") == ["2025", "2026"]
        assert f.members("Measures") == ["Gelir", "Gider"]
        ege = {"Bölge": "Ege", "Ürün": "Kredi", "Yıl": "2025"}
        assert f.get_cell({**ege, "Measures": "Gelir"}) == 100  # 80 + 20
        assert f.get_cell({**ege, "Measures": "Gider"}) == 0     # bos + 0 = 0 (veri var)
        assert f.get_cell({"Bölge": "Ege", "Ürün": "Kart", "Yıl": "2025", "Measures": "Gelir"}) is None
        assert f.get_cell({"Bölge": "Marmara", "Ürün": "Kredi", "Yıl": "2026", "Measures": "Gelir"}) == 1250.5
        p2 = f.pivot(rows=["Bölge"], columns=["Measures"])
        assert p2["values"] == [[1400.5, 150], [100, 0]]


def test_ignore_role_and_text_in_measure(tmp_path):
    p = make_xlsx(tmp_path / "a.xlsx", [["Bölge", "Not", "Tutar"], ["A", "x", 10], ["A", "y", "yok"], ["B", "z", 5]])
    stats = svc.import_to_hyper(p, tmp_path / "a.hyper", {"Bölge": "dimension", "Not": "ignore", "Tutar": "measure"})
    assert stats["skipped_text_values"] == 1
    with HyperFile.open(tmp_path / "a.hyper") as f:
        assert [d["name"] for d in f.dimensions()] == ["Bölge", "Measures"]
        assert f.pivot(rows=["Bölge"])["values"] == [[10], [5]]


def test_empty_dimension_value_and_dates(tmp_path):
    p = make_xlsx(tmp_path / "a.xlsx", [["Tarih", "Şube", "Tutar"], [dt.datetime(2026, 1, 31), None, 1]])
    svc.import_to_hyper(p, tmp_path / "a.hyper", {"Tarih": "dimension", "Şube": "dimension", "Tutar": "measure"})
    with HyperFile.open(tmp_path / "a.hyper") as f:
        assert f.members("Tarih") == ["2026-01-31"]
        assert f.members("Şube") == ["(Boş)"]


def test_measure_dimension_name_clash(tmp_path):
    p = make_xlsx(tmp_path / "a.xlsx", [["Measures", "Tutar"], ["kg", 1]])
    stats = svc.import_to_hyper(p, tmp_path / "a.hyper", {"Measures": "dimension", "Tutar": "measure"})
    assert stats["measure_dimension"] == "Measure names"


def test_requires_a_measure(tmp_path):
    p = make_xlsx(tmp_path / "a.xlsx", SALES)
    with pytest.raises(svc.ExcelImportError, match="Ölçü"):
        svc.import_to_hyper(p, tmp_path / "a.hyper", {"Bölge": "dimension"})
    assert not (tmp_path / "a.hyper").exists()


def test_uncached_formula_warning(tmp_path):
    # openpyxl ile yazilan formulun hesaplanmis degeri yoktur
    p = make_xlsx(tmp_path / "a.xlsx", [["Bölge", "A", "B", "Toplam"], ["X", 1, 2, "=B2+C2"]])
    warnings = svc.preview(p)["warnings"]
    assert any("formül" in w for w in warnings)


def test_turkish_numbers():
    assert svc.to_number("1.234,56") == 1234.56
    assert svc.to_number("12,5") == 12.5
    assert svc.to_number("1234.5") == 1234.5
    assert svc.to_number("₺ 1.000") == 1000
    assert svc.to_number("abc") is None
    assert svc.to_number(True) is None


def test_preview_skips_text_sheets_when_no_sheet_is_chosen(tmp_path):
    wb = Workbook()
    ws = wb.active
    ws.title = "Açıklama"
    ws.append(["Bu dosya demo verisidir"])
    ws.append(["İkinci satır, sadece yazı"])
    data = wb.create_sheet("Satışlar")
    for r in SALES:
        data.append(r)
    path = tmp_path / "demo.xlsx"
    wb.save(path)

    p = svc.preview(path)
    assert p["sheets"] == ["Açıklama", "Satışlar"]
    assert p["sheet"] == "Satışlar"
    assert not p["warnings"]
    # an explicitly chosen sheet is kept, even a text one
    assert svc.preview(path, "Açıklama")["sheet"] == "Açıklama"
