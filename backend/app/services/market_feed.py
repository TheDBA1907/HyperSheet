"""Market data from free official sources, chosen per instrument.

Sources (no API key needed):
- TCMB (Central Bank of the Republic of Türkiye) daily indicative rates:
  https://www.tcmb.gov.tr/kurlar/today.xml and /kurlar/YYYYMM/DDMMYYYY.xml
- FRED (Federal Reserve Bank of St. Louis) series as CSV:
  https://fred.stlouisfed.org/graph/fredgraph.csv?id=SERIES&cosd=YYYY-MM-DD

- canlidoviz.com (TEMPORARY, for testing only: no data licence): free-market
  gold/silver prices parsed from the page's price ticker.

TCMB and FRED publish end-of-day (or monthly) data, not live prices. Instruments with
source=None are listed in the menus but need a (usually licensed) provider.
Results are cached per source/series; one failing source never breaks others.
"""

from __future__ import annotations

import csv
import io
import json
import threading
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path

import httpx

TCMB_TODAY_URL = "https://www.tcmb.gov.tr/kurlar/today.xml"
TCMB_ARCHIVE_URL = "https://www.tcmb.gov.tr/kurlar/{ym}/{dmy}.xml"
FRED_CSV_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"
CANLIDOVIZ_URL = "https://canlidoviz.com/altin-fiyatlari/gram-altin"

CACHE_SECONDS = 30 * 60
MIN_REFRESH_SECONDS = 60
ERROR_CACHE_SECONDS = 2 * 60  # a failed source is retried sooner
HTTP_TIMEOUT = 15.0
TCMB_LOOKBACK_DAYS = 10  # holidays: step back at most this many days
MAX_CODES_PER_REQUEST = 200

LANGS = ("en", "de", "es", "tr")


def N(en, de=None, es=None, tr=None):
    """Name in the four UI languages (missing ones fall back to English)."""
    return {"en": en, "de": de or en, "es": es or en, "tr": tr or en}


def I(code, name, source=None, series=None, kind="price", freq="D"):
    """One instrument. kind: price -> changes in %, rate -> changes in basis points."""
    if isinstance(name, str):
        name = N(name)
    return {"code": code, "name": name, "source": source, "series": series, "kind": kind, "freq": freq}


def _tcmb(code, label=None):
    return I(f"{code}TRY", label or f"{code}/TRY", "tcmb", code)


