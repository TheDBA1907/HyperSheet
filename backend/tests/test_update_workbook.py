"""Yeni veriyle güncelleme: kitabın formülleri, biçimleri ve düzeni kalır, veri değişir."""
import json

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook

import app.api.v1.hyper as hyper_api
from app.local_app import create_local_app
from app.storage.hyperfile import HyperFile

API = "/api/v1/hyper"
HEAD = ["Ay", "Şehir", "Satış", "Gider"]
JAN = [["Ocak 2026", "Van", 100, 40], ["Ocak 2026", "Muş", 200, 90]]
FEB = [["Şubat 2026", "Van", 110, 50], ["Şubat 2026", "Bitlis", 70, 30]]


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setattr(hyper_api, "WORKBOOKS_DIR", tmp_path / "wb")
    monkeypatch.setattr(hyper_api, "UPLOADS_DIR", tmp_path / "up")
    return TestClient(create_local_app())


def paste(api, rows):
    """Workbench -> Make a Model"""
    r = api.post(f"{API}/import/workbench", json={"name": "Yeni", "rows": rows})
    assert r.status_code == 200, r.text
    return r.json()


def upload(api, tmp_path, rows, fmt=None):
    """Import data"""
    wb = Workbook()
    for row in rows:
        wb.active.append(row)
    for col, code in (fmt or {}).items():
        for cell in wb.active[col][1:]:
            cell.number_format = code
    wb.save(tmp_path / "new.xlsx")
    r = api.post(f"{API}/import/preview", files={"file": ("new.xlsx", (tmp_path / "new.xlsx").read_bytes())})
    assert r.status_code == 200, r.text
    return r.json()


def create(api, preview, name="Kitap", **change):
    cols = [{k: {**c, **change.get(c["name"], {})}[k] for k in ("name", "role", "type", "total")} for c in preview["columns"]]
    r = api.post(f"{API}/import/commit", json={"upload_id": preview["upload_id"], "sheet": preview["sheet"], "name": name,
                                               "header_row": preview["header_row"], "columns": cols})
    assert r.status_code == 200, r.text


def update(api, preview, name="Kitap", ok=True, **options):
    """As the window does it: the plan, then the update"""
    plan = api.post(f"{API}/files/{name}/update/plan", json={"columns": [c["name"] for c in preview["columns"]]})
    if plan.status_code == 200:
        types = {c["name"]: c["types"].get(plan.json()["columns"][c["name"]]["role"], "text") for c in preview["columns"]}
        r = api.post(f"{API}/files/{name}/update", json={"upload_id": preview["upload_id"], "sheet": preview["sheet"],
                                                         "header_row": preview["header_row"], "types": types, **options})
    else:
        r = plan
    assert (r.status_code == 200) == ok, r.text
    return r.json() if ok else r.json()["detail"]


def values(api, rows, columns=(), name="Kitap", **filters):
    r = api.post(f"{API}/files/{name}/pivot", json={"rows": rows, "columns": list(columns), "filters": filters}).json()
    return {tuple(h): v[0] if not columns else v for h, v in zip(r["row_headers"], r["values"])}


def model(api, name="Kitap"):
    return api.get(f"{API}/files/{name}/model").json()


def members(api, dim, name="Kitap"):
    return next(d["members"] for d in model(api, name)["dimensions"] if d["name"] == dim)


def dress(api):
    """A formula, a number format and a layout made by the user"""
    assert api.post(f"{API}/files/Kitap/formulas", json={"dimension": "Measures", "name": "Kâr", "expression": "Satış - Gider"}).status_code == 200
    formats = {**model(api)["formats"], "numbers": {"Measures": {"Kâr": "try2"}}}
    assert api.put(f"{API}/files/Kitap/formats", json=formats).status_code == 200
    layout = {"rows": ["Şehir"], "columns": ["Measures"], "filterDims": [], "filters": {}}
    assert api.put(f"{API}/files/Kitap/layout", json=layout).status_code == 200


def kept(api):
    m = model(api)
    return m["formulas"], m["formats"], m["layout"], m["totals"]


