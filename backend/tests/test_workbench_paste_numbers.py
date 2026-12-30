"""Excel'den kopyalanip Workbench'e yapistirilan satis tablosu -> Make a model -> pivot.

9 Ara 2026: Ingilizce bicimli Excel "4,265.37" kopyaliyordu; sayi sayilmadi, Tutar (TL)
Dimension tahmin edildi, Measure yapilinca butun degerler atlandi ve pivot bos kaldi."""
import pytest
from fastapi.testclient import TestClient

import app.api.v1.hyper as hyper_api
from app.local_app import create_local_app
from app.services import workbench
from app.services.import_service import to_number

SALES = [
    ("18.01.2026", "Demir Yapı", "Bursa", "Elektronik", 4265.37),
    ("07.02.2026", "Yıldız Elektronik", "İzmir", "Kırtasiye", 3584.65),
    ("26.02.2026", "Kaya Tekstil", "İstanbul", "Elektronik", 21296.39),
    ("09.03.2026", "Kaya Tekstil", "Çanakkale", "Kırtasiye", 45534.48),
    ("08.05.2026", "Şahin Kozmetik", "Antalya", "Mobilya", 17898.61),
]
HEADER = ["Tarih", "Müşteri", "Şehir", "Kategori", "Tutar (TL)"]


def _tr(n):   # 4.265,37
    return f"{n:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _en(n):   # 4,265.37
    return f"{n:,.2f}"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(hyper_api, "WORKBOOKS_DIR", tmp_path / "workbooks")
    monkeypatch.setattr(hyper_api, "UPLOADS_DIR", tmp_path / "uploads")
    return TestClient(create_local_app())


@pytest.mark.parametrize("text, number", [
    ("4,265.37", 4265.37), ("21,296.39", 21296.39), ("1,234,567", 1234567.0), ("$4,265.37", 4265.37),
    ("4.265,37", 4265.37), ("4 265,37", 4265.37), ("4 265,37", 4265.37), ("4.265,37 TL", 4265.37),
    ("(1.234,00)", -1234.0), ("1,234", 1.234),
])
def test_numbers_as_excel_copies_them(text, number):
    assert to_number(text) == pytest.approx(number)
    assert workbench.cell_value(text) == pytest.approx(number)


def test_dates_and_labels_stay_text():
    for text in ("18.01.2026", "2026 Q1", "12 34", "Kaya Tekstil"):
        assert workbench.cell_value(text) == text


@pytest.mark.parametrize("fmt", [_tr, _en])
def test_pasted_sales_table_to_model_and_pivot(client, fmt):
    rows = [HEADER] + [[d, m, s, k, fmt(t)] for d, m, s, k, t in SALES]
    prev = client.post("/api/v1/hyper/import/workbench", json={"name": "Satış", "rows": rows}).json()
    roles = {c["name"]: c["role"] for c in prev["columns"]}
    assert roles["Tutar (TL)"] == "measure"
    assert roles["Tarih"] == "dimension"
    c = client.post("/api/v1/hyper/import/commit", json={
        "upload_id": prev["upload_id"], "name": "Satış",
        "columns": [{"name": n, "role": r} for n, r in roles.items()]}).json()
    assert c["cells"] == len(SALES) and c["skipped_text_values"] == 0
    model = client.get("/api/v1/hyper/files/Satış/model").json()
    assert [d["name"] for d in model["date_dimensions"]] == ["Tarih"]
    p = client.post("/api/v1/hyper/files/Satış/pivot",
                    json={"rows": ["Şehir", "Kategori", "Müşteri"], "columns": ["Measures"]}).json()
    assert len(p["values"]) == len(SALES)
    assert sum(v[0] for v in p["values"]) == pytest.approx(sum(t for *_, t in SALES))


def test_measure_with_no_numbers_is_refused_with_a_clear_message(client):
    rows = [HEADER] + [[d, m, s, k, f"yaklaşık {t:.0f}"] for d, m, s, k, t in SALES]
    prev = client.post("/api/v1/hyper/import/workbench", json={"name": "Satış", "rows": rows}).json()
    cols = [{"name": c["name"], "role": "measure" if c["name"] == "Tutar (TL)" else "dimension"}
            for c in prev["columns"]]
    r = client.post("/api/v1/hyper/import/commit", json={"upload_id": prev["upload_id"], "name": "Satış", "columns": cols})
    assert r.status_code == 400
    assert "Tutar (TL)" in r.json()["detail"] and "sayı bulunamadı" in r.json()["detail"]
