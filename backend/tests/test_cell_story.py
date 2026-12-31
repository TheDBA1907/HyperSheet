"""Sağ panel (Number) ve Chart: panelin her sayısı tablonun kendi sayısıdır; yıl yoksa yıl bölümleri çekilir."""
import datetime as dt
import json

import pytest

from app.storage.hyperfile import HyperFile
from test_compare_periods import AYLAR, M, book, gelir, total  # noqa: F401
from test_tab_and_formula_save import JS, function, run


def story(f, year=None, **filters):
    return f.cell_story({k: [v] if isinstance(v, str) else v for k, v in filters.items()}, year)


def one(f, **filters):
    return f.pivot(rows=[], filters={k: [v] if isinstance(v, str) else v for k, v in filters.items()})["values"][0][0]


def test_a_month_against_the_same_month_of_last_year(book):
    s = story(book, Yıl="2026", Ay="Mart", Measures="Gelir")
    assert (s["measure"], s["when"], s["year"], s["place"]) == ("Gelir", "Mart 2026", 2026, [])
    assert s["value"] == total(2026, [3])
    assert s["change"] == {"before": total(2025, [3]), "when": "Mart 2025"}
    assert [(y["year"], y["value"], y["only"]) for y in s["years"]] == [(y, total(y, [3]), None) for y in (2024, 2025, 2026)]
    part, = s["parts"]
    assert part["dimension"] == "Ürün" and part["adds_up"] and part["rest"] is None
    assert part["items"] == [{"name": u, "now": gelir(2026, 3, u), "before": gelir(2025, 3, u)} for u in "BA"]
    assert s["growth"] is None                              # iki eleman bir çizgi etmez


def test_an_unfinished_year(book):
    s = story(book, Yıl="2026", Measures="Gelir")
    assert (s["when"], s["value"]) == ("2026", total(2026, [1, 2, 3]))
    assert s["change"] == {"before": total(2025, [1, 2, 3]), "when": "Ocak–Mart 2025"}
    assert (s["months"], [y["only"] for y in s["years"]]) == ("", [None, None, "Ocak–Mart"])
    assert s["years"][1]["value"] == total(2025, range(1, 13))      # tablodaki 2025
    assert sum(i["before"] for i in s["parts"][0]["items"]) == s["change"]["before"]


def test_the_change_is_the_yoy_of_the_table(book):
    p = book.pivot(rows=["Yıl", "Ay"], columns=["Ürün", M], filters={M: ["Gelir YoY"]})
    seen = 0
    for (yil, ay), line in zip(p["row_headers"], p["values"]):
        for (urun, _), yoy in zip(p["column_headers"], line):
            s = story(book, Yıl=yil, Ay=ay, Ürün=urun, Measures="Gelir")
            mine = s["change"] and (s["value"] - s["change"]["before"]) / abs(s["change"]["before"])
            assert mine == (None if yoy is None else pytest.approx(yoy))
            seen += yoy is not None
    assert seen > 20


def test_the_first_year_has_nothing_before_it(book):
    s = story(book, Yıl="2024", Measures="Gelir")
    assert s["change"] is None and s["growth"] is None and len(s["years"]) == 3
    assert all(i["before"] is None for i in s["parts"][0]["items"])


def test_another_year_of_the_same_cell(book):
    assert story(book, 2025, Yıl="2026", Ay="Mart", Measures="Gelir") == story(book, Yıl="2025", Ay="Mart", Measures="Gelir")
    assert story(book, 1999, Yıl="2026", Measures="Gelir")["year"] == 2026


def test_no_single_year(book):
    s = story(book, Yıl=["2024", "2025"], Ürün="A", Measures="Gelir")
    assert (s["year"], s["when"], s["change"], s["place"]) == (None, "", None, ["A"])
    assert [y["year"] for y in s["years"]] == [2024, 2025]
    assert s["value"] == sum(y["value"] for y in s["years"])


def test_a_comparison_tells_the_story_of_its_measure(book):
    assert story(book, Yıl="2026", Ay="Mart", Measures="Gelir YoY") == story(book, Yıl="2026", Ay="Mart", Measures="Gelir")


