"""+ USD: her ay kendi ayının ortalama TCMB kuruyla dolara çevrilir; toplam, çevrilmiş ayların toplamıdır."""
import json
from datetime import date

import pytest

from app.services import export_service, market_feed
from app.storage.formula import render, tokenize
from app.storage.hyperfile import HyperFile, HyperFileError
from test_compare_periods import AYLAR, M, gelir, total

RATES = {(y, a): (y - 2015) * 2 + a / 10 for y in (2024, 2025, 2026) for a in range(1, 13)}


def usd(yil, aylar, urunler="AB"):
    return sum(gelir(yil, a, u) / RATES[yil, a] for a in aylar for u in urunler)


@pytest.fixture
def book(tmp_path):
    """2024 ve 2025 tam, 2026 Mart'a kadar."""
    with HyperFile.create(tmp_path / "u.hyper") as f:
        f.add_dimension("Ürün", ["A", "B"])
        f.add_dimension("Yıl", ["2024", "2025", "2026"])
        f.add_dimension("Ay", AYLAR)
        f.add_dimension(M, ["Gelir", "Gider", "Fiyat"])
        f.set_cells([({"Ürün": u, "Yıl": str(y), "Ay": AYLAR[a - 1], M: m}, v)
                     for u in "AB" for y in (2024, 2025, 2026) for a in range(1, 13 if y < 2026 else 4)
                     for m, v in (("Gelir", gelir(y, a, u)), ("Gider", 50), ("Fiyat", y - 2020 + a))])
        f.set_totals(M, {"Fiyat": "average"})
        f.set_meta("measure_dimension", M)
        f.usd_rates = dict(RATES)
        f.set_formula(M, "Kâr", "Gelir - Gider")
        f.set_formula(M, "Marj", "Kâr / Gelir")
        f.set_formula(M, "Gelir USD", "USD([Gelir])")
        f.set_formula(M, "Kur", "[Gelir] / [Gelir USD]")
        yield f


def col(f, measure, rows, **filters):
    p = f.pivot(rows=rows, columns=[M], filters={**filters, M: [measure]})
    out = {tuple(h): v[0] for h, v in zip(p["row_headers"], p["values"])}
    out["total"] = p["grand_total"]["values"][0][0]
    out["groups"] = {tuple(h): v[0] for s in p.get("row_subtotals", []) for h, v in zip(s["row_headers"], s["values"])}
    return out


def test_january_of_every_year_at_its_own_rate(book):
    """Yuri'nin tablosu: Rows = Yıl, Ay = Ocak."""
    got = col(book, "Gelir USD", ["Yıl"], Ay=["Ocak"])
    for y in (2024, 2025, 2026):
        assert got[str(y),] == pytest.approx(total(y, [1]) / RATES[y, 1])
    assert got["total"] == pytest.approx(sum(total(y, [1]) / RATES[y, 1] for y in (2024, 2025, 2026)))
    rate = col(book, "Kur", ["Yıl"], Ay=["Ocak"])
    assert [rate[str(y),] for y in (2024, 2025, 2026)] == pytest.approx([RATES[y, 1] for y in (2024, 2025, 2026)])


def test_a_year_is_the_sum_of_its_months(book):
    got = col(book, "Gelir USD", ["Yıl"])
    assert got["2025",] == pytest.approx(usd(2025, range(1, 13)))
    assert got["2026",] == pytest.approx(usd(2026, [1, 2, 3]))
    everything = usd(2024, range(1, 13)) + usd(2025, range(1, 13)) + usd(2026, [1, 2, 3])
    assert got["total"] == pytest.approx(everything)
    by_product = col(book, "Gelir USD", ["Ürün", "Yıl"])        # gruplar; Ay tabloda yok
    assert by_product["groups"]["A",] == pytest.approx(
        usd(2024, range(1, 13), "A") + usd(2025, range(1, 13), "A") + usd(2026, [1, 2, 3], "A"))
    assert by_product["total"] == pytest.approx(everything)