CATALOG = [
    {
        "id": "fx_try",
        "name": N("TRY rates", "TRY-Kurse", "Tipos TRY", "TL kurları"),
        "default": ["USDTRY", "EURTRY", "GBPTRY", "CHFTRY", "JPYTRY", "CNYTRY"],
        "items": [_tcmb(c) for c in (
            "USD", "EUR", "GBP", "CHF", "JPY", "CNY", "AUD", "CAD", "DKK", "SEK", "NOK",
            "SAR", "KWD", "QAR", "AED", "RUB", "RON", "PKR", "KRW", "AZN", "KZT",
        )] + [_tcmb("XDR", N("SDR/TRY (IMF special drawing right)", "SZR/TRY (IWF-Sonderziehungsrecht)",
                             "DEG/TRY (derecho especial de giro del FMI)", "SDR/TRY (IMF özel çekme hakkı)"))],
    },
    {
        "id": "fx_world",
        "name": N("Currencies", "Währungen", "Divisas", "Dövizler"),
        "default": ["EURUSD", "GBPUSD", "USDJPY", "USDCHF", "USDCNY", "USDBROAD"],
        "items": [
            I("EURUSD", "EUR/USD", "fred", "DEXUSEU"),
            I("GBPUSD", "GBP/USD", "fred", "DEXUSUK"),
            I("AUDUSD", "AUD/USD", "fred", "DEXUSAL"),
            I("NZDUSD", "NZD/USD", "fred", "DEXUSNZ"),
            I("USDJPY", "USD/JPY", "fred", "DEXJPUS"),
            I("USDCHF", "USD/CHF", "fred", "DEXSZUS"),
            I("USDCNY", "USD/CNY", "fred", "DEXCHUS"),
            I("USDCAD", "USD/CAD", "fred", "DEXCAUS"),
            I("USDSEK", "USD/SEK", "fred", "DEXSDUS"),
            I("USDNOK", "USD/NOK", "fred", "DEXNOUS"),
            I("USDDKK", "USD/DKK", "fred", "DEXDNUS"),
            I("USDMXN", "USD/MXN", "fred", "DEXMXUS"),
            I("USDBRL", "USD/BRL", "fred", "DEXBZUS"),
            I("USDINR", "USD/INR", "fred", "DEXINUS"),
            I("USDKRW", "USD/KRW", "fred", "DEXKOUS"),
            I("USDSGD", "USD/SGD", "fred", "DEXSIUS"),
            I("USDHKD", "USD/HKD", "fred", "DEXHKUS"),
            I("USDZAR", "USD/ZAR", "fred", "DEXSFUS"),
            I("USDTHB", "USD/THB", "fred", "DEXTHUS"),
            I("USDBROAD", N("US dollar index (broad)", "US-Dollar-Index (breit)",
                            "Índice del dólar (amplio)", "Dolar endeksi (geniş)"), "fred", "DTWEXBGS"),
        ],
    },
    {
        "id": "metals",
        "name": N("Precious metals", "Edelmetalle", "Metales preciosos", "Değerli madenler"),
        "default": [],
        "items": [
            I("GOLDGRAMTRY", N("Gold, gram (TRY)", "Gold, Gramm (TRY)", "Oro, gramo (TRY)", "Gram altın (TL)"), "canlidoviz", "32"),
            I("SILVERGRAMTRY", N("Silver, gram (TRY)", "Silber, Gramm (TRY)", "Plata, gramo (TRY)", "Gram gümüş (TL)"), "canlidoviz", "20"),
            I("XAUUSD", N("Gold (USD/oz)", "Gold (USD/Unze)", "Oro (USD/onza)", "Altın (USD/ons)"), "canlidoviz", "12"),
            I("XAGUSD", N("Silver (USD/oz)", "Silber (USD/Unze)", "Plata (USD/onza)", "Gümüş (USD/ons)")),
            I("XPTUSD", N("Platinum (USD/oz)", "Platin (USD/Unze)", "Platino (USD/onza)", "Platin (USD/ons)")),
            I("XPDUSD", N("Palladium (USD/oz)", "Palladium (USD/Unze)", "Paladio (USD/onza)", "Paladyum (USD/ons)")),
        ],
    },
    {
        "id": "indices",
        "name": N("Stock markets", "Börsen", "Bolsas", "Borsalar"),
        "default": ["SP500", "NASDAQ100", "DJIA"],
        "items": [
            I("SP500", "S&P 500", "fred", "SP500"),
            I("NASDAQCOM", "Nasdaq Composite", "fred", "NASDAQCOM"),
            I("NASDAQ100", "Nasdaq 100", "fred", "NASDAQ100"),
            I("DJIA", "Dow Jones Industrial Average", "fred", "DJIA"),
            I("NIKKEI225", "Nikkei 225", "fred", "NIKKEI225"),
            I("BIST100", "BIST 100"),
            I("BIST30", "BIST 30"),
            I("DAX", "DAX 40"),
            I("FTSE100", "FTSE 100"),
            I("CAC40", "CAC 40"),
            I("STOXX50", "Euro Stoxx 50"),
            I("HANGSENG", "Hang Seng"),
            I("SHCOMP", N("Shanghai Composite", "Shanghai Composite", "Shanghái Compuesto", "Şanghay Bileşik")),
        ],
    },
    {
        "id": "rates",
        "name": N("Interest rates", "Zinsen", "Tipos de interés", "Faizler"),
        "default": ["FEDFUNDS", "US2Y", "US10Y", "US10Y_REAL"],
        "items": [
            I("FEDFUNDS", N("Fed funds (effective)", "Fed Funds (effektiv)", "Fondos federales (efectivo)", "Fed fonlama faizi (efektif)"), "fred", "DFF", "rate"),
            I("ECBDEPO", N("ECB deposit facility rate", "EZB-Einlagesatz", "Tipo de la facilidad de depósito del BCE", "ECB mevduat faizi"), "fred", "ECBDFR", "rate"),
            I("US1M", N("US 1-month T-bill", "US-T-Bill 1 Monat", "Letra del Tesoro EE. UU. 1 mes", "ABD 1 aylık bono"), "fred", "DGS1MO", "rate"),
            I("US3M", N("US 3-month T-bill", "US-T-Bill 3 Monate", "Letra del Tesoro EE. UU. 3 meses", "ABD 3 aylık bono"), "fred", "DGS3MO", "rate"),
            I("US1Y", N("US 1-year yield", "US-Rendite 1 Jahr", "Rendimiento EE. UU. 1 año", "ABD 1 yıllık faiz"), "fred", "DGS1", "rate"),
            I("US2Y", N("US 2-year yield", "US-Rendite 2 Jahre", "Rendimiento EE. UU. 2 años", "ABD 2 yıllık faiz"), "fred", "DGS2", "rate"),
            I("US5Y", N("US 5-year yield", "US-Rendite 5 Jahre", "Rendimiento EE. UU. 5 años", "ABD 5 yıllık faiz"), "fred", "DGS5", "rate"),
            I("US10Y", N("US 10-year yield", "US-Rendite 10 Jahre", "Rendimiento EE. UU. 10 años", "ABD 10 yıllık faiz"), "fred", "DGS10", "rate"),
            I("US30Y", N("US 30-year yield", "US-Rendite 30 Jahre", "Rendimiento EE. UU. 30 años", "ABD 30 yıllık faiz"), "fred", "DGS30", "rate"),
            I("US10Y_REAL", N("US 10-year real yield", "US-Realrendite 10 Jahre", "Rendimiento real EE. UU. 10 años", "ABD 10 yıllık reel faiz"), "fred", "DFII10", "rate"),
            I("US10Y_BE", N("US 10-year breakeven inflation", "US-Breakeven-Inflation 10 Jahre", "Inflación implícita EE. UU. 10 años", "ABD 10 yıllık enflasyon beklentisi"), "fred", "T10YIE", "rate"),
            I("US10Y2Y", N("US 10y − 2y spread", "US-Spread 10J − 2J", "Diferencial EE. UU. 10a − 2a", "ABD 10y − 2y farkı"), "fred", "T10Y2Y", "rate"),
            I("TCMB_POLICY", N("TCMB policy rate", "TCMB-Leitzins", "Tipo oficial del TCMB", "TCMB politika faizi"), kind="rate"),
            I("TR2Y", N("Türkiye 2-year bond yield", "Türkei-Rendite 2 Jahre", "Rendimiento Turquía 2 años", "Türkiye 2 yıllık tahvil faizi"), kind="rate"),
            I("TR10Y", N("Türkiye 10-year bond yield", "Türkei-Rendite 10 Jahre", "Rendimiento Turquía 10 años", "Türkiye 10 yıllık tahvil faizi"), kind="rate"),
            I("DE10Y", N("Germany 10-year bond yield", "Bund-Rendite 10 Jahre", "Rendimiento Alemania 10 años", "Almanya 10 yıllık tahvil faizi"), kind="rate"),
        ],
    },
    {
        "id": "commodities",
        "name": N("Commodities", "Rohstoffe", "Materias primas", "Emtia"),
        "default": ["BRENT", "WTI", "NATGAS"],
        "items": [
            I("BRENT", N("Brent crude (USD/bbl)", "Brent-Rohöl (USD/Barrel)", "Crudo Brent (USD/barril)", "Brent petrol (USD/varil)"), "fred", "DCOILBRENTEU"),
            I("WTI", N("WTI crude (USD/bbl)", "WTI-Rohöl (USD/Barrel)", "Crudo WTI (USD/barril)", "WTI petrol (USD/varil)"), "fred", "DCOILWTICO"),
            I("NATGAS", N("Natural gas, Henry Hub (USD/MMBtu)", "Erdgas, Henry Hub (USD/MMBtu)", "Gas natural, Henry Hub (USD/MMBtu)", "Doğalgaz, Henry Hub (USD/MMBtu)"), "fred", "DHHNGSP"),
            I("COPPER", N("Copper (USD/t, monthly)", "Kupfer (USD/t, monatlich)", "Cobre (USD/t, mensual)", "Bakır (USD/ton, aylık)"), "fred", "PCOPPUSDM", freq="M"),
            I("ALUMINIUM", N("Aluminium (USD/t, monthly)", "Aluminium (USD/t, monatlich)", "Aluminio (USD/t, mensual)", "Alüminyum (USD/ton, aylık)"), "fred", "PALUMUSDM", freq="M"),
            I("NICKEL", N("Nickel (USD/t, monthly)", "Nickel (USD/t, monatlich)", "Níquel (USD/t, mensual)", "Nikel (USD/ton, aylık)"), "fred", "PNICKUSDM", freq="M"),
            I("ZINC", N("Zinc (USD/t, monthly)", "Zink (USD/t, monatlich)", "Zinc (USD/t, mensual)", "Çinko (USD/ton, aylık)"), "fred", "PZINCUSDM", freq="M"),
            I("WHEAT", N("Wheat (USD/t, monthly)", "Weizen (USD/t, monatlich)", "Trigo (USD/t, mensual)", "Buğday (USD/ton, aylık)"), "fred", "PWHEAMTUSDM", freq="M"),
            I("CORN", N("Corn (USD/t, monthly)", "Mais (USD/t, monatlich)", "Maíz (USD/t, mensual)", "Mısır (USD/ton, aylık)"), "fred", "PMAIZMTUSDM", freq="M"),
            I("SOYBEANS", N("Soybeans (USD/t, monthly)", "Sojabohnen (USD/t, monatlich)", "Soja (USD/t, mensual)", "Soya fasulyesi (USD/ton, aylık)"), "fred", "PSOYBUSDM", freq="M"),
            I("COFFEE", N("Coffee, arabica (US cents/lb, monthly)", "Kaffee, Arabica (US-Cent/lb, monatlich)", "Café arábica (centavos/lb, mensual)", "Kahve, arabica (sent/lb, aylık)"), "fred", "PCOFFOTMUSDM", freq="M"),
            I("SUGAR", N("Sugar (US cents/lb, monthly)", "Zucker (US-Cent/lb, monatlich)", "Azúcar (centavos/lb, mensual)", "Şeker (sent/lb, aylık)"), "fred", "PSUGAISAUSDM", freq="M"),
            I("COTTON", N("Cotton (US cents/lb, monthly)", "Baumwolle (US-Cent/lb, monatlich)", "Algodón (centavos/lb, mensual)", "Pamuk (sent/lb, aylık)"), "fred", "PCOTTINDUSDM", freq="M"),
        ],
    },
    {
        "id": "crypto",
        "name": N("Crypto", "Krypto", "Cripto", "Kripto"),
        "default": ["BTCUSD", "ETHUSD"],
        "items": [
            I("BTCUSD", "Bitcoin (USD)", "fred", "CBBTCUSD"),
            I("ETHUSD", "Ether (USD)", "fred", "CBETHUSD"),
            I("LTCUSD", "Litecoin (USD)", "fred", "CBLTCUSD"),
            I("BCHUSD", "Bitcoin Cash (USD)", "fred", "CBBCHUSD"),
        ],
    },
    {
        "id": "risk",
        "name": N("Risk", "Risiko", "Riesgo", "Risk"),
        "default": ["VIX", "US_HY"],
        "items": [
            I("VIX", N("VIX volatility index", "VIX-Volatilitätsindex", "Índice de volatilidad VIX", "VIX oynaklık endeksi"), "fred", "VIXCLS"),
            I("VXN", N("Nasdaq 100 volatility (VXN)", "Nasdaq-100-Volatilität (VXN)", "Volatilidad Nasdaq 100 (VXN)", "Nasdaq 100 oynaklığı (VXN)"), "fred", "VXNCLS"),
            I("US_HY", N("US high-yield spread", "US-Hochzins-Spread", "Diferencial high yield EE. UU.", "ABD yüksek getirili tahvil farkı"), "fred", "BAMLH0A0HYM2", "rate"),
            I("US_IG", N("US investment-grade spread", "US-Investment-Grade-Spread", "Diferencial grado de inversión EE. UU.", "ABD yatırım yapılabilir tahvil farkı"), "fred", "BAMLC0A0CM", "rate"),
            I("TR_CDS", N("Türkiye 5-year CDS", "Türkei 5-Jahres-CDS", "CDS Turquía 5 años", "Türkiye 5 yıllık CDS")),
        ],
    },
]

