"""Compare: geçen yıl, geçen ay, yıl başından bugüne. Yıl ve Ay ayrı sütunlar, ay adları Türkçe."""
import pytest

from app.storage.formula import FormulaError, render, tokenize
from app.storage.hyperfile import HyperFile, HyperFileError

M = "Measures"
AYLAR = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran",
         "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]


def gelir(yil, ay, urun):
    return (yil - 2020) * 100 + ay * (3 if urun == "A" else 7)


def total(yil, aylar, urunler="AB"):
    return sum(gelir(yil, a, u) for a in aylar for u in urunler)


@pytest.fixture
def book(tmp_path):
    """2024 ve 2025 tam, 2026 Mart'a kadar. Fiyat ortalama, Stok toplanmaz."""
    with HyperFile.create(tmp_path / "c.hyper") as f:
        f.add_dimension("Ürün", ["A", "B"])
        f.add_dimension("Yıl", ["2024", "2025", "2026"])
        f.add_dimension("Ay", AYLAR)
        f.add_dimension(M, ["Gelir", "Gider", "Fiyat", "Stok"])
        cells = []
        for u in "AB":
            for y in (2024, 2025, 2026):
                for a in range(1, 13 if y < 2026 else 4):
                    for m, v in (("Gelir", gelir(y, a, u)), ("Gider", 50), ("Fiyat", y - 2020 + a), ("Stok", a)):
                        cells.append(({"Ürün": u, "Yıl": str(y), "Ay": AYLAR[a - 1], M: m}, v))
        f.set_cells(cells)
        f.set_totals(M, {"Fiyat": "average", "Stok": "none"})
        f.set_meta("measure_dimension", M)
        for name, kind in (("PY", "PY"), ("YoY", "YOY"), ("PM", "PM"), ("MoM", "MOM"), ("YTD", "YTD")):
            f.set_formula(M, f"Gelir {name}", f"{kind}([Gelir])")
        yield f


def table(f, measure, rows, columns=(), **filters):
    p = f.pivot(rows=rows, columns=list(columns) + [M], filters={**filters, M: ["Gelir", measure]})
    keep = [i for i, h in enumerate(p["column_headers"]) if h[-1] == measure]
    out = {(*r, *p["column_headers"][i][:-1]): line[i] for r, line in zip(p["row_headers"], p["values"]) for i in keep}
    g = p["grand_total"]["values"][0]
    out["total"] = [g[i] for i in keep]
    return out


def test_year_and_month_columns_are_found(book):
    assert book.time_dimensions() == {"year": "Yıl", "month": "Ay"}


def test_by_month(book):
    f = book
    py = table(f, "Gelir PY", ["Yıl", "Ay"])
    assert py["2025", "Mart"] == total(2024, [3])
    assert py["2024", "Mart"] is None                       # 2023 yok
    pm = table(f, "Gelir PM", ["Yıl", "Ay"])
    assert pm["2025", "Mart"] == total(2025, [2])
    assert pm["2025", "Ocak"] == total(2024, [12])          # Ocak'tan önce geçen yılın Aralık'ı
    assert pm["2024", "Ocak"] is None
    ytd = table(f, "Gelir YTD", ["Yıl", "Ay"])
    assert ytd["2025", "Mart"] == total(2025, [1, 2, 3])
    assert ytd["2025", "Ocak"] == total(2025, [1])          # yıl başında sıfırlanır
    yoy = table(f, "Gelir YoY", ["Yıl", "Ay"])
    assert yoy["2026", "Mart"] == pytest.approx(total(2026, [3]) / total(2025, [3]) - 1)
    mom = table(f, "Gelir MoM", ["Yıl", "Ay"])
    assert mom["2025", "Ocak"] == pytest.approx(total(2025, [1]) / total(2024, [12]) - 1)


def test_an_unfinished_year_is_compared_with_the_same_months(book):
    py = table(book, "Gelir PY", ["Yıl"])
    assert py["2025",] == total(2024, range(1, 13))
    assert py["2026",] == total(2025, [1, 2, 3])            # bütün 2025 değil
    assert table(book, "Gelir YoY", ["Yıl"])["2026",] == pytest.approx(
        total(2026, [1, 2, 3]) / total(2025, [1, 2, 3]) - 1)
    months = table(book, "Gelir PY", ["Ay"], ["Yıl"])
    assert months["Nisan", "2026"] is None                  # aylar yılın toplamını verir
    assert months["total"] == [None, total(2024, range(1, 13)), total(2025, [1, 2, 3])]
    assert table(book, "Gelir YTD", ["Ay"], ["Yıl"])["Nisan", "2026"] is None