def test_averages_and_formulas_keep_their_rule(book):
    fiyat = story(book, Yıl="2025", Measures="Fiyat")
    assert fiyat["value"] == one(book, Yıl="2025", Measures="Fiyat")
    assert fiyat["parts"][0]["adds_up"] is False
    book.set_formula(M, "Marj", "1 - Gider / Gelir")
    marj = story(book, Yıl="2025", Measures="Marj")
    assert marj["value"] == one(book, Yıl="2025", Measures="Marj") and marj["parts"][0]["adds_up"] is False
    book.set_formula(M, "Kâr", "Gelir - Gider")
    assert story(book, Yıl="2025", Measures="Kâr")["parts"][0]["adds_up"] is True
    assert story(book, Yıl="2025", Measures="Stok")["value"] is None


def test_many_members(tmp_path):
    with HyperFile.create(tmp_path / "m.hyper") as f:
        f.add_dimension("Yıl", ["2025", "2026"])
        f.add_dimension("Şehir", [f"S{i:02}" for i in range(1, 21)])
        f.add_dimension("Bölge", ["X", "Y"])
        f.set_cells([({"Yıl": y, "Şehir": f"S{i:02}", "Bölge": "XY"[i % 2]}, i * 10.0 + (i * i if y == "2026" else 0))
                     for y in ("2025", "2026") for i in range(1, 21)])
        s = story(f, Yıl="2026")
        sehir = next(p for p in s["parts"] if p["dimension"] == "Şehir")
        assert len(sehir["items"]) == 8 and sehir["rest"]["count"] == 12
        assert sum(i["now"] for i in sehir["items"]) + sehir["rest"]["now"] == s["value"]
        assert sum(i["before"] for i in sehir["items"]) + sehir["rest"]["before"] == s["change"]["before"]
        assert s["growth"]["dimension"] == "Şehir" and len(s["growth"]["items"]) == 20
        assert (s["growth"]["items"][0]["name"], s["growth"]["items"][-1]["name"]) == ("S01", "S20")
        # bir şehir geçen yıl satmış, bu yıl satmamış: yine de parçalar toplamı verir
        f.set_cell({"Yıl": "2026", "Şehir": "S20", "Bölge": "X"}, None)
        parts = next(p for p in story(f, Yıl="2026")["parts"] if p["dimension"] == "Şehir")
        assert sum(i["before"] or 0 for i in parts["items"]) + parts["rest"]["before"] == s["change"]["before"]


def test_without_a_year(tmp_path):
    with HyperFile.create(tmp_path / "y.hyper") as f:
        f.add_dimension("Ay", AYLAR[:3])
        f.add_dimension("Şube", ["X", "Y"])
        f.set_cells([({"Ay": a, "Şube": s}, 5.0) for a in AYLAR[:3] for s in "XY"])
        s = story(f, Ay="Ocak")
        assert (s["value"], s["place"], s["when"], s["change"], s["years"], s["growth"]) == (10, ["Ocak"], "", None, [], None)
        assert [p["dimension"] for p in s["parts"]] == ["Şube"]
        assert [p["dimension"] for p in story(f)["parts"]] == ["Ay", "Şube"]    # yıl yoksa ay da bir kırılımdır


