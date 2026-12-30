"""1,000 in the Workbench: a thousand (English Excel) or one (Turkish)? The whole table decides."""
import pytest
from fastapi.testclient import TestClient

import app.api.v1.hyper as hyper_api
from app.local_app import create_local_app
from app.services import workbench

HEADER = ["Yıl", "Ay", "Ürün / Hizmet", "Satış Kanalı", "Satış Adedi", "Birim Fiyat", "İndirim %", "Net Satış",
          "Birim Maliyet", "Satış Maliyeti", "Brüt Kâr", "Brüt Marj %"]
ENGLISH = [HEADER,
           "2022|Ocak|Ürün A|Direkt|25|1,000|4.0%|24,000|580|14,500|9,500|39.6%".split("|"),
           "2022|Ocak|Ürün B|Bayi|14|1,550|7.0%|20,181|961|13,454|6,727|33.3%".split("|"),
           "2022|Ocak|Hizmet A|Online|21|720|2.0%|14,818|274|5,746|9,072|61.2%".split("|")]
SWAP = str.maketrans(",.", ".,")
TURKISH = [HEADER] + [[v.translate(SWAP) for v in row] for row in ENGLISH[1:]]


def read(rows, formats=None, decimal=None):
    return [[workbench.cell_value(v) for v in row] for row in workbench.settle_marks(rows, formats, decimal)]


def column(values, *others, decimal=None):
    """The first column's numbers; others: more columns with their header."""
    rows = [["Tutar", *(o[0] for o in others)]]
    rows += [[v, *(o[1] for o in others)] for v in values]
    return [row[0] for row in read(rows, decimal=decimal)[1:]]


@pytest.mark.parametrize("rows", [ENGLISH, TURKISH])
def test_the_sales_table_in_both_styles(rows):
    got = read(rows)
    assert [r[5] for r in got[1:]] == [1000, 1550, 720]
    assert [r[7] for r in got[1:]] == [24000, 20181, 14818]
    assert [r[6] for r in got[1:]] == pytest.approx([0.04, 0.07, 0.02])


def test_the_own_column_comes_first():
    assert column(["1,000", "12.50"], ("Oran", "12,5%")) == [1000, 12.5]
    assert column(["1,234", "0,5"], ("Oran", "4.0%")) == [1.234, 0.5]
    assert column(["1.234", "0.125"], ("Not", "x")) == [1.234, 0.125]
    assert column(["(1,234)", "$2,000", "1,234,567"]) == [-1234, 2000, 1234567]
    assert column(["1.234,50", "-1.000"]) == [1234.5, -1000]


@pytest.mark.parametrize("others", [
    [], [("Oran", "4.0%"), ("Pay", "3,5%")],        # no proof; two opposite proofs
    [("Hesap Kodu", "120.01")],                     # a code proves nothing
])
def test_not_sure_asks(others):
    with pytest.raises(workbench.UnsureMark) as error:
        column(["1,000", "720"], *others)
    assert (error.value.text, error.value.mark, error.value.column) == ("1,000", ",", "Tutar")
    assert column(["1,000", "720"], *others, decimal=".") == [1000, 720]
    assert column(["1,000", "720"], *others, decimal=",") == [1, 720]


def test_a_lone_point_elsewhere_does_not_make_a_thousand_one():
    with pytest.raises(workbench.UnsureMark):
        column(["1.000", "720"], ("Sürüm", "2.5"))
    assert column(["1.000"], ("Sürüm", "2.5"), decimal=",") == [1000]


def test_text_dates_and_formulas_stay():
    rows = [["Kod", "Tarih", "Hesap"], ["120.001", "18.01.2026", "=A2*1,000"]]
    assert workbench.settle_marks(rows, {"1,0": "text", "1,1": "date"}) == rows


def test_api_asks_then_reads(tmp_path, monkeypatch):
    monkeypatch.setattr(hyper_api, "WORKBOOKS_DIR", tmp_path / "workbooks")
    monkeypatch.setattr(hyper_api, "UPLOADS_DIR", tmp_path / "uploads")
    client = TestClient(create_local_app())

    def send(rows, **more):
        return client.post("/api/v1/hyper/import/workbench", json={"name": "T", "rows": rows, **more}).json()

    samples = {c["name"]: c["samples"] for c in send(ENGLISH)["columns"]}
    assert samples["Birim Fiyat"] == ["1000", "1550", "720"]
    assert samples["Net Satış"] == ["24000", "20181", "14818"]
    unsure = [["Ürün", "Tutar"], ["A", "1,550"], ["B", "720"]]
    assert send(unsure) == {"ask_mark": {"text": "1,550", "mark": ",", "column": "Tutar"}}
    assert send(unsure, decimal=".")["columns"][1]["samples"] == ["1550", "720"]
    assert send(unsure, decimal=",")["columns"][1]["samples"] == ["1.55", "720"]
