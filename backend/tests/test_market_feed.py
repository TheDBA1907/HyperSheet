from datetime import date

import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import market_feed as mf


def tcmb_xml(day: date, usd: float, jpy_per_100: float = 30.0) -> bytes:
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<Tarih_Date Tarih="{day:%d.%m.%Y}" Date="{day:%m/%d/%Y}" Bulten_No="x">
<Currency CrossOrder="0" Kod="USD" CurrencyCode="USD"><Unit>1</Unit><Isim>ABD DOLARI</Isim>
<ForexBuying>{usd}</ForexBuying><ForexSelling>{usd + 0.1}</ForexSelling></Currency>
<Currency CrossOrder="11" Kod="JPY" CurrencyCode="JPY"><Unit>100</Unit><Isim>JAPON YENİ</Isim>
<ForexBuying>{jpy_per_100}</ForexBuying></Currency>
<Currency CrossOrder="21" Kod="XDR" CurrencyCode="XDR"><Unit>1</Unit><ForexBuying></ForexBuying></Currency>
</Tarih_Date>""".encode()


CANLIDOVIZ_HTML = """<div class="wide-currency-price">
  <span cid="32" dp="2" dt="amount" data-incr="true" class="text-theme">
    5.944,72
  </span>
  <span cid="32" cp="5.915,78" dt="change" data-incr="true" class="wide-percentage-badge">%0,49</span>
