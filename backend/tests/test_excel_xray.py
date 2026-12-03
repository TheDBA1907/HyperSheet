"""Excel rontgeni: dagnik bir butce dosyasinda kurallari ve kalibi bozan hucreleri bulmali."""
import io

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook

import app.api.v1.hyper as hyper_api
from app.local_app import create_local_app

app = create_local_app()
from app.services import excel_xray

AYLAR = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran",
         "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]
COLS = "BCDEF"
BOLGELER = ["Marmara", "Ege", "Akdeniz", "İç Anadolu", "Karadeniz"]


def _layout(ws, title):
    ws["A1"] = title
    ws["A3"] = "Kalem"
    for col, b in zip(COLS, BOLGELER):
        ws[f"{col}3"] = b
    ws["G3"] = "Toplam"
    for r, k in zip(range(4, 8), ["Gelir", "Gider", "Kâr", "Kâr Marjı"]):
        ws[f"A{r}"] = k


def messy_workbook(errors=True):
    wb = Workbook()
    wb.remove(wb.active)
    for m, ay in enumerate(AYLAR):
        ws = wb.create_sheet(ay)
        _layout(ws, f"{ay} 2026")
        for k, col in enumerate(COLS):
            ws[f"{col}4"] = 1000 + 10 * m + k
            ws[f"{col}5"] = 600 + 10 * m + k
            ws[f"{col}6"] = f"={col}4-{col}5"
            ws[f"{col}7"] = f"=IF({col}4=0,0,{col}6/{col}4)"
        for r in (4, 5, 6):
            ws[f"G{r}"] = f"=SUM(B{r}:F{r})"
        ws["G7"] = "=IF(G4=0,0,G6/G4)"
    ws = wb.create_sheet("Yıllık")
    _layout(ws, "Yıllık")
    for col in COLS:
        for r in (4, 5):
            ws[f"{col}{r}"] = "=" + "+".join(f"{a}!{col}{r}" for a in AYLAR)
        ws[f"{col}6"] = f"={col}4-{col}5"
        ws[f"{col}7"] = f"=IF({col}4=0,0,{col}6/{col}4)"
    for r in (4, 5, 6):
        ws[f"G{r}"] = f"=SUM(B{r}:F{r})"
    ws["G7"] = "=IF(G4=0,0,G6/G4)"
    if errors:
        wb["Mart"]["C6"] = 412000                    # formul yerine rakam
        wb["Haziran"]["G5"] = "=SUM(B5:E5)"          # Karadeniz eksik
        ws["D4"] = "=" + "+".join(f"{a}!D4" for a in AYLAR if a != "Temmuz")
    wb.create_sheet("Notlar")["A1"] = "Açıklama"
    return wb


def save(wb, path):
    wb.save(path)
    return str(path)


def test_messy_budget_rules_and_issues(tmp_path):
    x = excel_xray.to_dict(excel_xray.analyze(save(messy_workbook(), tmp_path / "b.xlsx")))
    rules = {r["name"]: r["expr"] for r in x["rules"]}
    assert rules["Kâr"] == "Gelir − Gider"
    assert rules["Kâr Marjı"] == "EĞER(Gelir=0,0,Kâr / Gelir)"
    assert "TOPLA(Marmara…Karadeniz (5))" == rules["Toplam"]
    found = {(i["sheet"], i["cell"]) for i in x["issues"]}
    assert found == {("Mart", "C6"), ("Haziran", "G5"), ("Yıllık", "D4")}
    yillik = next(i for i in x["issues"] if i["sheet"] == "Yıllık")
    assert "Temmuz" in yillik["found"]

    grid = next(m for m in x["models"] if m["kind"] == "grid")
    assert grid["dimensions"][0] == {"name": "Ay", "members": AYLAR}
    assert grid["inputs"] == ["Gelir", "Gider"]
    assert grid["formulas"] == ["Kâr", "Kâr Marjı"]
    assert grid["total_sheets"] == ["Yıllık"]
    assert x["text_sheets"] == ["Notlar"]


def test_clean_budget_has_no_issues(tmp_path):
    x = excel_xray.to_dict(excel_xray.analyze(save(messy_workbook(errors=False), tmp_path / "c.xlsx")))
    assert x["issues"] == []


def test_flat_table_and_cross_sheet_names(tmp_path):
    wb = Workbook()
    ws = wb.active
    ws.title = "Satışlar"
    ws.append(["Bölge", "Senaryo", "Gelir"])
    for i in range(20):
        ws.append(["Ege" if i % 2 else "Marmara", "Bütçe", 100 + i])
    wo = wb.create_sheet("Özet")
    wo.append(["Bölge", "Gelir"])
    for r, b in ((2, "Ege"), (3, "Marmara")):
        wo[f"A{r}"] = b
        wo[f"B{r}"] = f'=SUMIFS(Satışlar!$C$2:$C$21,Satışlar!$A$2:$A$21,$A{r})'
    x = excel_xray.to_dict(excel_xray.analyze(save(wb, tmp_path / "f.xlsx")))
    table = next(m for m in x["models"] if m["kind"] == "table")
    assert table["dimensions"] == ["Bölge", "Senaryo"] and table["measures"] == ["Gelir"]
    rule = next(r for r in x["rules"] if r["name"] == "Gelir")
    assert rule["expr"] == "ÇOKETOPLA(Satışlar[Gelir],Satışlar[Bölge],Bölge)"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(hyper_api, "WORKBOOKS_DIR", tmp_path / "workbooks")
    monkeypatch.setattr(hyper_api, "UPLOADS_DIR", tmp_path / "uploads")
    return TestClient(app)


def test_xray_endpoint(client):
    buf = io.BytesIO()
    messy_workbook().save(buf)
    r = client.post("/api/v1/hyper/import/preview", files={"file": ("butce.xlsx", buf.getvalue())})
    assert r.status_code == 200, r.text
    r = client.post("/api/v1/hyper/import/xray", json={"upload_id": r.json()["upload_id"]})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["original_filename"] == "butce.xlsx"
    assert len(body["issues"]) == 3


def test_xray_unknown_upload(client):
    r = client.post("/api/v1/hyper/import/xray", json={"upload_id": "0" * 32})
    assert r.status_code == 404