def test_last_year_is_found_though_only_this_year_is_picked(book):
    got = table(book, "Gelir PY", ["Ürün"], Yıl=["2026"])
    assert got["A",] == total(2025, [1, 2, 3], "A")
    assert got["total"] == [total(2025, [1, 2, 3])]
    got = table(book, "Gelir PM", ["Ürün"], Yıl=["2026"], Ay=["Ocak"])
    assert got["B",] == total(2025, [12], "B")
    assert table(book, "Gelir PY", ["Yıl"], Ürün=["A"])["2025",] == total(2024, range(1, 13), "A")
    assert table(book, "Gelir PY", ["Yıl"], Ay=["Şubat", "Mart"])["2026",] == total(2025, [2, 3])


def test_no_number_when_the_period_is_not_known(book):
    assert table(book, "Gelir PY", ["Ürün"])["A",] is None              # hangi yıl?
    assert table(book, "Gelir PY", ["Yıl"])["total"] == [None]
    assert table(book, "Gelir PM", ["Yıl"])["2025",] is None            # hangi ay?


def test_subtotals_of_groups(book):
    p = book.pivot(rows=["Yıl", "Ürün"], columns=[M], filters={M: ["Gelir PY"]})
    assert p["row_headers"][:2] == [["2024", "A"], ["2024", "B"]]       # yalnız karşılaştırma seçili olsa da
    subs = {h[0]: v[0] for h, v in zip(p["row_subtotals"][0]["row_headers"], p["row_subtotals"][0]["values"])}
    assert subs == {"2025": total(2024, range(1, 13)), "2026": total(2025, [1, 2, 3])}


def test_average_no_total_and_formula_measures(book):
    book.set_formula(M, "Kâr", "Gelir - Gider")
    book.set_formula(M, "Marj", "Kâr / Gelir")
    for name in ("Fiyat", "Stok", "Marj"):
        book.set_formula(M, f"{name} PY", f"PY({name})")
    assert table(book, "Fiyat PY", ["Yıl"])["2026",] == pytest.approx(5 + 2)     # Ocak-Mart ortalaması
    assert table(book, "Stok PY", ["Yıl"])["2026",] is None
    assert table(book, "Stok PY", ["Yıl", "Ay"], Ürün=["A"])["2026", "Mart"] == 3
    g = total(2025, [1, 2, 3])
    assert table(book, "Marj PY", ["Yıl"])["2026",] == pytest.approx((g - 300) / g)
    book.set_formula(M, "Fark", "Gelir - Gelir PY")
    assert table(book, "Fark", ["Yıl"])["2026",] == total(2026, [1, 2, 3]) - g


def test_a_product_without_a_sale_still_has_that_month(book):
    book.set_cell({"Ürün": "A", "Yıl": "2026", "Ay": "Mart", M: "Gelir"}, None)
    assert table(book, "Gelir PY", ["Ürün"], Yıl=["2026"])["A",] == total(2025, [1, 2, 3], "A")


def test_no_ratio_when_last_year_is_not_complete(book):
    for u in "AB":
        book.set_cell({"Ürün": u, "Yıl": "2024", "Ay": "Ocak", M: "Gelir"}, None)
    assert table(book, "Gelir PY", ["Yıl"])["2025",] == total(2024, range(2, 13))
    assert table(book, "Gelir YoY", ["Yıl"])["2025",] is None
    assert table(book, "Gelir YoY", ["Yıl", "Ay"])["2025", "Şubat"] is not None