def test_the_other_measures_do_not_change(book):
    both = book.pivot(rows=["Yıl"], columns=[M], filters={M: ["Gelir", "Fiyat", "Gelir USD"]})
    alone = book.pivot(rows=["Yıl"], columns=[M], filters={M: ["Gelir", "Fiyat"]})
    assert [v[:2] for v in both["values"]] == alone["values"]


def test_a_month_without_a_rate_gives_no_partial_total(book):
    del book.usd_rates[2026, 2]
    p = book.pivot(rows=["Yıl"], columns=[M], filters={M: ["Gelir", "Gelir USD", "Kur"]})
    assert p["no_rate"] == ["Şubat 2026"]
    assert [r[1] for r in p["values"]][2] == "no rate" and p["values"][2][2] == "no rate"
    assert p["values"][2][0] == total(2026, [1, 2, 3])
    assert p["values"][1][1] == pytest.approx(usd(2025, range(1, 13)))
    assert p["grand_total"]["values"][0][1] == "no rate"
    json.dumps(p, allow_nan=False)
    months = col(book, "Gelir USD", ["Ay"], Yıl=["2026"])
    assert months["Ocak",] == pytest.approx(usd(2026, [1])) and months["Şubat",] == "no rate"
    assert months["Nisan",] is None                             # veri yok, kur eksiği değil
    assert "no_rate" not in book.pivot(rows=["Yıl"], columns=[M], filters={M: ["Gelir USD"], "Yıl": ["2025"]})
    book.usd_rates = {}                                         # hiç kur yok (internet yok)
    assert col(book, "Gelir USD", ["Yıl"])["2025",] == "no rate"


def test_export_writes_no_rate(book):
    del book.usd_rates[2026, 2]
    p = book.pivot(rows=["Yıl"], columns=[M], filters={M: ["Gelir USD"]}, totals=False)
    assert "no rate" in export_service.build_delimited(["Yıl"], [M], p, ";", True).decode()
    assert export_service.build_xlsx(file_name="x", rows=["Yıl"], columns=[M], filters={}, summed=[], pivot=p,
                                     formulas=book.formulas(), formats={}, measure_dimension=M)


def test_with_compare(book):
    book.set_formula(M, "PY", "PY([Gelir USD])")
    book.set_formula(M, "YoY", "YOY([Gelir USD])")
    book.set_formula(M, "YTD", "YTD([Gelir USD])")
    py = col(book, "PY", ["Yıl"])
    assert py["2026",] == pytest.approx(usd(2025, [1, 2, 3]))   # geçen yılın kendi kurlarıyla
    assert col(book, "YoY", ["Yıl"])["2026",] == pytest.approx(usd(2026, [1, 2, 3]) / usd(2025, [1, 2, 3]) - 1)
    assert col(book, "YTD", ["Yıl", "Ay"])["2025", "Mart"] == pytest.approx(usd(2025, [1, 2, 3]))
    del book.usd_rates[2025, 2]
    assert col(book, "YoY", ["Yıl"])["2026",] == "no rate"


def test_profit_average_and_date_free_formulas(book):
    book.set_formula(M, "Kâr USD", "USD([Kâr])")
    assert col(book, "Kâr USD", ["Yıl"])["2026",] == pytest.approx(
        sum((total(2026, [a]) - 100) / RATES[2026, a] for a in (1, 2, 3)))
    book.set_formula(M, "Fiyat USD", "USD([Fiyat])")            # ortalama: çevrilmiş satırların ortalaması
    assert col(book, "Fiyat USD", ["Yıl"])["2026",] == pytest.approx(
        sum((6 + a) / RATES[2026, a] for a in (1, 2, 3)) / 3)


def test_what_can_be_converted(book):
    assert book.usd_measures() == ["Gelir", "Gider", "Fiyat", "Kâr"]
    for bad in ("Marj", "Gelir USD"):
        with pytest.raises(HyperFileError, match="tutarlar"):
            book.set_formula(M, "X", f"USD([{bad}])")
    book.set_formula(M, "Kâr USD", "USD([Kâr])")
    with pytest.raises(HyperFileError, match="tutarlar"):       # sonradan orana dönüşemez
        book.set_formula(M, "Kâr", "Gelir / Gider")
    names = {"net satış tl": 1}
    assert render(tokenize("usd(Net Satış TL)", names), lambda _: "Net Satış TL") == "USD(Net Satış TL)"