def test_a_date_column(tmp_path):
    with HyperFile.create(tmp_path / "d.hyper") as f:
        days = [dt.date(2024, 1, 1) + dt.timedelta(n) for n in range(800)]     # 10 Mart 2026'ya kadar
        f.add_dimension("Tarih", [d.isoformat() for d in days])
        f.add_dimension("Şube", ["X", "Y"])
        f.set_cells([({"Tarih": d.isoformat(), "Şube": s}, 1.0) for d in days for s in "XY"])
        s = story(f, **{"Tarih › Month": "Şubat 2025"})
        assert (s["when"], s["value"], s["change"]) == ("Şubat 2025", 56, {"before": 58, "when": "Şubat 2024"})
        # bitmemiş ay, geçen yılın aynı gününe kadar
        s = story(f, **{"Tarih › Month": "Mart 2026"})
        assert s["value"] == 20 and s["change"] == {"before": 20, "when": "Mart 2025 (up to 10 Mart)"}
        assert [(y["year"], y["value"]) for y in s["years"]] == [(2024, 62), (2025, 62), (2026, 20)]
        assert (s["months"], [y["only"] for y in s["years"]]) == ("Mart", [None, None, "up to 10 Mart"])
        # bir gün ya da hafta: yıl hikâyesi yok, sayı ve parçalar var
        s = story(f, Tarih="2025-02-03")
        assert (s["value"], s["years"], s["change"], s["place"], len(s["parts"])) == (2, [], None, ["2025-02-03"], 1)


def test_api(tmp_path, monkeypatch):
    from app.api.v1 import hyper
    monkeypatch.setattr(hyper, "WORKBOOKS_DIR", tmp_path)
    with HyperFile.create(tmp_path / "k.hyper") as f:
        f.add_dimension("Şube", ["X", "Y"])
        f.set_cells([({"Şube": "X"}, 3.0), ({"Şube": "Y"}, 4.0)])
    assert hyper.file_cell_story("k", hyper.StoryRequest(filters={}))["value"] == 7
    with pytest.raises(hyper.HTTPException):
        hyper.file_cell_story("k", hyper.StoryRequest(filters={"Şube": ["Yok"]}))


# ---- ekran -----------------------------------------------------------------------

NUMBERS = """const window = {}; const hsNumber = new Intl.NumberFormat("tr-TR", { maximumFractionDigits: 2 });
window.hsFormatCode = (n, code) => (code === "pct1" ? `%${(n * 100).toFixed(1).replace(".", ",")}` : null);
""" + "".join(function("side-panel.js", n) for n in ("hsSideNumber", "hsSideShort", "hsSidePercent", "hsSideChange", "hsStorySentence"))


def test_the_sentence():
    data = {"value": 5e6, "year": 2026, "change": {"before": 3.98e6, "when": "Ocak 2025"}, "years": [{}, {}]}
    part = {"adds_up": True, "items": [{"name": n, "now": v} for n, v in (("Laptop", 2e6), ("Telefon", 1.7e6), ("TV", 1.3e6))]}

    def say(data, code=None, part=part):
        return run(NUMBERS + f"console.log(JSON.stringify(hsStorySentence({json.dumps(data)}, {json.dumps(code)}, {json.dumps(part)})));")

    assert say(data) == "1,02 Mn more than Ocak 2025. Laptop and Telefon make up %74,0 of it."
    assert say({**data, "value": 0.2, "change": {"before": 0.23, "when": "2025"}}, "pct1", {**part, "adds_up": False}) == "3 points less than 2025."
    assert say({**data, "change": None}, part=None).startswith("Nothing to compare with: 2025")
    assert say({**data, "change": None, "years": []}, part=None) == ""
    assert say({**data, "value": None}) == "There is no number here."


def chart(shown, totals=None, wanted=None, time=("Ay",)):
    return run(f"const HS_CHART_SERIES = 6, HS_CHART_BARS = 60;\n{function('side-chart.js', 'hsChartTable')}"
               f"console.log(JSON.stringify(hsChartTable({json.dumps(shown)}, {json.dumps(totals or {})}, 'M', {json.dumps(wanted)}, d => {json.dumps(time)}.includes(d))));")


def test_chart_one_measure_without_the_total():
    shown = {"layout": {"rows": ["Bölge"], "columns": ["Yıl", "M"], "filters": {}}, "sub": [0, 0, -1], "open": [False] * 3,
             "row_headers": [["Ege"], ["Marmara"], ["Grand Total"]],
             "column_headers": [["2025", "Gelir"], ["2025", "Gider"], ["2026", "Gelir"], ["2026", "Gider"]],
             "values": [[1, 2, 3, 4], [5, 6, 7, None], [6, 8, 10, 4]]}
    got = chart(shown)
    assert (got["measures"], got["measure"], got["x"]) == (["Gelir", "Gider"], "Gelir", ["Ege", "Marmara"])
    assert got["series"] == [{"name": "2025", "values": [1, 5]}, {"name": "2026", "values": [3, 7]}]
    assert chart(shown, wanted="Gider")["series"][1] == {"name": "2026", "values": [4, None]}