def test_budget_for_the_whole_year_does_not_stretch_the_actual(tmp_path):
    with HyperFile.create(tmp_path / "s.hyper") as f:
        f.add_dimension("Senaryo", ["Bütçe", "Gerçekleşen"])
        f.add_dimension("Yıl", ["2025", "2026"])
        f.add_dimension("Ay", AYLAR)
        f.add_dimension(M, ["Gelir"])
        f.set_meta("measure_dimension", M)
        f.set_cells([({"Senaryo": s, "Yıl": y, "Ay": a, M: "Gelir"}, 10 if y == "2025" else 20)
                     for s in ("Bütçe", "Gerçekleşen") for y in ("2025", "2026") for i, a in enumerate(AYLAR)
                     if not (s == "Gerçekleşen" and y == "2026" and i > 2)])
        f.set_formula(M, "PYx", "PY(Gelir)")
        assert table(f, "PYx", ["Yıl"], ["Senaryo"])["2026", "Gerçekleşen"] == 30
        assert table(f, "PYx", ["Yıl"], ["Senaryo"])["2026", "Bütçe"] == 120
        assert table(f, "PYx", ["Yıl"], Senaryo=["Gerçekleşen"])["2026",] == 30
        f.set_formula("Senaryo", "Fark", "Gerçekleşen - Bütçe")
        f.set_formula(M, "Yx", "YOY(Gelir)")
        got = f.pivot(rows=["Senaryo"], columns=[M], filters={"Yıl": ["2026"], "Ay": ["Mart"]})
        assert got["values"][2] == [0, 0, None]             # Fark'ın kendi geçen yılı


def test_negative_and_zero_last_year(book):
    book.set_cells([({"Ürün": u, "Yıl": y, "Ay": "Ocak", M: "Gelir"}, v)
                    for u in "AB" for y, v in (("2024", 0), ("2025", -100), ("2026", 50))])
    yoy = table(book, "Gelir YoY", ["Yıl", "Ay"])
    assert yoy["2025", "Ocak"] is None                      # sıfıra bölünmez
    assert yoy["2026", "Ocak"] == pytest.approx(1.5)        # -200 -> 100 artıştır


def test_only_years_or_only_months(tmp_path):
    with HyperFile.create(tmp_path / "y.hyper") as f:
        f.add_dimension("Yıl", ["2025", "2026"])
        f.add_dimension("Kod", ["2001", "2002"])            # yıl değil
        f.add_dimension(M, ["Gelir"])
        f.set_meta("measure_dimension", M)
        f.set_cells([({"Yıl": y, "Kod": "2001", M: "Gelir"}, float(y)) for y in ("2025", "2026")])
        f.set_formula(M, "PYx", "PY(Gelir)")
        assert f.time_dimensions() == {"year": "Yıl", "month": None}
        assert table(f, "PYx", ["Yıl"])["2026",] == 2025
    with HyperFile.create(tmp_path / "m.hyper") as f:
        f.add_dimension("Ay", ["01", "02", "(Boş)"])
        f.add_dimension(M, ["Gelir"])
        f.set_meta("measure_dimension", M)
        f.set_cells([({"Ay": a, M: "Gelir"}, v) for a, v in (("01", 5), ("02", 6), ("(Boş)", 9))])
        f.set_formula(M, "PMx", "PM(Gelir)")
        f.set_formula(M, "T", "YTD(Gelir)")
        got = table(f, "PMx", ["Ay"])
        assert (got["01",], got["02",], got["(Boş)",]) == (None, 5, None)
        assert table(f, "T", ["Ay"])["02",] == 11


def test_formula_text_and_what_is_refused(book):
    assert book.formulas()[M]["Gelir PY"] == "PY(Gelir)"
    names = {"gelir": 1, "net (tl)": 2}
    assert render(tokenize("gelir / py( [Net (TL)] ) - 1", names), {1: "Gelir", 2: "Net (TL)"}.get) == "Gelir / PY([Net (TL)]) - 1"
    with pytest.raises(FormulaError):
        tokenize("PY(Gelir + 1)", names)
    with pytest.raises(HyperFileError, match="yeniden"):
        book.set_formula(M, "x", "PY([Gelir YoY])")
    book.set_formula(M, "Kâr", "Gelir - Gider")
    book.set_formula(M, "Kâr PY", "PY(Kâr)")
    with pytest.raises(HyperFileError, match="yeniden"):
        book.set_formula(M, "Kâr", "Gelir - Gelir PY")
    with pytest.raises(HyperFileError):
        book.set_formula("Ürün", "x", "PY(A)")
    with pytest.raises(HyperFileError):
        book.delete_member(M, "Gider")                      # Kâr kullanıyor


def test_one_cell_agrees_with_the_table(book):
    at = {"Ürün": "A", "Yıl": "2026", "Ay": "Mart", M: "Gelir PY"}
    assert book.get_cell(at) == gelir(2025, 3, "A")