def test_needs_year_and_month_columns(tmp_path):
    with HyperFile.create(tmp_path / "y.hyper") as f:
        f.add_dimension("Yıl", ["2025"])
        f.add_dimension(M, ["Gelir"])
        f.set_meta("measure_dimension", M)
        assert f.usd_measures() == []
        with pytest.raises(HyperFileError, match="ay"):
            f.set_formula(M, "Gelir USD", "USD([Gelir])")


def test_rows_of_a_dollar_cell(book):
    found = book.cell_rows({"Yıl": ["2026"], M: ["Gelir USD"]})
    assert found["count"] == 6 and found["total"] == pytest.approx(usd(2026, [1, 2, 3]))
    for row, (value, rate) in zip(found["rows"], found["usd"]):
        assert row[-1] == pytest.approx(value / rate)
        assert rate == RATES[2026, AYLAR.index(row[2]) + 1]
    del book.usd_rates[2026, 2]
    found = book.cell_rows({"Yıl": ["2026"], M: ["Gelir USD"]})
    assert found["total"] is None and [u[1] for u in found["usd"]].count(None) == 2
    assert book.cell_rows({"Yıl": ["2026"], M: ["Gelir"]})["usd"] is None


def test_story_is_told_in_dollars(book):
    s = book.cell_story({"Yıl": ["2026"], M: ["Gelir USD"]})
    assert s["measure"] == "Gelir USD" and s["value"] == pytest.approx(usd(2026, [1, 2, 3]))
    assert s["change"]["before"] == pytest.approx(usd(2025, [1, 2, 3]))
    part = next(p for p in s["parts"] if p["dimension"] == "Ürün")
    assert part["adds_up"] and s["no_rate"] == []
    del book.usd_rates[2026, 2]
    s = book.cell_story({"Yıl": ["2026"], M: ["Gelir USD"]})
    assert s["value"] is None and s["no_rate"] == ["Şubat 2026"]
    assert [y["value"] is None for y in s["years"]] == [False, False, True]


# ---------------------------------------------------------------- kurlar

def bulletin(day, rate):
    return (f'<Tarih_Date Tarih="{day:%d.%m.%Y}"><Currency CurrencyCode="USD"><Unit>1</Unit>'
            f"<ForexBuying>{rate}</ForexBuying></Currency></Tarih_Date>").encode()


class Answer:
    def __init__(self, status_code, content=b""):
        self.status_code, self.content = status_code, content


@pytest.fixture
def tcmb(monkeypatch):
    """Kur = ayın günü. 1 Ocak tatil."""
    asked, broken = [], set()

    def get(url, params=None):
        d = url.rsplit("/", 1)[1][:8]
        day = date(int(d[4:]), int(d[2:4]), int(d[:2]))
        asked.append(day)
        if day in broken:
            return Answer(503)
        return Answer(404) if (day.month, day.day) == (1, 1) else Answer(200, bulletin(day, day.day))

    monkeypatch.setattr(market_feed, "http_get", get)
    monkeypatch.setattr(market_feed, "_usd_days", {})
    monkeypatch.setattr(market_feed, "istanbul_today", lambda: date(2026, 2, 3))
    return asked, broken


def test_average_of_the_bulletins_of_a_month(tcmb):
    asked, broken = tcmb
    got = market_feed.fetch_usd_months((2026, 1), date(2026, 2, 3))
    days = [d for d in range(2, 32) if date(2026, 1, d).weekday() < 5]
    assert got["2026-01"] == {"rate": pytest.approx(sum(days) / len(days), abs=1e-6), "through": "2026-01-30"}
    assert got["2026-02"] == {"rate": 2.5, "through": "2026-02-03"}
    asked.clear()
    market_feed.fetch_usd_months((2026, 1), date(2026, 2, 3))
    assert asked == []                                          # okunan gün yeniden sorulmaz
    broken.add(date(2026, 1, 15))
    market_feed._usd_days.clear()
    assert "2026-01" not in market_feed.fetch_usd_months((2026, 1), date(2026, 2, 3))   # eksik ortalama değil