SOURCES = {
    "tcmb": {
        "name": "TCMB",
        "url": "https://www.tcmb.gov.tr/kurlar/today.xml",
        "note": N("Indicative forex buying rates, published around 15:30 on business days",
                  "Indikative Devisenankaufskurse, an Werktagen gegen 15:30 veröffentlicht",
                  "Tipos indicativos de compra de divisas, publicados hacia las 15:30 en días hábiles",
                  "Gösterge niteliğinde döviz alış kurları, iş günleri 15:30 civarı yayımlanır"),
    },
    "fred": {
        "name": "FRED",
        "url": "https://fred.stlouisfed.org/",
        "note": N("Federal Reserve Bank of St. Louis; end-of-day values, usually one business day behind",
                  "Federal Reserve Bank of St. Louis; Tagesschlusswerte, meist einen Werktag verzögert",
                  "Banco de la Reserva Federal de St. Louis; valores de cierre, normalmente con un día hábil de retraso",
                  "St. Louis Fed; gün sonu değerleri, genelde bir iş günü geriden gelir"),
    },
}

SOURCES["canlidoviz"] = {
    "name": "Canlı Döviz",
    "url": "https://canlidoviz.com/altin-fiyatlari/gram-altin",
    "note": N("Free-market gold and silver prices from canlidoviz.com; temporary source for testing, no data licence",
              "Freimarktpreise für Gold und Silber von canlidoviz.com; vorläufige Testquelle, keine Datenlizenz",
              "Precios de oro y plata del mercado libre de canlidoviz.com; fuente provisional de prueba, sin licencia de datos",
              "canlidoviz.com serbest piyasa altın ve gümüş fiyatları; deneme için geçici kaynak, veri lisansı yok"),
}

