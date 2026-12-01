import pytest

from app.storage.formula import FormulaError, evaluate, parse, render, tokenize
from app.storage.hyperfile import HyperFile, HyperFileError


@pytest.fixture
def hf(tmp_path):
    f = HyperFile.create(tmp_path / "f.hyper")
    f.add_dimension("Şube", ["Ege", "Marmara"])
    f.add_dimension("Senaryo", ["Bütçe", "Gerçek"])
    f.add_dimension("Ölçü", ["Gelir", "Gider", "Müşteri Sayısı"])
    data = {
        ("Ege", "Bütçe"): (100, 60, 10),
        ("Ege", "Gerçek"): (90, 50, 9),
        ("Marmara", "Bütçe"): (300, 240, 20),
        ("Marmara", "Gerçek"): (280, 200, None),
    }
    cells = []
    for (sube, sen), (gelir, gider, mus) in data.items():
        for olcu, v in (("Gelir", gelir), ("Gider", gider), ("Müşteri Sayısı", mus)):
            if v is not None:
                cells.append(({"Şube": sube, "Senaryo": sen, "Ölçü": olcu}, v))
    f.set_cells(cells)
    yield f
    f.close()


# --- dil ---

NAMES = {"gelir": 1, "gider": 2, "müşteri sayısı": 3, "gelir vergisi": 4}


def calc(text, values):
    return evaluate(parse(tokenize(text, NAMES)), values.get)


def test_language_basics():
    v = {1: 100.0, 2: 60.0, 3: 10.0, 4: 5.0}
    assert calc("Gelir - Gider", v) == 40
    assert calc("=gelir-gider", v) == 40  # bastaki = ve buyuk/kucuk harf
    assert calc("(Gelir - Gider) / Gelir * 100", v) == 40
    assert calc("Gelir / Müşteri Sayısı", v) == 10  # bosluklu ad
    assert calc("Gelir Vergisi * 2", v) == 10  # en uzun ad eslesir
    assert calc("[Gelir] * 1,5", v) == 150  # koseli parantez, virgullu sayi
    assert calc("-Gider + Gelir", v) == 40


def test_language_missing_and_zero():
    assert calc("Gelir - Gider", {1: 100.0}) == 100  # eksik taraf 0
    assert calc("Gelir - Gider", {}) is None  # ikisi de yok
    assert calc("Gelir / Gider", {1: 100.0}) is None  # bolmede eksik
    assert calc("Gelir / Gider", {1: 100.0, 2: 0.0}) is None  # sifira bolme


def test_language_errors():
    for bad, msg in [("Gelir - Kar", "Bilinmeyen ad: Kar"), ("Gelir -", "eksik"), ("(Gelir", "parantez"),
                     ("Gelir Gider", "beklenmeyen"), ("", "boş"), ("Gelirler", "Bilinmeyen")]:
        with pytest.raises(FormulaError, match=msg):
            tokenize(bad, NAMES)


def test_render_uses_current_names():
    tokens = tokenize("Gelir - Gider", NAMES)
    names = {1: "Hasılat", 2: "Gider (TL)"}
    assert render(tokens, names.get) == "Hasılat - [Gider (TL)]"


# --- dosya ---

def test_formula_in_pivot(hf):
    hf.set_formula("Ölçü", "Kâr", "Gelir - Gider")
    assert hf.members("Ölçü") == ["Gelir", "Gider", "Müşteri Sayısı", "Kâr"]
    assert hf.formulas() == {"Ölçü": {"Kâr": "Gelir - Gider"}}
    p = hf.pivot(rows=["Şube"], columns=["Ölçü"], filters={"Senaryo": "Bütçe"})
    assert p["column_headers"][-1] == ["Kâr"]
    assert [r[-1] for r in p["values"]] == [40, 60]
    # Senaryo toplanirken de dogru
    p = hf.pivot(rows=["Şube"], columns=["Ölçü"])
    assert [r[-1] for r in p["values"]] == [80, 140]


def test_ratio_is_computed_after_summing(hf):
    hf.set_formula("Ölçü", "Kâr", "Gelir - Gider")
    hf.set_formula("Ölçü", "Kâr Marjı", "Kâr / Gelir * 100")
    p = hf.pivot(rows=[], columns=[], filters={"Ölçü": ["Kâr Marjı"]})
    # Toplam marj = toplam kâr / toplam gelir = 220 / 770, marjlarin toplami DEGIL
    assert p["values"][0][0] == pytest.approx(220 / 770 * 100)
    p = hf.pivot(rows=["Şube"], filters={"Ölçü": "Kâr Marjı", "Senaryo": "Bütçe"})
    assert [r[0] for r in p["values"]] == [pytest.approx(40), pytest.approx(20)]