def test_the_file_of_the_app():
    months = market_feed.bundled_usd()
    assert {f"{y}-{m:02d}" for y in range(2015, 2026) for m in range(1, 13)} <= set(months)
    assert months["2022-01"]["rate"] == pytest.approx(13.52, abs=0.05)
    assert all(v["through"].startswith(k) for k, v in months.items())


def test_api(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    import app.api.v1.hyper as hyper_api
    from app.local_app import create_local_app
    monkeypatch.setattr(hyper_api, "WORKBOOKS_DIR", tmp_path)
    monkeypatch.setattr(market_feed, "usd_rates", {})
    monkeypatch.setattr(market_feed, "usd_through", [])
    with HyperFile.create(tmp_path / "k.hyper") as f:
        f.add_dimension("Yıl", ["2025"])
        f.add_dimension("Ay", ["Ocak", "Şubat"])
        f.add_dimension(M, ["Net Satış TL"])
        f.set_meta("measure_dimension", M)
        f.set_cells([({"Yıl": "2025", "Ay": a, M: "Net Satış TL"}, 100) for a in ("Ocak", "Şubat")])
    api = TestClient(create_local_app())
    r = api.post("/api/v1/hyper/files/k/formulas", json={
        "dimension": M, "name": "Net Satış USD", "expression": "USD([Net Satış TL])", "number_format": "usd"})
    assert r.status_code == 200, r.text
    assert market_feed.set_usd_rates({"2025-01": {"rate": 20, "through": "2025-01-31"}})
    ask = {"rows": ["Ay"], "columns": [M], "filters": {M: ["Net Satış USD"]}}
    assert api.post("/api/v1/hyper/files/k/pivot", json=ask).json()["values"] == [[5], ["no rate"]]
    assert market_feed.set_usd_rates({"2025-02": {"rate": 25, "through": "2025-02-28"}})
    assert not market_feed.set_usd_rates({"2025-02": {"rate": 25, "through": "2025-02-28"}})
    assert api.post("/api/v1/hyper/files/k/pivot", json=ask).json()["values"] == [[5], [4]]
    assert api.get("/api/v1/hyper/files/k/model").json()["usd"] == {"measures": ["Net Satış TL"], "through": "2025-02-28"}


# ---------------------------------------------------------------- ekran

def js(call, formulas):
    from test_tab_and_formula_save import function, run
    members = ["Net Satış TL", "Net Satış", "Kâr (TL)", *formulas]
    return run(f"""
const hsState = {{ model: {{ formulas: {{ M: {json.dumps(formulas)} }} }} }};
const hsMembers = () => {json.dumps(members)};
""" + "".join(function("pivot.js", n) for n in ("hsFormulaText", "hsUsdNames", "hsShortList"))
        + f"console.log(JSON.stringify({call}));")


def test_names_of_the_new_columns():
    assert js('hsUsdNames("M", "Net Satış TL")', {}) == {
        "usd": "Net Satış USD", "rate": "Net Satış USD rate", "there": False, "hasUsd": False}
    assert js('hsUsdNames("M", "Kâr (TL)").usd', {}) == "Kâr USD"
    there = {"Net Satış USD": "USD(Net Satış TL)", "Net Satış USD rate": "[Net Satış TL] / [Net Satış USD]"}
    assert js('hsUsdNames("M", "Net Satış TL").there', there) is True
    # "Net Satış" ile "Net Satış TL" aynı adı istemesin
    taken = js('hsUsdNames("M", "Net Satış TL").usd', {"Net Satış USD": "USD(Net Satış)"})
    assert taken == "Net Satış TL USD"
    assert js('hsShortList(["a", "b", "c", "d", "e"])', {}) == "a, b, c and 2 more months"