ITEMS = {item["code"]: item for group in CATALOG for item in group["items"]}


def formula_codes() -> frozenset[str]:
    """Codes usable in HyperSheet formulas (instruments that have a source)."""
    return frozenset(code for code, it in ITEMS.items() if it["source"])


class MarketFeedError(Exception):
    pass


def http_get(url: str, params: dict | None = None) -> httpx.Response:
    """Single place for network access (tests replace this)."""
    return httpx.get(url, params=params, timeout=HTTP_TIMEOUT, follow_redirects=True,
                     headers={"User-Agent": "HyperSheet market data"})


def catalog() -> dict:
    groups = []
    for g in CATALOG:
        groups.append({
            "id": g["id"],
            "name": g["name"],
            "default": [c for c in g["default"] if ITEMS[c]["source"]],
            "items": [
                {"code": it["code"], "name": it["name"], "kind": it["kind"], "freq": it["freq"],
                 "source": SOURCES[it["source"]]["name"] if it["source"] else None,
                 "available": it["source"] is not None}
                for it in g["items"]
            ],
        })
    return {"groups": groups, "sources": list(SOURCES.values()), "languages": list(LANGS)}


# ---------------------------------------------------------------- parsing

def parse_tcmb_xml(content: bytes) -> tuple[date, dict[str, float]]:
    """Return (bulletin date, {code: TRY per 1 unit}) using ForexBuying."""
    try:
        root = ET.fromstring(content)
    except ET.ParseError as exc:
        raise MarketFeedError(f"TCMB: unreadable XML ({exc})") from exc
    raw_date = root.get("Tarih")
    if not raw_date:
        raise MarketFeedError("TCMB: bulletin date missing")
    day = datetime.strptime(raw_date, "%d.%m.%Y").date()
    rates: dict[str, float] = {}
    for cur in root.findall("Currency"):
        code = cur.get("CurrencyCode") or cur.get("Kod")
        value = (cur.findtext("ForexBuying") or "").strip()
        unit = (cur.findtext("Unit") or "1").strip()
        if not code or not value:
            continue
        try:
            rates[code] = float(value) / float(unit or 1)
        except ValueError:
            continue
    return day, rates


