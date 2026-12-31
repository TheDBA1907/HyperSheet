import json
from datetime import date

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.api.v1 import hyper as hyper_api
from app.services import market_feed
from app.storage.hyperfile import HyperFile, HyperFileError

# Server: market data only (not user data).
router = APIRouter(prefix="/market", tags=["market"])
# Browser only (app/local_app.py): makes a workbook, so it never runs on the server.
local_router = APIRouter(prefix="/market", tags=["market"])

MAX_SHEET_CODES = 200

# Names used in the sheet the market data is copied into, per UI language
SHEET_NAMES = {
    "en": {"instrument": "Instrument", "measure": "Measure", "values": ["Last", "1D", "1M", "YTD"]},
    "de": {"instrument": "Instrument", "measure": "Kennzahl", "values": ["Letzter", "1T", "1M", "Lfd. J."]},
    "es": {"instrument": "Instrumento", "measure": "Medida", "values": ["Último", "1D", "1M", "En el año"]},
    "tr": {"instrument": "Araç", "measure": "Measures", "values": ["Son", "1G", "1A", "Yılbaşı"]},
}
VALUE_KEYS = ["last", "ch_1d", "ch_1m", "ch_ytd"]


@router.get("/catalog")
def market_catalog():
    """All instruments by menu (names in en/de/es/tr), with default selections."""
    return market_feed.catalog()


@router.get("/quotes")
def market_quotes(codes: str = "", refresh: bool = False):
    """End-of-day values for the given comma-separated codes (TCMB + FRED, cached 30 min)."""
    wanted = [c.strip() for c in codes.split(",") if c.strip()]
    return market_feed.quotes(wanted, refresh=refresh)


@router.get("/usd-months")
def market_usd_months():
    """Average TCMB dollar rate of every month. The answer is the same for everyone: nothing about the
    user's workbook is asked or needed."""
    return {"months": market_feed.monthly_usd()}


class ToSheetRequest(BaseModel):
    codes: list[str]
    name: str
    lang: str = "en"
    overwrite: bool = False


@local_router.post("/to-sheet")
def market_to_sheet(req: ToSheetRequest):
    """Copy the selected instruments into a new HyperSheet file: Instrument × Measure.

    Values are a snapshot (the file does not update by itself). Changes of
    interest rates are in basis points, of everything else in %.
    """
    lang = req.lang if req.lang in SHEET_NAMES else "en"
    names = SHEET_NAMES[lang]
    codes = [c for c in dict.fromkeys(req.codes) if c in market_feed.ITEMS][:MAX_SHEET_CODES]
    if not codes:
        raise HTTPException(400, "Önce piyasa sayfasında araç seçin")

    path = hyper_api._hyper_path(req.name)
    quotes = market_feed.quotes(codes)["quotes"]

    instruments, cells = [], []
    for code in codes:
        label = market_feed.ITEMS[code]["name"][lang]
        instruments.append(label)
        q = quotes.get(code, {})
        for measure, key in zip(names["values"], VALUE_KEYS):
            value = q.get(key)
            if value is not None:
                cells.append(({names["instrument"]: label, names["measure"]: measure}, value))

    with hyper_api._WRITE_LOCK:
        hyper_api.WORKBOOKS_DIR.mkdir(exist_ok=True)
        if path.exists():
            if not req.overwrite:
                raise HTTPException(409, f"'{path.stem}' adında bir dosya zaten var")
            path.unlink()
        f = HyperFile.create(path)
        try:
            f.add_dimension(names["instrument"], instruments)
            f.add_dimension(names["measure"], names["values"])
            f.set_meta("measure_dimension", names["measure"])
            f.set_meta("source_file", f"Market Data {date.today().isoformat()}")
            f.set_meta("layout", json.dumps({
                "rows": [names["instrument"]],
                "columns": [names["measure"]],
                "filterDims": [],
                "filters": {},
            }))
            f.set_cells(cells)
        except HyperFileError as error:
            f.close()
            path.unlink(missing_ok=True)
            raise HTTPException(400, str(error))
        f.close()
    return {"name": path.stem, "instruments": len(instruments), "cells": len(cells)}
