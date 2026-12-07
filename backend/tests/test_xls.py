"""Eski Excel (.xls): .xlsx'e çevrilip aynı içe aktarma / röntgenden geçer (formüller değil, değerler)."""
from pathlib import Path

from openpyxl import load_workbook

from app.services import xls_convert
from tests.test_hyper_api import client  # noqa: F401  (fixture)

XLS = Path(__file__).parent / "data" / "eski_butce.xls"


def test_convert_keeps_values_dates_formats(tmp_path):
    out = xls_convert.convert(XLS, tmp_path / "x.xlsx")
    wb = load_workbook(out)
    ws = wb["Bütçe"]
    assert [c.value for c in ws[4]] == ["Kâr", 400, 300]
    assert ws["A4"].font.b
    assert ws["B5"].number_format == "0.0%"
    liste = wb["Liste"]
    assert liste["A2"].value.year == 2026 and liste["B2"].value == 150


def test_xls_upload_preview_and_xray(client):  # noqa: F811
    r = client.post("/api/v1/hyper/import/preview",
                    files={"file": ("eski_butce.xls", XLS.read_bytes())})
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["original_filename"] == "eski_butce.xls" and "formüller" in p["note"]
    assert set(p["sheets"]) >= {"Bütçe", "Liste"}
    x = client.post("/api/v1/hyper/import/xray", json={"upload_id": p["upload_id"]})
    assert x.status_code == 200, x.text


def test_broken_xls_is_refused(client):  # noqa: F811
    r = client.post("/api/v1/hyper/import/preview", files={"file": ("bozuk.xls", b"not an excel file")})
    assert r.status_code == 400