def parse_fred_csv(text: str) -> list[tuple[date, float]]:
    """Return [(date, value)] in date order, skipping missing values ('' or '.')."""
    reader = csv.reader(io.StringIO(text))
    header = next(reader, None)
    if not header or len(header) < 2:
        raise MarketFeedError("FRED: empty or unexpected CSV")
    points = []
    for row in reader:
        if len(row) < 2:
            continue
        value = row[1].strip()
        if value in ("", "."):
            continue
        try:
            points.append((date.fromisoformat(row[0].strip()), float(value)))
        except ValueError:
            continue
    points.sort()
    return points


def _tr_number(text: str) -> float:
    """'5.944,72' -> 5944.72"""
    return float(text.strip().replace(".", "").replace(",", "."))


class _TickerParser(HTMLParser):
    """Collects <span cid=".." dt="amount">value</span> and <span cid=".." cp=".." dt="change">."""

    def __init__(self):
        super().__init__()
        self.amount: dict[str, str] = {}
        self.prev: dict[str, str] = {}
        self._open: str | None = None

    def handle_starttag(self, tag, attrs):
        if tag != "span":
            return
        a = dict(attrs)
        cid, dt = a.get("cid"), a.get("dt")
        if not cid:
            return
        if dt == "amount" and cid not in self.amount:
            self._open = cid
            self.amount[cid] = ""
        elif dt == "change" and a.get("cp") and cid not in self.prev:
            self.prev[cid] = a["cp"]

    def handle_data(self, data):
        if self._open:
            self.amount[self._open] += data

    def handle_endtag(self, tag):
        if tag == "span":
            self._open = None