def test_chart_time_runs_along_the_axis():
    shown = {"layout": {"rows": ["Bölge"], "columns": ["Ay"], "filters": {}}, "sub": [0, 0], "open": [False] * 2,
             "row_headers": [["Ege"], ["Marmara"]], "column_headers": [[a] for a in AYLAR[:5]],
             "values": [[1, 2, 3, 4, None], [5, 6, 7, 8, None]]}
    got = chart(shown)
    assert got["x"] == AYLAR[:4] and got["time"] is True            # boş ay çizilmez
    assert got["series"][0] == {"name": "Ege", "values": [1, 2, 3, 4]}


def test_chart_follows_the_open_groups():
    shown = {"layout": {"rows": ["Bölge", "Şehir", "M"], "columns": [], "filters": {}}, "column_headers": [[]],
             "sub": [1, 1, 2, 2, -1], "open": [False, True, False, False, False],
             "row_headers": [["Ege", "", ""], ["Marmara", "", ""], ["Marmara", "Bursa", ""], ["Marmara", "İstanbul", ""], ["Grand Total", "", "Gelir"]],
             "values": [[11], [99], [33], [66], [0]]}
    # Bölge'nin ölçü ölçü toplamı (hsChartTotals); Bölge > Şehir açık olan yalnız Marmara
    one = {"column_headers": [[]], "row_headers": [["Ege", "Gelir"], ["Ege", "Gider"], ["Marmara", "Gelir"]], "values": [[10], [1], [90]]}
    two = {"column_headers": [[]], "row_headers": [["Marmara", "Bursa", "Gelir"], ["Marmara", "Bursa", "Gider"], ["Marmara", "İstanbul", "Gelir"]],
           "values": [[30], [3], [60]]}
    got = chart(shown, {1: one, 2: two})
    assert got["x"] == ["Ege", "Marmara · Bursa", "Marmara · İstanbul"]
    assert got["series"][0]["values"] == [10, 30, 60]               # ölçüler birbirine eklenmez
    shown = {**shown, "row_headers": [["Ege", "", ""], ["Marmara", "", ""]], "sub": [1, 1], "open": [False, False], "values": [[11], [99]]}
    assert chart(shown, {1: one})["xDims"] == ["Bölge"]


def test_chart_draws_the_largest_when_there_are_too_many():
    n = 70
    shown = {"layout": {"rows": ["Ürün"], "columns": ["Şube"], "filters": {}}, "sub": [0] * n, "open": [False] * n,
             "row_headers": [[f"U{i}"] for i in range(n)], "column_headers": [[f"S{i}"] for i in range(9)],
             "values": [[i] * 1 + list(range(1, 9)) for i in range(n)]}
    got = chart(shown)
    assert (len(got["x"]), got["moreX"], len(got["series"]), got["moreSeries"]) == (60, 10, 6, 3)
    assert [s["name"] for s in got["series"]] == ["S0", "S4", "S5", "S6", "S7", "S8"]


def test_a_color_stays_with_its_item():
    assert run(function("side-chart.js", "hsChartColors") + """const slots = new Map(), s = names => names.map(name => ({ name }));
console.log(JSON.stringify([["a", "b", "c"], ["b", "c"], ["b", "c", "d"]].map(n => hsChartColors(s(n), slots))));""") == [[1, 2, 3], [2, 3], [2, 3, 1]]


def test_a_click_only_selects_when_the_panel_is_closed():
    click = function("side-panel.js", "hsSideCellClicked")
    assert "|| !hsSide.open || hsIsTyping()" in click and "event.shiftKey" in click
    assert "cellClicked" in (JS / "side-panel.js").read_text(encoding="utf-8")