def test_a_date_dimension_on_the_table_gives_no_number(tmp_path):
    with HyperFile.create(tmp_path / "d.hyper") as f:
        f.add_dimension("Yıl", ["2025", "2026"])
        f.add_dimension("Ay", ["Ocak"])
        f.add_dimension("Tarih", ["2025-01-05", "2026-01-05"])
        f.add_dimension(M, ["Gelir"])
        f.set_meta("measure_dimension", M)
        f.set_cells([({"Yıl": y, "Ay": "Ocak", "Tarih": f"{y}-01-05", M: "Gelir"}, 5) for y in ("2025", "2026")])
        f.set_formula(M, "T", "YTD(Gelir)")
        assert table(f, "T", ["Yıl"])["2026",] == 5
        assert table(f, "T", ["Yıl"], Tarih=["2026-01-05"])["2026",] is None
        assert table(f, "T", ["Tarih › Year"], Yıl=["2026"])["2026",] is None


def test_only_the_comparison_is_picked(book):
    p = book.pivot(rows=["Ürün"], columns=["Yıl", M], filters={M: ["Gelir PY"]})
    assert ["2026", "Gelir PY"] in p["column_headers"]
    assert p["values"][0][p["column_headers"].index(["2026", "Gelir PY"])] == total(2025, [1, 2, 3], "A")


# --- API ve ekran ---

def test_api_gives_the_columns_and_keeps_the_percent_format(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from app.api.v1 import hyper
    from app.local_app import create_local_app
    monkeypatch.setattr(hyper, "_hyper_path", lambda name: tmp_path / f"{name}.hyper")
    with HyperFile.create(tmp_path / "k.hyper") as f:
        f.add_dimension("Yıl", ["2025", "2026"])
        f.add_dimension(M, ["Gelir"])
        f.set_meta("measure_dimension", M)
        f.set_cells([({"Yıl": y, M: "Gelir"}, v) for y, v in (("2025", 100), ("2026", 150))])
    api = TestClient(create_local_app())
    body = {"dimension": M, "name": "Gelir YoY %", "expression": "YOY([Gelir])", "number_format": "pct1"}
    assert api.post("/api/v1/hyper/files/k/formulas", json={**body, "number_format": "x"}).status_code == 400
    assert api.post("/api/v1/hyper/files/k/formulas", json=body).status_code == 200
    model = api.get("/api/v1/hyper/files/k/model").json()
    assert model["comparison"] == {"year": "Yıl", "month": None}
    assert model["formats"]["numbers"] == {M: {"Gelir YoY %": "pct1"}}
    p = api.post("/api/v1/hyper/files/k/pivot", json={"rows": ["Yıl"], "columns": [M]}).json()
    assert p["values"] == [[100, None], [150, 0.5]]


def js(call, layout):
    import json
    from test_tab_and_formula_save import function, run
    return run("""
const HS_COMPARE_CALL = /\\b(PY|YOY|PM|MOM|YTD)\\(/;
const hsState = { layout: %s, model: { measure_dimension: "M", comparison: { year: "Yıl", month: "Ay" }, date_dimensions: [{ name: "Tarih" }],
    formulas: { M: { Marj: "Kâr / Gelir", "Gelir YoY %%": "YOY(Gelir)", "Gelir MoM %%": "MOM(Gelir)", Fark: "2 * [Gelir YoY %%]" } } } };
const all = { M: ["Gelir", "Kâr", "Marj", "Gelir YoY %%", "Gelir MoM %%", "Fark"], "Yıl": ["2025", "2026"], Ay: ["Ocak", "Şubat"] };
const hsMembers = d => all[d];
""" % json.dumps(layout) + "".join(function("pivot.js", n) for n in ("hsFormulaText", "hsComparable", "hsCompareNote"))
        + f"console.log(JSON.stringify({call}));")


def test_a_comparison_is_not_offered_for_comparing():
    assert js('hsComparable("M")', {"rows": [], "columns": [], "filters": {}}) == ["Gelir", "Kâr", "Marj"]


def test_the_message_says_what_a_blank_comparison_needs():
    def note(rows, **filters):
        return js("hsCompareNote()", {"rows": rows, "columns": ["M"], "filters": filters})
    assert "put Yıl and Ay on Rows" in note(["Ürün"])
    assert "to see last month / MoM %, put Ay on Rows" in note(["Yıl"])
    assert "put Yıl on Rows" in note(["Ürün"], M=["Gelir", "Gelir YoY %"])
    assert note(["Yıl", "Ay"]) == note(["Ay"], **{"Yıl": ["2026"]}) == note(["Ürün"], M=["Gelir"]) == ""
    assert "while Tarih is on the table" in note(["Tarih › Year"])
