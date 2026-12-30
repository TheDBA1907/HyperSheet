"""Ölçü boyutunun adı "Measures": yeni dosyada ve eskiden "Ölçü" adıyla kaydedilmiş dosyada."""
import json

import pytest
from fastapi.testclient import TestClient

from app.api.v1 import hyper as hyper_api
from app.local_app import create_local_app
from app.storage.hyperfile import HyperFile


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(hyper_api, "WORKBOOKS_DIR", tmp_path)
    return TestClient(create_local_app())


def old_file(path, extra=None):
    with HyperFile.create(path) as f:
        f.add_dimension("Şehir", ["Ankara", "İzmir"])
        if extra:
            f.add_dimension(extra, ["x"])
        f.add_dimension("Ölçü", ["Satış", "Kâr", "Oran"])
        rest = {extra: "x"} if extra else {}
        f.set_cells([({"Şehir": c, "Ölçü": m, **rest}, v) for c, m, v in [
            ("Ankara", "Satış", 100.0), ("Ankara", "Kâr", 30.0), ("İzmir", "Satış", 300.0), ("İzmir", "Kâr", 30.0),
            ("Ankara", "Oran", 1.0), ("İzmir", "Oran", 3.0)]])
        f.set_formula("Ölçü", "Marj", "Kâr / Satış")
        f.set_totals("Ölçü", {"Oran": "average"})
        f.set_meta("measure_dimension", "Ölçü")
        f.set_meta("formats", json.dumps({
            "members": {"Ölçü": {"Satış": "center"}}, "dims": {"Ölçü": "left"}, "numbers": {"Ölçü": {"Marj": "pct1"}},
            "styles": {"Ölçü": {"Satış": {"b": True}}}, "cond": {"Ölçü": {"Kâr": [{"op": "gt", "v": 1, "s": "red"}]}}}))
        f.set_meta("layout", json.dumps({"rows": ["Şehir"], "columns": ["Ölçü"], "filterDims": ["Ölçü"],
                                         "filters": {"Ölçü": ["Satış", "Marj", "Oran"]}}))
        return f.pivot(rows=["Şehir"], columns=["Ölçü"])


def test_an_existing_workbook_says_measures_and_keeps_its_numbers(client, tmp_path):
    before = old_file(tmp_path / "eski.hyper")
    for _ in range(2):      # opening it again changes nothing more
        m = client.get("/api/v1/hyper/files/eski/model").json()
        assert m["measure_dimension"] == "Measures"
        assert [d["name"] for d in m["dimensions"]] == ["Şehir", "Measures"]
        assert m["formulas"] == {"Measures": {"Marj": "Kâr / Satış"}} and m["totals"] == {"Oran": "average"}
        assert {k: list(v) for k, v in m["formats"].items()} == {k: ["Measures"] for k in ("members", "dims", "numbers", "styles", "cond")}
        assert m["formats"]["numbers"]["Measures"] == {"Marj": "pct1"}
        assert m["layout"] == {"rows": ["Şehir"], "columns": ["Measures"], "filterDims": ["Measures"],
                               "filters": {"Measures": ["Satış", "Marj", "Oran"]}}
    after = client.post("/api/v1/hyper/files/eski/pivot", json={"rows": ["Şehir"], "columns": ["Measures"]}).json()
    assert after == before


def test_a_dimension_that_is_already_called_measures_is_not_touched(client, tmp_path):
    old_file(tmp_path / "a.hyper", extra="measures")
    m = client.get("/api/v1/hyper/files/a/model").json()
    assert m["measure_dimension"] == "Measure names"
    assert [d["name"] for d in m["dimensions"]] == ["Şehir", "measures", "Measure names"]


def test_a_name_from_the_users_own_table_stays(client, tmp_path):
    with HyperFile.create(tmp_path / "k.hyper") as f:
        f.add_dimension("Kalem", ["Kira"])
        f.set_meta("measure_dimension", "Kalem")
    assert client.get("/api/v1/hyper/files/k/model").json()["measure_dimension"] == "Kalem"