def test_next_month_is_added_and_the_rest_stays(api):
    create(api, paste(api, [HEAD, *JAN]))
    dress(api)
    before = kept(api)
    assert members(api, "Ay") == ["2026-01-01"]                 # on the calendar
    r = update(api, paste(api, [HEAD, *FEB]))
    assert r["added"] == {"Ay": ["Şubat 2026"], "Şehir": ["Bitlis"]} and r["source_rows"] == 2 and r["cells"] == 4
    assert kept(api) == before
    assert model(api)["date_dimensions"][0]["grain"] == "Month"
    assert values(api, ["Ay"], Measures=["Kâr"]) == {("2026-01-01",): 170, ("2026-02-01",): 100}
    assert values(api, ["Şehir"], Measures=["Satış"]) == {("Van",): 210, ("Muş",): 200, ("Bitlis",): 70}


def test_same_data_twice_is_not_doubled(api):
    create(api, paste(api, [HEAD, *JAN]))
    for _ in range(2):
        update(api, paste(api, [HEAD, *JAN, *FEB]))
    assert values(api, ["Ay"], Measures=["Satış"]) == {("2026-01-01",): 300, ("2026-02-01",): 180}


def test_replace_takes_the_old_numbers_away_but_not_the_formula(api):
    create(api, paste(api, [HEAD, *JAN]))
    dress(api)
    before = kept(api)
    update(api, paste(api, [HEAD, *FEB]), mode="replace")
    assert kept(api) == before
    assert values(api, ["Şehir"], Measures=["Kâr"]) == {("Van",): 60, ("Muş",): None, ("Bitlis",): 40}


def test_measure_that_is_not_in_the_file_stays_also_with_replace(api):
    create(api, paste(api, [HEAD, *JAN]))
    r = api.post(f"{API}/files/Kitap/update/plan", json={"columns": ["Ay", "Şehir", "Satış", "Not"]}).json()
    assert r["missing_measures"] == ["Gider"] and r["new_columns"] == ["Not"]
    update(api, paste(api, [["Ay", "Şehir", "Satış"], ["Ocak 2026", "Van", 5]]), mode="replace")
    assert values(api, ["Measures"]) == {("Satış",): 5, ("Gider",): 130}


def test_columns_in_another_order_and_case(api):
    create(api, paste(api, [HEAD, *JAN]))
    update(api, paste(api, [["satış", "GIDER".replace("I", "i"), "şehir", "ay"], [7, 3, "van", "Ocak 2026"]]))
    assert members(api, "Şehir") == ["Van", "Muş"]
    assert values(api, ["Şehir"], Measures=["Satış"]) == {("Van",): 7, ("Muş",): 200}


def test_calculated_column_is_left_out(api):
    create(api, paste(api, [HEAD, *JAN]))
    dress(api)
    p = paste(api, [HEAD + ["Kâr"], ["Şubat 2026", "Van", 110, 50, 999]])
    plan = api.post(f"{API}/files/Kitap/update/plan", json={"columns": HEAD + ["Kâr"]}).json()
    assert plan["calculated"] == ["Kâr"] and plan["new_columns"] == []
    update(api, p)
    assert values(api, ["Ay"], Measures=["Kâr"])[("2026-02-01",)] == 60


def test_dimension_added_in_hypersheet_is_asked(api):
    create(api, paste(api, [HEAD, *JAN]))
    assert api.post(f"{API}/files/Kitap/dimensions", json={"name": "Senaryo", "members": ["Gerçek", "Bütçe"], "existing": "copy"}).status_code == 200
    p = paste(api, [HEAD, *FEB])
    assert "Senaryo" in update(api, p, ok=False)
    update(api, p, mode="replace", place={"Senaryo": "Gerçek"})
    assert values(api, ["Senaryo"], Measures=["Satış"]) == {("Gerçek",): 180, ("Bütçe",): 300}     # the budget is not touched