</div>
<span cid="20" dt="amount" class="text-theme">71,8200</span>
<span cid="20" cp="70,8329" dt="change">%1,39</span>
<span cid="12" dp="2" dt="amount">3.636,37</span>
<span cid="12" cp="3.610,39" dt="change">%0,72</span>
<span cid="32" dt="amount">9.999,99</span>
"""

FRED_CSV = "observation_date,DGS10\n2025-12-31,4.00\n2026-10-30,4.20\n2026-11-27,\n2026-11-28,4.30\n2026-12-01,4.35\n"


def test_parse_tcmb_divides_by_unit_and_skips_empty():
    day, rates = mf.parse_tcmb_xml(tcmb_xml(date(2026, 12, 1), 50.0, 31.0))
    assert day == date(2026, 12, 1)
    assert rates["USD"] == 50.0
    assert rates["JPY"] == pytest.approx(0.31)
    assert "XDR" not in rates


def test_parse_fred_skips_missing_values():
    points = mf.parse_fred_csv(FRED_CSV)
    assert points[-1] == (date(2026, 12, 1), 4.35)
    assert date(2026, 11, 27) not in [d for d, _ in points]


def test_summarize_rate_in_basis_points_and_price_in_percent():
    points = mf.parse_fred_csv(FRED_CSV)
    s = mf.summarize(points, "rate")
    assert s["ch_1d"] == 5.0        # 4.30 -> 4.35
    assert s["ch_1m"] == 15.0       # 4.20 (30 Oct) -> 4.35
    assert s["ch_ytd"] == 35.0      # 4.00 (31 Dec) -> 4.35
    p = mf.summarize([(date(2025, 12, 31), 100.0), (date(2026, 12, 1), 110.0)], "price")
    assert p["ch_ytd"] == 10.0
    assert p["ch_1d"] == 10.0
    assert mf.summarize([(date(2026, 12, 1), 5.0)], "price")["ch_1d"] is None


class FakeResponse:
    def __init__(self, status, body=b""):
        self.status_code = status
        self.content = body if isinstance(body, bytes) else body.encode()
        self.text = self.content.decode()


def fake_network(fail_fred=False, fail_tcmb=False):
    today = date(2026, 12, 1)

    def get(url, params=None):
        if url == mf.FRED_CSV_URL:
            if fail_fred:
                raise httpx.ConnectError("no route")
            if params["id"] == "DEXUSEU":
                return FakeResponse(404, "not found")
            return FakeResponse(200, FRED_CSV.replace("DGS10", params["id"]))
        if url == mf.CANLIDOVIZ_URL:
            return FakeResponse(200, CANLIDOVIZ_HTML)
        if fail_tcmb:
            raise httpx.ConnectError("no route")
        if url == mf.TCMB_TODAY_URL:
            return FakeResponse(200, tcmb_xml(today, 50.0))
        # archive: only 27.11, 31.10 and 31.12.2025 exist (holidays/weekends in between)
        archive = {
            "27112026": tcmb_xml(date(2026, 11, 27), 49.0),
            "31102026": tcmb_xml(date(2026, 10, 31), 45.0),
            "31122025": tcmb_xml(date(2025, 12, 31), 40.0),
        }
        key = url.rsplit("/", 1)[1].removesuffix(".xml")
        return FakeResponse(200, archive[key]) if key in archive else FakeResponse(404, "")

    return get


def test_parse_canlidoviz_ticker():
    prices = mf.parse_canlidoviz(CANLIDOVIZ_HTML)
    assert prices["32"] == (5944.72, 5915.78)   # first occurrence wins
    assert prices["20"] == (71.82, 70.8329)
    with pytest.raises(mf.MarketFeedError):
        mf.parse_canlidoviz("<html>nothing here</html>")


def test_gram_gold_quote_has_only_a_daily_change(monkeypatch):
    monkeypatch.setattr(mf, "http_get", fake_network())
    mf.clear_cache()
    q = mf.quotes(["GOLDGRAMTRY", "XAUUSD"])["quotes"]
    assert q["GOLDGRAMTRY"]["last"] == 5944.72
    assert q["GOLDGRAMTRY"]["ch_1d"] == pytest.approx(0.49)
    assert q["GOLDGRAMTRY"]["ch_1m"] is None and q["GOLDGRAMTRY"]["ch_ytd"] is None
    assert q["XAUUSD"]["last"] == 3636.37
    mf.clear_cache()


def test_catalog_lists_every_menu_in_four_languages():
    cat = mf.catalog()
    ids = [g["id"] for g in cat["groups"]]
    assert ids == ["fx_try", "fx_world", "metals", "indices", "rates", "commodities", "crypto", "risk"]
    codes = [it["code"] for g in cat["groups"] for it in g["items"]]
    assert len(codes) == len(set(codes))
    for g in cat["groups"]:
        assert set(g["name"]) == set(mf.LANGS)
        for it in g["items"]:
            assert set(it["name"]) == set(mf.LANGS) and all(it["name"].values())
        # defaults only point at instruments that have a source
        avail = {it["code"] for it in g["items"] if it["available"]}
        assert set(g["default"]) <= avail
    metals = {it["code"]: it["available"] for g in cat["groups"] if g["id"] == "metals" for it in g["items"]}
    assert metals["GOLDGRAMTRY"] and metals["SILVERGRAMTRY"] and metals["XAUUSD"]
    assert not metals["XPTUSD"]


def test_quotes_combine_sources_and_report_row_errors(monkeypatch):
    monkeypatch.setattr(mf, "http_get", fake_network())
    mf.clear_cache()
    data = mf.quotes(["USDTRY", "EURTRY", "US10Y", "EURUSD", "XPTUSD", "COPPER", "NOPE"],
                     today=date(2026, 12, 1))["quotes"]
    usd = data["USDTRY"]
    assert usd["last"] == 50.0 and usd["date"] == "2026-12-01"
    assert usd["ch_1d"] == pytest.approx(2.04)    # vs 27.11 (49)
    assert usd["ch_1m"] == pytest.approx(11.11)   # vs 31.10 (45)
    assert usd["ch_ytd"] == 25.0                  # vs 31.12.2025 (40)
    assert "not in today's TCMB bulletin" in data["EURTRY"]["error"]
    assert data["US10Y"]["ch_1d"] == 5.0
    assert "HTTP 404" in data["EURUSD"]["error"]
    assert data["XPTUSD"]["unavailable"] is True
    assert data["COPPER"]["ch_1d"] is None        # monthly series: no 1-day change
    assert "NOPE" not in data
    mf.clear_cache()


def test_quotes_survive_a_source_being_down(monkeypatch):
    monkeypatch.setattr(mf, "http_get", fake_network(fail_fred=True))
    mf.clear_cache()
    data = mf.quotes(["USDTRY", "US10Y"], today=date(2026, 12, 1))["quotes"]
    assert data["USDTRY"]["last"] == 50.0
    assert "FRED unreachable" in data["US10Y"]["error"]

    monkeypatch.setattr(mf, "http_get", fake_network(fail_tcmb=True))
    mf.clear_cache()
    data = mf.quotes(["USDTRY", "US10Y"], today=date(2026, 12, 1))["quotes"]
    assert "TCMB unreachable" in data["USDTRY"]["error"]
    assert data["US10Y"]["last"] == 4.35
    mf.clear_cache()


def test_api_only_fetches_what_is_asked_and_caches(monkeypatch):
    calls = []
    network = fake_network()

    def counting(url, params=None):
        calls.append(params["id"] if params else url)
        return network(url, params)

    monkeypatch.setattr(mf, "http_get", counting)
    mf.clear_cache()
    client = TestClient(app, client=("127.0.0.1", 50000))
    r = client.get("/api/v1/market/quotes", params={"codes": "US10Y,SP500"})
    assert r.status_code == 200
    assert set(r.json()["quotes"]) == {"US10Y", "SP500"}
    assert sorted(calls) == ["DGS10", "SP500"]      # no TCMB, no other series
    assert client.get("/api/v1/market/quotes", params={"codes": "US10Y", "refresh": "true"}).status_code == 200
    assert len(calls) == 2                           # refresh within a minute: still cached
    assert client.get("/api/v1/market/catalog").json()["languages"] == ["en", "de", "es", "tr"]
    mf.clear_cache()


def test_market_page_renders():
    r = TestClient(app, client=("127.0.0.1", 50000)).get("/market-network")
    assert r.status_code == 200
    assert "marketMenus" in r.text and "marketLang" in r.text
