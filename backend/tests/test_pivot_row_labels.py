"""Tarih sutunu olan Excel: Rows = Sehir, Kategori, Musteri (Tarih toplanir) -> satirlar gelir,
ve arayuzde satir etiketleri bos gorunmez (9 Ara 2026 hatasi)."""
import datetime as dt
import re
from pathlib import Path

from openpyxl import Workbook

from app.services.import_service import import_to_hyper
from app.storage.hyperfile import HyperFile

PIVOT_JS = Path(__file__).resolve().parents[1] / "app/static/js/pivot.js"


def test_date_column_summed_with_three_row_dimensions(tmp_path):
    wb = Workbook()
    ws = wb.active
    ws.append(["Tarih", "Müşteri", "Şehir", "Kategori", "Tutar (TL)"])
    cities, cats = ["İstanbul", "Ankara", "İzmir"], ["A", "B"]
    for i in range(12):
        ws.append([dt.datetime(2026, 1, 5) + dt.timedelta(days=i * 9), f"M{i % 4}",
                   cities[i % 3], cats[i % 2], 100.0 + i])
        ws.cell(ws.max_row, 1).number_format = "DD.MM.YYYY"
    wb.save(tmp_path / "s.xlsx")
    roles = {"Tarih": "dimension", "Müşteri": "dimension", "Şehir": "dimension",
             "Kategori": "dimension", "Tutar (TL)": "measure"}
    import_to_hyper(tmp_path / "s.xlsx", tmp_path / "s.hyper", roles)
    with HyperFile.open(tmp_path / "s.hyper") as f:
        piv = f.pivot(rows=["Şehir", "Kategori", "Müşteri"], columns=["Ölçü"])
    assert len(piv["values"]) == 12
    assert sum(v[0] for v in piv["values"]) == sum(100.0 + i for i in range(12))
    assert [h[0] for h in piv["row_subtotals"][0]["row_headers"]] == cities


def test_row_label_columns_have_no_guessed_type():
    """AG Grid tahmin ettigi tipi (Tarih -> dateString) sutunda tutar; Rows degisince
    'İstanbul' gecersiz tarih sayilip bos gosteriliyordu. Etiket sutunlari tip tahmini yapmamali."""
    src = PIVOT_JS.read_text(encoding="utf-8")
    block = re.search(r"rowDims\.map\(\(dim, i\) => \(\{(.*?)\}\)\)\)", src, re.S)
    assert block and "cellDataType: false" in block.group(1)
