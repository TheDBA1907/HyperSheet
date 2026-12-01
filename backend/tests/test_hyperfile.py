import pytest

from app.storage.hyperfile import HyperFile, HyperFileError


@pytest.fixture
def hf(tmp_path):
    f = HyperFile.create(tmp_path / "test.hyper")
    f.add_dimension("Olcu", ["Gelir", "Gider"])
    f.add_dimension("Ay", ["Ocak", "Subat", "Mart"])
    yield f
    f.close()


def test_write_read_and_reopen(tmp_path):
    path = tmp_path / "a.hyper"
    with HyperFile.create(path) as f:
        f.add_dimension("Ay", ["Ocak", "Subat"])
        f.set_cell({"Ay": "Ocak"}, 100)
    with HyperFile.open(path) as f:
        assert f.get_cell({"Ay": "Ocak"}) == 100
        assert f.dimensions() == [{"name": "Ay", "members": ["Ocak", "Subat"]}]


def test_no_data_is_not_zero(hf):
    hf.set_cell({"Olcu": "Gelir", "Ay": "Ocak"}, 0)
    assert hf.get_cell({"Olcu": "Gelir", "Ay": "Ocak"}) == 0
    assert hf.get_cell({"Olcu": "Gelir", "Ay": "Subat"}) is None
    p = hf.pivot(rows=["Olcu"], columns=["Ay"])
    assert p["values"][0] == [0, None, None]


def test_overwrite_and_clear(hf):
    c = {"Olcu": "Gelir", "Ay": "Ocak"}
    hf.set_cell(c, 1)
    hf.set_cell(c, 2)
    assert hf.get_cell(c) == 2
    assert hf.pivot(rows=[])["values"] == [[2]]  # tek hucre, cift kayit yok
    hf.set_cell(c, None)
    assert hf.get_cell(c) is None


def test_bulk_last_value_wins(hf):
    c = {"Olcu": "Gelir", "Ay": "Ocak"}
    hf.set_cells([(c, 1), (c, 5), ({"Olcu": "Gider", "Ay": "Ocak"}, 3)])
    assert hf.get_cell(c) == 5
    assert hf.pivot(rows=[])["values"] == [[8]]


def test_missing_dimension_rejected(hf):
    with pytest.raises(HyperFileError, match="eksik boyut"):
        hf.set_cell({"Olcu": "Gelir"}, 1)


def test_pivot_and_filters(hf):
    hf.set_cells([
        ({"Olcu": "Gelir", "Ay": "Ocak"}, 100),
        ({"Olcu": "Gelir", "Ay": "Subat"}, 120),
        ({"Olcu": "Gider", "Ay": "Ocak"}, 60),
    ])
    p = hf.pivot(rows=["Ay"], columns=["Olcu"])
    assert p["row_headers"] == [["Ocak"], ["Subat"], ["Mart"]]
    assert p["column_headers"] == [["Gelir"], ["Gider"]]
    assert p["values"] == [[100, 60], [120, None], [None, None]]
    # Ay toplanir
    assert hf.pivot(rows=["Olcu"])["values"] == [[220], [60]]
    # Filtre
    assert hf.pivot(rows=["Olcu"], filters={"Ay": "Ocak"})["values"] == [[100], [60]]
    with pytest.raises(HyperFileError):
        hf.pivot(rows=["Ay"], columns=["Ay"])


def test_add_dimension_mid_work_keeps_data(hf):
    hf.set_cell({"Olcu": "Gelir", "Ay": "Ocak"}, 100)
    with pytest.raises(HyperFileError, match="en az bir eleman"):
        hf.add_dimension("Senaryo")
    hf.add_dimension("Senaryo", ["Gercek", "Butce"])
    # Eski veri ilk elemana yerlesti
    assert hf.get_cell({"Olcu": "Gelir", "Ay": "Ocak", "Senaryo": "Gercek"}) == 100
    assert hf.get_cell({"Olcu": "Gelir", "Ay": "Ocak", "Senaryo": "Butce"}) is None
    hf.set_cell({"Olcu": "Gelir", "Ay": "Ocak", "Senaryo": "Butce"}, 90)
    assert hf.pivot(rows=["Senaryo"], filters={"Olcu": "Gelir"})["values"] == [[100], [90]]


def test_delete_member_removes_everywhere(hf):
    hf.set_cells([
        ({"Olcu": "Gelir", "Ay": "Ocak"}, 100),
        ({"Olcu": "Gider", "Ay": "Ocak"}, 60),
        ({"Olcu": "Gelir", "Ay": "Subat"}, 120),
    ])
    hf.delete_member("Ay", "Ocak")
    assert hf.members("Ay") == ["Subat", "Mart"]
    assert hf.pivot(rows=[])["values"] == [[120]]


def test_delete_dimension_keeps_chosen_member(hf):
    hf.set_cells([
        ({"Olcu": "Gelir", "Ay": "Ocak"}, 100),
        ({"Olcu": "Gelir", "Ay": "Subat"}, 120),
    ])
    with pytest.raises(HyperFileError, match="keep_member"):
        hf.delete_dimension("Ay")
    hf.delete_dimension("Ay", keep_member="Subat")
    assert [d["name"] for d in hf.dimensions()] == ["Olcu"]
    assert hf.get_cell({"Olcu": "Gelir"}) == 120


def test_rename_is_metadata_only(hf):
    hf.set_cell({"Olcu": "Gelir", "Ay": "Ocak"}, 100)
    hf.rename_dimension("Ay", "Donem")
    hf.rename_member("Donem", "Ocak", "Ocak 2026")
    assert hf.get_cell({"Olcu": "Gelir", "Donem": "Ocak 2026"}) == 100


def test_duplicate_names_rejected(hf):
    with pytest.raises(HyperFileError):
        hf.add_dimension("ay", ["x"])  # buyuk/kucuk harf farki fark etmez
    with pytest.raises(HyperFileError):
        hf.add_member("Ay", "ocak")


def test_failed_operation_rolls_back(hf):
    hf.set_cell({"Olcu": "Gelir", "Ay": "Ocak"}, 100)
    with pytest.raises(HyperFileError):
        hf.set_cells([({"Olcu": "Gelir", "Ay": "Subat"}, 1), ({"Olcu": "Gelir", "Ay": "Yok"}, 2)])
    assert hf.get_cell({"Olcu": "Gelir", "Ay": "Subat"}) is None


def test_open_rejects_other_files(tmp_path):
    import duckdb
    p = tmp_path / "other.duckdb"
    duckdb.connect(str(p)).close()
    with pytest.raises(HyperFileError, match="HyperSheet dosyasi degil"):
        HyperFile.open(p)


def test_insert_member_before(hf):
    hf.add_member("Ay", "Nisan")
    hf.add_member("Ay", "Ara", before="Subat")
    assert hf.members("Ay") == ["Ocak", "Ara", "Subat", "Mart", "Nisan"]
    with pytest.raises(HyperFileError):
        hf.add_member("Ay", "x", before="Yok")


def test_member_usage_and_last_member(hf):
    hf.set_cells([({"Olcu": "Gelir", "Ay": "Ocak"}, 1), ({"Olcu": "Gider", "Ay": "Ocak"}, 2)])
    assert hf.member_usage("Ay", "Ocak") == {"cells": 2, "is_formula": False, "used_by": [], "last_member": False}
    hf.delete_member("Ay", "Subat")
    hf.delete_member("Ay", "Mart")
    with pytest.raises(HyperFileError, match="son elemanı"):
        hf.delete_member("Ay", "Ocak")