def test_formula_on_another_dimension(hf):
    hf.set_formula("Senaryo", "Fark", "Gerçek - Bütçe")
    hf.set_formula("Ölçü", "Kâr", "Gelir - Gider")
    p = hf.pivot(rows=["Şube"], columns=["Senaryo"], filters={"Ölçü": "Kâr"})
    assert p["column_headers"] == [["Bütçe"], ["Gerçek"], ["Fark"]]
    assert p["values"] == [[40, 40, 0], [60, 80, 20]]


def test_get_cell_and_no_data(hf):
    hf.set_formula("Ölçü", "Gelir/Müşteri", "Gelir / Müşteri Sayısı")
    assert hf.get_cell({"Şube": "Ege", "Senaryo": "Bütçe", "Ölçü": "Gelir/Müşteri"}) == 10
    # Marmara Gerçek'te müşteri sayısı yok: bolme sonucu "veri yok"
    assert hf.get_cell({"Şube": "Marmara", "Senaryo": "Gerçek", "Ölçü": "Gelir/Müşteri"}) is None


def test_update_and_delete_formula(hf):
    hf.set_formula("Ölçü", "Kâr", "Gelir - Gider")
    hf.set_formula("Ölçü", "kâr", "Gelir - Gider * 2")  # ayni formul, guncelleme
    assert hf.formulas()["Ölçü"] == {"Kâr": "Gelir - Gider * 2"}
    assert hf.members("Ölçü").count("Kâr") == 1
    hf.delete_formula("Ölçü", "Kâr")
    assert "Kâr" not in hf.members("Ölçü")
    assert hf.formulas() == {}


def test_formula_rules(hf):
    with pytest.raises(HyperFileError, match="verisi olan"):
        hf.set_formula("Ölçü", "Gelir", "Gider * 2")
    with pytest.raises(HyperFileError, match="Bilinmeyen ad"):
        hf.set_formula("Ölçü", "Kâr", "Gelir - Vergi")
    hf.set_formula("Ölçü", "Kâr", "Gelir - Gider")
    with pytest.raises(HyperFileError, match="kendine"):
        hf.set_formula("Ölçü", "Kâr", "Kâr + 1")
    hf.set_formula("Ölçü", "Marj", "Kâr / Gelir")
    with pytest.raises(HyperFileError, match="kendine"):
        hf.set_formula("Ölçü", "Kâr", "Marj * Gelir")  # dolayli dongu
    with pytest.raises(HyperFileError, match="formül değil"):
        hf.delete_formula("Ölçü", "Gelir")


def test_formula_cells_cannot_be_written(hf):
    hf.set_formula("Ölçü", "Kâr", "Gelir - Gider")
    with pytest.raises(HyperFileError, match="hesaplanır"):
        hf.set_cell({"Şube": "Ege", "Senaryo": "Bütçe", "Ölçü": "Kâr"}, 5)


def test_referenced_member_is_protected_and_rename_is_safe(hf):
    hf.set_formula("Ölçü", "Kâr", "Gelir - Gider")
    with pytest.raises(HyperFileError, match="formüllerde kullanılıyor"):
        hf.delete_member("Ölçü", "Gider")
    hf.rename_member("Ölçü", "Gelir", "Hasılat")
    assert hf.formulas()["Ölçü"]["Kâr"] == "Hasılat - Gider"
    assert hf.get_cell({"Şube": "Ege", "Senaryo": "Bütçe", "Ölçü": "Kâr"}) == 40


def test_formulas_survive_reopen_and_old_files_upgrade(tmp_path):
    path = tmp_path / "old.hyper"
    with HyperFile.create(path) as f:
        f.add_dimension("Ölçü", ["A", "B"])
        f.set_cells([({"Ölçü": "A"}, 2), ({"Ölçü": "B"}, 3)])
        f._con.execute("DROP TABLE hs_formulas")  # formulden onceki dosya gibi
    with HyperFile.open(path) as f:
        f.set_formula("Ölçü", "C", "A * B")
    with HyperFile.open(path) as f:
        assert f.get_cell({"Ölçü": "C"}) == 6