def parse_canlidoviz(html: str) -> dict[str, tuple[float, float | None]]:
    """{cid: (last, previous close)} from the page's price ticker."""
    p = _TickerParser()
    p.feed(html)
    out = {}
    for cid, raw in p.amount.items():
        try:
            last = _tr_number(raw)
        except ValueError:
            continue
        try:
            prev = _tr_number(p.prev[cid]) if cid in p.prev else None
        except ValueError:
            prev = None
        out[cid] = (last, prev)
    if not out:
        raise MarketFeedError("Canlı Döviz: no prices found on the page (layout changed?)")
    return out


def istanbul_today() -> date:
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("Europe/Istanbul")).date()
    except Exception:  # noqa: BLE001 - no tz database
        return date.today()


# ---------------------------------------------------------------- changes

def value_on_or_before(points: list[tuple[date, float]], day: date) -> float | None:
    found = None
    for d, v in points:
        if d <= day:
            found = v
        else:
            break
    return found


def change(latest: float, base: float | None, kind: str) -> float | None:
    if base is None:
        return None
    if kind == "rate":
        return round((latest - base) * 100, 1)  # basis points
    if base == 0:
        return None
    return round((latest / base - 1) * 100, 2)


def summarize(points: list[tuple[date, float]], kind: str, freq: str = "D") -> dict:
    if not points:
        raise MarketFeedError("no data")
    last_day, last = points[-1]
    prev = points[-2][1] if len(points) > 1 and freq == "D" else None
    return {
        "last": last,
        "date": last_day.isoformat(),
        "ch_1d": change(last, prev, kind),
        "ch_1m": change(last, value_on_or_before(points, last_day - timedelta(days=30)), kind),
        "ch_ytd": change(last, value_on_or_before(points, date(last_day.year - 1, 12, 31)), kind),
    }


# ---------------------------------------------------------------- fetching

def fetch_fred(series: str, start: date) -> list[tuple[date, float]]:
    try:
        r = http_get(FRED_CSV_URL, params={"id": series, "cosd": start.isoformat()})
    except httpx.HTTPError as exc:
        raise MarketFeedError(f"FRED unreachable ({exc.__class__.__name__})") from exc
    if r.status_code != 200:
        raise MarketFeedError(f"FRED returned HTTP {r.status_code}")
    return parse_fred_csv(r.text)


def fetch_tcmb_day(day: date) -> tuple[date, dict[str, float]] | None:
    """Bulletin for this day, or the closest earlier one (None if none found)."""
    for back in range(TCMB_LOOKBACK_DAYS):
        d = day - timedelta(days=back)
        url = TCMB_ARCHIVE_URL.format(ym=d.strftime("%Y%m"), dmy=d.strftime("%d%m%Y"))
        try:
            r = http_get(url)
        except httpx.HTTPError:
            return None
        if r.status_code == 200:
            try:
                return parse_tcmb_xml(r.content)
            except MarketFeedError:
                continue
    return None


