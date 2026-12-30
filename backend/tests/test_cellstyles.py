"""Hücre biçimleri: kalın / italik / renk / dolgu / kenarlık ve koşullu biçim.

Workbook'ta biçim elemana bağlı (formats.styles / formats.cond); Workbench'ten Excel'e,
Excel'den (röntgen) ölçüye taşınır; dışa aktarılan Excel'de görünür."""
import io
import json

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Border, Font, PatternFill, Side

from app.services import cellstyles, workbench, xray_import
from app.storage.hyperfile import HyperFile
from tests.test_hyper_api import client, import_file  # noqa: F401  (fixture)


def test_clean_style_and_rule():
    assert cellstyles.clean_style({"b": True, "i": False, "c": "red", "f": "yellow", "bd": "lbt"}) == \
        {"b": True, "c": "red", "f": "yellow", "bd": "tbl"}
    for bad in ({"c": "pink"}, {"f": "#fff"}, {"bd": "x"}, {"u": True}):
        with pytest.raises(cellstyles.StyleError):
            cellstyles.clean_style(bad)
    assert cellstyles.clean_rule({"op": "between", "v": "2", "v2": 1, "s": "green"}) == \
        {"op": "between", "v": 2.0, "v2": 1.0, "s": "green"}
    with pytest.raises(cellstyles.StyleError):
        cellstyles.clean_rule({"op": "gt", "s": "red"})            # no value
    assert cellstyles.matches({"op": "between", "v": 2, "v2": 1}, 1.5)
    assert cellstyles.matches({"op": "neg"}, -1) and not cellstyles.matches({"op": "neg"}, None)


def test_formats_api_styles(client):  # noqa: F811
    import_file(client)
    body = {"styles": {"Measures": {"Gelir": {"b": True, "f": "yellow", "bd": "b"}}},
            "cond": {"Measures": {"Gider": [{"op": "gt", "v": 100, "s": "red"}]}}}
    r = client.put("/api/v1/hyper/files/test/formats", json=body)
    assert r.status_code == 200, r.text
    saved = client.get("/api/v1/hyper/files/test/model").json()["formats"]
    assert saved["styles"] == body["styles"]
    assert saved["cond"]["Measures"]["Gider"] == [{"op": "gt", "v": 100.0, "s": "red"}]
    assert client.put("/api/v1/hyper/files/test/formats",
                      json={"styles": {"Measures": {"Gelir": {"c": "pink"}}}}).status_code == 400
    # empty styles are dropped
    r = client.put("/api/v1/hyper/files/test/formats", json={"styles": {"Measures": {"Gelir": {}}}}).json()
    assert "styles" not in r


def test_workbench_styles_reach_the_measure(tmp_path):
    rows = [["Kalem", "Ocak 2026", "Şubat 2026"],
            ["Gelir", "100", "120"],
            ["Gider", "60", "90"],
            ["Kâr", "=B2-B3", "=C2-C3"]]
    path = tmp_path / "w.xlsx"
    workbench.write_xlsx(rows, path, "W", {}, {"3,0": {"b": True, "bd": "t"}, "0,1": {"f": "blue"}},
                         {"3,1": [{"op": "lt", "v": 40, "s": "red"}]})
    ws = load_workbook(path)["W"]
    assert ws["A4"].font.b and ws["A4"].border.top.style == "thin"
    assert ws["B1"].fill.fgColor.rgb.endswith("DDEBF7")
    out = tmp_path / "w.hyper"
    xray_import.import_grid(path, out, "Ay")
    with HyperFile.open(out) as f:
        fmt = json.loads(f.get_meta("formats"))
        dim = f.get_meta("measure_dimension")
    assert fmt["styles"][dim]["Kâr"] == {"b": True, "bd": "t"}
    assert fmt["cond"][dim]["Kâr"] == [{"op": "lt", "v": 40.0, "s": "red"}]


def test_excel_styles_are_read(tmp_path):
    wb = Workbook()
    ws = wb.active
    ws.append(["Kalem", "Marmara", "Ege"])
    ws.append(["Gelir", 1000, 800])
    ws.append(["Gider", 600, 500])
    ws.append(["Toplam", "=B2-B3", "=C2-C3"])
    ws["A4"].font = Font(bold=True, italic=True, color="FF0000")
    ws["A4"].fill = PatternFill("solid", fgColor="FFFF00")
    ws["A4"].border = Border(top=Side(style="thin"))
    src = tmp_path / "b.xlsx"
    wb.save(src)
    out = tmp_path / "b.hyper"
    xray_import.import_grid(src, out, "Bölge")
    with HyperFile.open(out) as f:
        fmt = json.loads(f.get_meta("formats"))
        dim = f.get_meta("measure_dimension")
    st = fmt["styles"][dim]["Toplam"]
    assert st["b"] and st["i"] and st["c"] == "red" and st["bd"] == "t"
    assert "f" not in st or st["f"] in cellstyles.FILLS   # pure yellow is far from the soft palette


def test_export_carries_styles(client):  # noqa: F811
    import_file(client)
    client.put("/api/v1/hyper/files/test/formats", json={
        "styles": {"Measures": {"Gelir": {"b": True, "f": "green"}}},
        "cond": {"Measures": {"Gider": [{"op": "gt", "v": -1e18, "s": "yellow"}]}},
        "numbers": {"Measures": {"Gelir": "k"}},
    })
    r = client.post("/api/v1/hyper/files/test/export",
                    json={"rows": ["Bölge"], "columns": ["Measures"], "filters": {}})
    assert r.status_code == 200, r.text
    ws = load_workbook(io.BytesIO(r.content)).active
    heads = {ws.cell(row=5, column=c).value: c for c in range(2, 8)}
    gelir = ws.cell(row=6, column=heads["Gelir"])
    gider = ws.cell(row=6, column=heads["Gider"])
    assert gelir.font.b and gelir.fill.fgColor.rgb.endswith("E2EFDA")
    assert gider.fill.fgColor.rgb.endswith("FFEB9C")