def test_refused_updates_change_nothing(api, tmp_path):
    create(api, upload(api, tmp_path, [["Tarih", "Şehir", "Satış"], ["15.01.2026", "Van", 1]]))
    before = (hyper_api.WORKBOOKS_DIR / "Kitap.hyper").read_bytes()
    assert "'Şehir'" in update(api, upload(api, tmp_path, [["Tarih", "Il", "Satış"], ["15.02.2026", "Van", 1]]), ok=False)
    assert "different" in update(api, upload(api, tmp_path, [["Tarih", "Şehir", "Ciro"], ["15.02.2026", "Van", 1]]), ok=False)
    # half a date would take Year / Month away from the workbook
    assert "Toplam" in update(api, upload(api, tmp_path, [["Tarih", "Şehir", "Satış"], ["15.02.2026", "Van", 1], ["Toplam", "Van", 1]]),
                              ok=False, mode="replace")
    assert values(api, ["Tarih"]) == {("2026-01-15",): 1}
    assert len(before) and [p.name for p in hyper_api.WORKBOOKS_DIR.iterdir()] == ["Kitap.hyper"]


def test_dates_stay_in_order_and_are_read_as_the_first_time(api, tmp_path):
    head = ["Tarih", "Satış"]
    create(api, upload(api, tmp_path, [head, ["01/20/2026", 1], ["03/25/2026", 1]]))       # month first: proven
    update(api, upload(api, tmp_path, [head, ["02/03/2026", 5]]))                            # alone it would be 2 March
    assert members(api, "Tarih") == ["2026-01-20", "2026-02-03", "2026-03-25"]


def test_month_without_a_year(api):
    create(api, paste(api, [HEAD, *JAN]))
    r = update(api, paste(api, [HEAD, ["Şubat", "Van", 1, 1]]))
    assert r["assumed_year"] == 2026 and members(api, "Ay") == ["2026-01-01", "2026-02-01"]
    update(api, paste(api, [HEAD, ["Ocak 2027", "Van", 1, 1]]))
    assert "no year" in update(api, paste(api, [HEAD, ["Mart", "Van", 1, 1]]), ok=False)


def test_two_names_for_one_month_are_added_up(api):
    create(api, paste(api, [HEAD, *JAN]))
    update(api, paste(api, [HEAD, ["Şubat 2026", "Van", 1, 1], ["Feb 2026", "Van", 2, 1]]))
    assert values(api, ["Ay"], Measures=["Satış"])[("2026-02-01",)] == 3


def test_average_and_percent_fit_the_old_numbers(api, tmp_path):
    head = ["Şehir", "İskonto"]
    create(api, upload(api, tmp_path, [head, ["Van", 0.1], ["Van", 0.2], ["Muş", 0.3]], {"B": "0%"}))
    update(api, upload(api, tmp_path, [head, ["Van", 40]]))        # 40 for 40%
    assert model(api)["totals"] == {"İskonto": "average"}
    got = values(api, ["Şehir"])
    assert got == {("Van",): pytest.approx(0.4), ("Muş",): pytest.approx(0.3)}
    with HyperFile.open(hyper_api.WORKBOOKS_DIR / "Kitap.hyper") as f:      # Van: one row now, not two
        assert f._con.execute("SELECT count(*) FROM hs_cells WHERE n > 1").fetchone()[0] == 0


def test_new_items_behind_a_filter_are_reported(api):
    create(api, paste(api, [HEAD, *JAN]))
    api.put(f"{API}/files/Kitap/layout", json={"rows": ["Şehir"], "columns": ["Measures"], "filterDims": ["Ay › Month"],
                                               "filters": {"Ay › Month": ["Ocak 2026"]}})
    assert update(api, paste(api, [HEAD, *JAN]))["hidden_by_filter"] == []
    assert update(api, paste(api, [HEAD, *FEB]))["hidden_by_filter"] == ["Ay › Month"]


def test_workbook_from_before_this_feature(api):
    create(api, paste(api, [HEAD, *JAN]))
    with HyperFile.open(hyper_api.WORKBOOKS_DIR / "Kitap.hyper") as f:
        f.set_meta("import_columns", None)
    update(api, paste(api, [HEAD, *FEB]))
    assert values(api, ["Ay"], Measures=["Satış"]) == {("2026-01-01",): 300, ("2026-02-01",): 180}