def fetch_tcmb() -> dict[str, list[tuple[date, float]]]:
    """{code: [(date, rate)]} with the bulletins needed for 1D / 1M / YTD."""
    try:
        r = http_get(TCMB_TODAY_URL)
    except httpx.HTTPError as exc:
        raise MarketFeedError(f"TCMB unreachable ({exc.__class__.__name__})") from exc
    if r.status_code != 200:
        raise MarketFeedError(f"TCMB returned HTTP {r.status_code}")
    today_day, today_rates = parse_tcmb_xml(r.content)

    wanted = [
        today_day - timedelta(days=1),
        today_day - timedelta(days=30),
        date(today_day.year - 1, 12, 31),
    ]
    with ThreadPoolExecutor(max_workers=3) as pool:
        older = list(pool.map(fetch_tcmb_day, wanted))

    bulletins = {today_day: today_rates}
    for item in older:
        if item:
            bulletins[item[0]] = item[1]

    series: dict[str, list[tuple[date, float]]] = {}
    for d in sorted(bulletins):
        for code, value in bulletins[d].items():
            series.setdefault(code, []).append((d, value))
    return series


# ---------------------------------------------------------------- dollar rate of each month

USD_FILE = Path(__file__).resolve().parents[1] / "static" / "data" / "tcmb_usd_monthly.json"
_usd_days: dict[date, float | None] = {}    # bulletins read before; None: no bulletin (weekend, holiday)


def bundled_usd() -> dict[str, dict]:
    """The months that come with the app: {"2026-01": {"rate": 43.1, "through": "2026-01-30"}}.
    "through": the last bulletin in the average."""
    try:
        return json.loads(USD_FILE.read_text(encoding="utf-8"))["months"]
    except (OSError, ValueError, KeyError):
        return {}


def first_open_month(known: dict[str, dict]) -> tuple[int, int]:
    """The last month of the file is read again: it may not have been over yet."""
    return tuple(map(int, max(known).split("-"))) if known else (istanbul_today().year, 1)


def _usd_on(day: date) -> float | None:
    if day not in _usd_days:
        r = http_get(TCMB_ARCHIVE_URL.format(ym=day.strftime("%Y%m"), dmy=day.strftime("%d%m%Y")))
        if r.status_code not in (200, 404):
            raise MarketFeedError(f"TCMB returned HTTP {r.status_code}")
        rate = parse_tcmb_xml(r.content)[1].get("USD") if r.status_code == 200 else None
        if rate is None and day >= istanbul_today() - timedelta(days=1):
            return None                                     # may still be published: ask again next time
        _usd_days[day] = rate
    return _usd_days[day]


def fetch_usd_months(first: tuple[int, int], today: date) -> dict[str, dict]:
    """Average TCMB buying rate of each month from `first` to today. A month with a day that could not
    be read is left out: no rate, not a wrong one."""
    days, day = [], date(*first, 1)
    while day <= today:
        if day.weekday() < 5:
            days.append(day)
        day += timedelta(days=1)

    def read(day):
        try:
            return _usd_on(day)
        except (httpx.HTTPError, MarketFeedError) as exc:
            return exc

    with ThreadPoolExecutor(max_workers=4) as pool:
        found = list(pool.map(read, days))
    months: dict[str, list] = {}
    for day, rate in zip(days, found):
        months.setdefault(day.strftime("%Y-%m"), []).append((day, rate))
    out = {}
    for month, points in months.items():
        rates = [(d, r) for d, r in points if r is not None]
        if rates and not any(isinstance(r, Exception) for _, r in rates):
            out[month] = {"rate": round(sum(r for _, r in rates) / len(rates), 6), "through": rates[-1][0].isoformat()}
    return out


def monthly_usd() -> dict[str, dict]:
    """The months of the file and the ones after it. Asks TCMB for all of them, whatever the workbook holds."""
    known = bundled_usd()
    newer = _cache.get("tcmb-usd-months", lambda: fetch_usd_months(first_open_month(known), istanbul_today()))
    return {**known, **({} if isinstance(newer, Exception) else newer)}


# The rates the formulas use: {(2026, 1): 43.1}. In the browser the page gives them (app/browser/runtime.py).
usd_rates: dict[tuple[int, int], float] = {}
usd_through: list[str] = []     # [the last day in them]


def set_usd_rates(months: dict[str, dict]) -> bool:
    """True when something is new."""
    new = {tuple(map(int, m.split("-"))): float(v["rate"]) for m, v in months.items()}
    changed = any(usd_rates.get(k) != v for k, v in new.items())
    usd_rates.update(new)
    usd_through[:] = [max([*usd_through, *(v["through"] for v in months.values())], default="")]
    return changed


def fetch_canlidoviz() -> dict[str, list[tuple[date, float]]]:
    """{cid: [(yesterday, previous close), (today, last)]} — only 1D change is known."""
    try:
        r = http_get(CANLIDOVIZ_URL)
    except httpx.HTTPError as exc:
        raise MarketFeedError(f"Canlı Döviz unreachable ({exc.__class__.__name__})") from exc
    if r.status_code != 200:
        raise MarketFeedError(f"Canlı Döviz returned HTTP {r.status_code}")
    today = istanbul_today()
    series = {}
    for cid, (last, prev) in parse_canlidoviz(r.text).items():
        points = [(today - timedelta(days=1), prev)] if prev is not None else []
        series[cid] = points + [(today, last)]
    return series


# ---------------------------------------------------------------- cache

class _Cache:
    """Per-key cache: {key: (monotonic time, value or exception)}; one lock per key."""

    def __init__(self):
        self._data: dict = {}
        self._locks: dict = {}
        self._guard = threading.Lock()

    def _lock(self, key):
        with self._guard:
            return self._locks.setdefault(key, threading.Lock())

    def get(self, key, loader, refresh=False):
        with self._lock(key):
            hit = self._data.get(key)
            if hit is not None:
                age = time.monotonic() - hit[0]
                ttl = ERROR_CACHE_SECONDS if isinstance(hit[1], Exception) else CACHE_SECONDS
                if age < ttl and not (refresh and age >= MIN_REFRESH_SECONDS):
                    return hit[1]
            try:
                value = loader()
            except Exception as exc:  # noqa: BLE001 - shown per row, retried on next refresh
                value = exc
            self._data[key] = (time.monotonic(), value)
            return value

    def clear(self):
        with self._guard:
            self._data.clear()


_cache = _Cache()


def clear_cache() -> None:
    _cache.clear()


def quotes(codes: list[str], refresh: bool = False, today: date | None = None) -> dict:
    """{fetched_at, quotes: {code: {last, date, ch_1d, ch_1m, ch_ytd} | {error}}}"""
    today = today or date.today()
    fred_start = date(today.year - 1, 12, 1)
    wanted = [c for c in dict.fromkeys(codes) if c in ITEMS][:MAX_CODES_PER_REQUEST]

    loaders = {}
    for code in wanted:
        it = ITEMS[code]
        if it["source"] == "tcmb":
            loaders["tcmb"] = fetch_tcmb
        elif it["source"] == "canlidoviz":
            loaders["canlidoviz"] = fetch_canlidoviz
        elif it["source"] == "fred":
            series = it["series"]
            loaders[("fred", series)] = (lambda s=series: fetch_fred(s, fred_start))

    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = {key: pool.submit(_cache.get, key, fn, refresh) for key, fn in loaders.items()}
        loaded = {key: f.result() for key, f in futures.items()}

    out = {}
    for code in wanted:
        it = ITEMS[code]
        if not it["source"]:
            out[code] = {"error": "no data source yet", "unavailable": True}
            continue
        if it["source"] in ("tcmb", "canlidoviz"):
            data = loaded[it["source"]]
            if not isinstance(data, Exception):
                missing = "not in today's TCMB bulletin" if it["source"] == "tcmb" else "not found on the Canlı Döviz page"
                data = data.get(it["series"]) or MarketFeedError(missing)
        else:
            data = loaded[("fred", it["series"])]
        if isinstance(data, Exception):
            out[code] = {"error": str(data) or data.__class__.__name__}
            continue
        try:
            out[code] = summarize(data, it["kind"], it["freq"])
        except MarketFeedError as exc:
            out[code] = {"error": str(exc)}

    return {"fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "quotes": out}
