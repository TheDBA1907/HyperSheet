"""HyperSheet dosya API'si (DuckDB .hyper dosyalari).

Uc noktalar (/api/v1/hyper):
  POST /import/preview          Excel yukle (ya da onceki yuklemeyi kullan), rol tahmini al
  POST /import/commit           Onaylanan rollerle .hyper dosyasi olustur
  POST /import/sql              SQL Server'dan sorgu sonucu (sonra /import/commit)
  POST /import/xray             Excel rontgeni: dosya ne hesapliyor, kalibi bozan hucreler
  POST /import/xray/commit      Rontgenin buldugu yapiyla .hyper olustur
  POST /untangle                CSV yukle: Untangle Data (satir sayisi, ilk soru)
  POST /untangle/{id}           Cevaplarla kaynaktan yeniden temizle; sheet=true: temiz sayfa + rapor
  DELETE /untangle/{id}         Yuklenen kopyayi sil
  GET  /files                   .hyper dosyalarini listele
  GET  /files/{name}/model      Boyutlar ve elemanlar
  POST /files/{name}/pivot      Pivot sorgusu
  POST /files/{name}/rows       Tablodaki bir sayiyi olusturan satirlar
  POST /files/{name}/cells      Hucrelere deger yaz (veri girisi)
  POST /files/{name}/formulas   Formul ekle / guncelle (Kâr = Gelir - Gider)
  DELETE /files/{name}/formulas Formulu sil
  PUT  /files/{name}/formats    Bicimler (hizalama): olcuye / boyuta bagli
  PUT  /files/{name}/layout     Pivot duzeni (satir / sutun / filtre), dosyayla birlikte saklanir
  POST /files/{name}/update/plan   Yeni dosyanin sutunlari bu kitaba nasil oturur
  POST /files/{name}/update     Yeni veriyle guncelle (formuller, duzen kalir)
  POST /files/{name}/export     Gorunen pivotu indir (?format=xlsx | csv | txt)
  POST /files/{name}/members    Yeni eleman (pivotta satir / sutun ekle)
  GET  /files/{name}/members/usage   Silmeden once etkisi
  DELETE /files/{name}/members  Eleman sil (her yerden, verisiyle)
"""

from __future__ import annotations

import json
import re
import shutil
import threading
import uuid
from pathlib import Path
from typing import Literal

from urllib.parse import quote

from fastapi import APIRouter, File, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel, Field

from app.services import cellstyles, xls_convert, excel_xray, export_service, import_service, market_feed, numformats, sql_source, untangle_view, workbench, xray_import
from app.storage import datelevels
from app.storage.hyperfile import HyperFile, HyperFileError

router = APIRouter(prefix="/hyper", tags=["HyperSheet"])

BACKEND_DIR = Path(__file__).resolve().parents[3]
WORKBOOKS_DIR = BACKEND_DIR / "workbooks"
UPLOADS_DIR = BACKEND_DIR / "uploads"
MAX_PIVOT_CELLS = 200_000

# DuckDB: ayni dosyaya ayni anda iki yazma islemi cakisir. Yazmalari sirayla yap.
_WRITE_LOCK = threading.Lock()

_SAFE_NAME = re.compile(r"^[\w\- .()]{1,100}$", re.UNICODE)


def _hyper_path(name: str) -> Path:
    name = name.strip()
    if name.lower().endswith(".hyper"):
        name = name[:-6]
    if not _SAFE_NAME.match(name) or name.startswith("."):
        raise HTTPException(400, "Dosya adı yalnızca harf, rakam, boşluk ve - _ . ( ) içerebilir")
    return WORKBOOKS_DIR / f"{name}.hyper"


def _upload_path(upload_id: str) -> Path:
    try:
        uuid.UUID(hex=upload_id)
    except ValueError:
        raise HTTPException(400, "Geçersiz yükleme kimliği")
    matches = list(UPLOADS_DIR.glob(f"{upload_id}_*"))
    if not matches:
        raise HTTPException(404, "Yüklenen dosya bulunamadı; Excel'i yeniden seçin")
    return matches[0]


def _market_resolver(f: HyperFile):
    """Formullerde gecen piyasa kodlarinin son degerleri (bir kez, toplu; 30 dk onbellekli)."""
    loaded: dict[str, float | None] | None = None

    def value(code: str) -> float | None:
        nonlocal loaded
        if loaded is None:
            codes = sorted(f.market_codes_used())
            quotes = market_feed.quotes(codes)["quotes"] if codes else {}
            loaded = {c: q.get("last") for c, q in quotes.items()}
        return loaded.get(code)

    return value


def _open(name: str) -> HyperFile:
    path = _hyper_path(name)
    if not path.exists():
        raise HTTPException(404, f"Dosya bulunamadı: {path.stem}")
    try:
        f = HyperFile.open(path)
    except HyperFileError as error:
        raise HTTPException(400, str(error))
    f.market_codes = market_feed.formula_codes()
    f.market_value = _market_resolver(f)
    f.usd_rates = market_feed.usd_rates
    return f


# ----------------------------------------------------------------------
# Excel aktarma
# ----------------------------------------------------------------------

@router.post("/import/preview")
async def import_preview(
    file: UploadFile | None = File(default=None),
    upload_id: str | None = Form(default=None),
    sheet: str | None = Form(default=None),
    header_row: int | None = Form(default=None, ge=1),
):
    """Ilk cagrida dosyayi yukler; sayfa degistirirken upload_id ile tekrar yukleme yapilmaz."""
    if file is not None and file.filename:
        if not file.filename.lower().endswith((".xlsx", ".xlsm", ".xls") + import_service.TABLE_SUFFIXES):
            raise HTTPException(400, "Yalnızca Excel (.xlsx, .xlsm, .xls) ve CSV (.csv, .txt, .tsv) dosyaları destekleniyor")
        UPLOADS_DIR.mkdir(exist_ok=True)
        upload_id = uuid.uuid4().hex
        safe = Path(file.filename).name
        path = UPLOADS_DIR / f"{upload_id}_{safe}"
        path.write_bytes(await file.read())
        original = safe
        if path.suffix.lower() == ".xls":
            # Excel 97–2003: converted once to .xlsx (values, formats); the .xls is not kept
            try:
                converted = xls_convert.convert(path, path.with_suffix(".xlsx"))
            except xls_convert.XlsError as error:
                path.unlink(missing_ok=True)
                raise HTTPException(400, str(error))
            path.unlink(missing_ok=True)
            path = converted
    elif upload_id:
        path = _upload_path(upload_id)
        original = path.name.split("_", 1)[1]
    else:
        raise HTTPException(400, "Dosya seçilmedi")

    try:
        result = import_service.preview(path, sheet, header_row)
    except HyperFileError as error:
        raise HTTPException(400, str(error))

    suggested = Path(original).stem
    out = {"upload_id": upload_id, "original_filename": original, "suggested_name": suggested, **result}
    if original.lower().endswith(".xls"):
        out["note"] = xls_convert.NOTE
    return out


class SqlImportRequest(BaseModel):
    server: str
    port: int = 1433
    database: str
    user: str
    password: str
    query: str


@router.post("/import/sql")
def import_sql(req: SqlImportRequest):
    """SQL Server'da sorgu calistir, sonucu bir yukleme gibi sakla ve rol tahmini dondur.
    Sonra ayni /import/commit ile .hyper olusturulur. Sifre saklanmaz."""
    try:
        headers, rows = sql_source.run_query(req.server, req.port, req.database, req.user, req.password, req.query)
    except HyperFileError as error:
        raise HTTPException(400, str(error))
    if not headers:
        raise HTTPException(400, "Sorgu sütun döndürmedi")
    UPLOADS_DIR.mkdir(exist_ok=True)
    upload_id = uuid.uuid4().hex
    base = re.sub(r"[^\w\- ]", "", req.database, flags=re.UNICODE).strip() or "sorgu"
    path = UPLOADS_DIR / f"{upload_id}_{base}{import_service.SQL_SUFFIX}"
    sql_source.save_rows(path, headers, rows, {"server": req.server, "database": req.database})
    try:
        result = import_service.preview(path)
    except HyperFileError as error:
        raise HTTPException(400, str(error))
    return {"upload_id": upload_id, "original_filename": f"{req.database} (SQL Server)",
            "suggested_name": base, "row_count": len(rows), **result}


class WorkbenchRequest(BaseModel):
    name: str = "Workbench"
    rows: list[list[str | float | int | None]]
    formats: dict[str, str] = {}      # {"row,col" (0-based): number format code}
    styles: dict[str, dict] = {}      # {"row,col": style}  (app/services/cellstyles.py)
    cond: dict[str, list[dict]] = {}  # {"row,col": [rule, ...]}
    decimal: Literal[",", "."] | None = None    # the user's answer to ask_mark


@router.post("/import/workbench")
def import_workbench(req: WorkbenchRequest):
    """Workbench -> the same import / X-ray as an Excel file (the sheet is written as .xlsx)."""
    name = re.sub(r"[^\w\- .()]", "", req.name, flags=re.UNICODE).strip() or "Workbench"
    try:
        rows = workbench.settle_marks(req.rows, req.formats, req.decimal)
    except workbench.UnsureMark as unsure:
        return {"ask_mark": {"text": unsure.text, "mark": unsure.mark, "column": unsure.column}}
    UPLOADS_DIR.mkdir(exist_ok=True)
    upload_id = uuid.uuid4().hex
    path = UPLOADS_DIR / f"{upload_id}_{name}.xlsx"
    try:
        workbench.write_xlsx(rows, path, name, req.formats, req.styles, req.cond)
        result = import_service.preview(path)
    except ValueError as error:
        path.unlink(missing_ok=True)
        raise HTTPException(400, str(error))
    except HyperFileError as error:
        raise HTTPException(400, str(error))
    return {"upload_id": upload_id, "original_filename": "Workbench", "suggested_name": name,
            "from_workbench": True, **result}


class XrayRequest(BaseModel):
    upload_id: str


@router.post("/import/xray")
def import_xray(req: XrayRequest):
    """Excel rontgeni: dosya ne hesapliyor (sayfa yapisi, okunur kurallar, kalibi bozan hucreler)."""
    path = _upload_path(req.upload_id)
    if import_service.source_kind(path) != "excel":
        raise HTTPException(400, "Untangle Data yalnızca Excel dosyalarında çalışır")
    try:
        result = excel_xray.to_dict(excel_xray.analyze(str(path)))
    except Exception as error:   # bozuk / desteklenmeyen dosya: kullaniciya anlasilir mesaj
        raise HTTPException(400, f"Dosya incelenemedi: {error}")
    original = path.name.split("_", 1)[1]
    for m in result.get("models", []):
        if m.get("kind") == "grid":
            m["calendar"] = _calendar_hint(m, original, result.get("sheets"))
    return {"original_filename": original, **result}


def _calendar_hint(model: dict, filename: str, sheets) -> dict:
    """Ocak…Aralık without a year: ask the year once, while importing (suggest one from the file)."""
    needs = any(
        datelevels.is_month_dimension(d.get("members", [])) and not datelevels.has_years(d.get("members", []))
        for d in model.get("dimensions", [])
    )
    if not needs:
        return {"needs_year": False}
    names = [str(model.get("name", ""))] + [str(x) for x in model.get("sheets", []) or []]
    text = " ".join([filename, *names])
    years = [int(y) for y in re.findall(r"(?<!\d)(19\d\d|20[0-4]\d)(?!\d)", text)
             if datelevels.CAL_START.year <= int(y) <= datelevels.CAL_END.year]
    return {"needs_year": True, "year": years[0] if years else None}


class XrayCommitRequest(BaseModel):
    upload_id: str
    name: str
    column_dimension: str
    model: int = 0
    overwrite: bool = False
    year: int | None = None      # Ocak…Aralık bu yılın ayları -> takvime bağlanır


@router.post("/import/xray/commit")
def import_xray_commit(req: XrayCommitRequest):
    """Rontgenin buldugu yapiyla .hyper olustur (Ay x Bolge x Kalem, adli formuller)."""
    source = _upload_path(req.upload_id)
    if import_service.source_kind(source) != "excel":
        raise HTTPException(400, "Untangle Data yalnızca Excel dosyalarında çalışır")
    target = _hyper_path(req.name)
    WORKBOOKS_DIR.mkdir(exist_ok=True)
    with _WRITE_LOCK:
        if target.exists():
            if not req.overwrite:
                raise HTTPException(409, f"'{target.stem}' adında bir dosya zaten var")
            target.unlink()
        try:
            stats = xray_import.import_grid(source, target, req.column_dimension, req.model)
        except HyperFileError as error:
            raise HTTPException(400, str(error))
        source.unlink(missing_ok=True)
        return {"file": target.stem, **stats, "calendar_linked": _auto_link(target, req.year)}


class ColumnRole(BaseModel):
    name: str
    role: str
    type: str | None = None      # text | number | currency | percent | date
    total: str | None = None     # measures: sum | average | none


class CommitRequest(BaseModel):
    upload_id: str
    sheet: str | None = None
    name: str
    columns: list[ColumnRole]
    header_row: int | None = Field(default=None, ge=1)     # the row with the column names
    overwrite: bool = False


@router.post("/import/commit")
def import_commit(req: CommitRequest):
    source = _upload_path(req.upload_id)
    target = _hyper_path(req.name)
    WORKBOOKS_DIR.mkdir(exist_ok=True)
    with _WRITE_LOCK:
        return _commit_locked(req, source, target)


def _commit_locked(req: "CommitRequest", source: Path, target: Path):
    if target.exists():
        if not req.overwrite:
            raise HTTPException(409, f"'{target.stem}' adında bir dosya zaten var")
        target.unlink()
    try:
        stats = import_service.import_to_hyper(
            source, target, {c.name: c.role for c in req.columns}, req.sheet,
            types={c.name: c.type for c in req.columns if c.type and c.role != import_service.ROLE_IGNORE},
            totals={c.name: c.total for c in req.columns if c.total and c.role == import_service.ROLE_MEASURE},
            header_row=req.header_row,
        )
    except HyperFileError as error:
        raise HTTPException(400, str(error))
    source.unlink(missing_ok=True)
    return {"file": target.stem, **stats, "calendar_linked": _auto_link(target)}


class UpdatePlanRequest(BaseModel):
    columns: list[str]


@router.post("/files/{name}/update/plan")
def update_plan(name: str, req: UpdatePlanRequest):
    """How the columns of a new file fit this workbook; nothing is changed."""
    with _WRITE_LOCK:
        f = _open(name)
        try:
            return import_service.update_plan(f, req.columns)
        except HyperFileError as error:
            raise HTTPException(400, str(error))
        finally:
            f.close()


class UpdateRequest(BaseModel):
    upload_id: str
    sheet: str | None = None
    header_row: int | None = Field(default=None, ge=1)
    types: dict[str, str] = {}       # for columns whose type the workbook does not know
    mode: Literal["add", "replace"] = "add"
    place: dict[str, str] = {}       # {dimension that is not in the file: member}


@router.post("/files/{name}/update")
def update_file(name: str, req: UpdateRequest):
    """New data into this workbook; its formulas, formats and layout stay. All or nothing."""
    source, target = _upload_path(req.upload_id), _hyper_path(name)
    if not target.exists():
        raise HTTPException(404, f"Dosya bulunamadı: {target.stem}")
    work = target.with_suffix(".updating")
    with _WRITE_LOCK:
        try:
            shutil.copyfile(target, work)
            stats = import_service.update_hyper(source, work, req.sheet, req.types, req.header_row, req.mode, req.place)
            work.replace(target)
        except HyperFileError as error:
            raise HTTPException(400, str(error))
        finally:
            work.unlink(missing_ok=True)
    source.unlink(missing_ok=True)
    return {"file": target.stem, **stats}


def _auto_link(target: Path, year: int | None = None) -> list[str]:
    """Periods with their year ('Ocak 2026', '2026 Q1') go on the calendar by themselves;
    month names without a year too when the user gave the year while importing."""
    try:
        with HyperFile.open(target) as f:
            linked = f.auto_link_calendar()
            if year:
                for dim in f.calendar_candidates():
                    try:
                        f.link_to_calendar(dim, year)
                        linked.append(dim)
                    except HyperFileError:
                        pass
            return linked
    except HyperFileError:
        return []


# ----------------------------------------------------------------------
# Untangle Data (app/services/untangle.py): CSV -> questions -> clean Workbench sheet
# ----------------------------------------------------------------------

def _untangle_step(upload_id: str, **options) -> dict:
    path = _upload_path(upload_id)
    if import_service.source_kind(path) != "csv":
        raise HTTPException(400, "Untangle şimdilik yalnızca CSV dosyalarını temizler (.csv, .txt, .tsv)")
    try:
        return {"upload_id": upload_id, **untangle_view.step(path, path.name.split("_", 1)[1], **options)}
    except HyperFileError as error:
        raise HTTPException(400, str(error))


@router.post("/untangle")
async def untangle_start(file: UploadFile = File(...)):
    name = Path(file.filename or "").name
    if not name.lower().endswith(import_service.TABLE_SUFFIXES):
        raise HTTPException(400, "Untangle şimdilik yalnızca CSV dosyalarını temizler (.csv, .txt, .tsv)")
    UPLOADS_DIR.mkdir(exist_ok=True)
    upload_id = uuid.uuid4().hex
    path = UPLOADS_DIR / f"{upload_id}_{name}"
    path.write_bytes(await file.read())
    try:
        return _untangle_step(upload_id)
    except HTTPException:
        path.unlink(missing_ok=True)
        raise


class UntangleRequest(BaseModel):
    answers: dict[str, str | dict] = {}
    sha256: str | None = None
    sheet: bool = False


@router.post("/untangle/{upload_id}")
def untangle_step(upload_id: str, req: UntangleRequest):
    return _untangle_step(upload_id, answers=req.answers, sha256=req.sha256, sheet=req.sheet)


@router.delete("/untangle/{upload_id}")
def untangle_close(upload_id: str):
    _upload_path(upload_id).unlink(missing_ok=True)
    return {"closed": True}


# ----------------------------------------------------------------------
# Dosyalar
# ----------------------------------------------------------------------

@router.get("/files")
def list_files():
    if not WORKBOOKS_DIR.exists():
        return []
    files = sorted(WORKBOOKS_DIR.glob("*.hyper"), key=lambda p: p.stat().st_mtime, reverse=True)
    return [{"name": p.stem, "size": p.stat().st_size, "modified": p.stat().st_mtime} for p in files]


@router.get("/files/{name}/model")
def file_model(name: str):
    with _WRITE_LOCK:
        return _model(name)


def _model(name: str) -> dict:
    f = _open(name)
    try:
        f.rename_old_measure_dimension()
        return {
            "name": _hyper_path(name).stem,
            "dimensions": f.dimensions(),
            "date_dimensions": [{"name": d, "grain": f.date_grain(d), "levels": f.date_levels(d)}
                                for d in f.date_dimensions()],
            "calendar_candidates": f.calendar_candidates(),
            "measure_dimension": f.get_meta("measure_dimension"),
            "formulas": f.formulas(),
            "totals": f.totals(),
            "comparison": f.time_dimensions(),
            "usd": {"measures": f.usd_measures(), "through": "".join(market_feed.usd_through)},
            "formats": json.loads(f.get_meta("formats") or "{}"),
            "layout": json.loads(f.get_meta("layout") or "null"),
            "source_file": f.get_meta("source_file"),
            "source_sheet": f.get_meta("source_sheet"),
        }
    finally:
        f.close()


class DimensionRequest(BaseModel):
    name: str
    members: list[str]
    existing: str = "first"      # mevcut rakamlar: "first" (ilk elemana) | "copy" (her elemana)


@router.post("/files/{name}/dimensions")
def add_dimension(name: str, req: DimensionRequest):
    """Kitaba yeni boyut (ör. Bölge: Marmara, Ege, Akdeniz). Formüller her elemanda çalışır."""
    members = [m.strip() for m in req.members if m and m.strip()]
    if not members:
        raise HTTPException(400, "En az bir eleman yazın")
    if len({m.lower() for m in members}) != len(members):
        raise HTTPException(400, "Aynı eleman iki kez yazılmış")
    if req.existing not in ("first", "copy"):
        raise HTTPException(400, "existing: first ya da copy")
    with _WRITE_LOCK:
        f = _open(name)
        try:
            f.add_dimension(req.name, members, copy_to_all=req.existing == "copy")
            return {"dimension": req.name.strip(), "members": members, "existing": req.existing}
        except HyperFileError as error:
            raise HTTPException(400, str(error))
        finally:
            f.close()


@router.get("/calendar")
def calendar():
    """The built-in calendar (DimDate): every day 1990-01-01 … 2040-12-31; never stored in a file."""
    return {"start": datelevels.CAL_START.isoformat(), "end": datelevels.CAL_END.isoformat(),
            "levels": datelevels.calendar_counts()}


class CalendarLinkRequest(BaseModel):
    year: int | None = None


@router.post("/files/{name}/dimensions/{dimension}/link-calendar")
def link_calendar(name: str, dimension: str, req: CalendarLinkRequest):
    """'Ay' (Ocak … Aralık) + year -> dates on the calendar (day 1 of the month)."""
    with _WRITE_LOCK:
        f = _open(name)
        try:
            links = f.link_to_calendar(dimension, req.year)
        except HyperFileError as error:
            raise HTTPException(400, str(error))
        finally:
            f.close()
    return {"dimension": dimension, "linked": len(links), "links": links}


def _cartesian(f: HyperFile, req: "PivotRequest", dims: list[str]) -> int:
    n = 1
    for dim in dims:
        wanted = req.filters.get(dim)
        n *= len(wanted) if wanted else len(f.axis_members(dim))
    return n


class PivotRequest(BaseModel):
    rows: list[str] = []
    columns: list[str] = []
    filters: dict[str, list[str]] = {}


def _check_pivot_size(f: HyperFile, req: "PivotRequest") -> None:
    """Tablo cok buyukse hesaplamadan once uyar.

    Bir eksende birden cok boyut varsa yalniz verisi olan kombinasyonlar gosterilir
    (pivot icinde, max_cells ile kontrol edilir); burada tek boyutlu eksenler sayilir,
    cok boyutlu eksen icin kaba ust sinir: hucre sayisi."""
    size = 1
    for axis_dims in (req.rows, req.columns):
        if len(axis_dims) == 1:
            wanted = req.filters.get(axis_dims[0])
            size *= len(wanted) if wanted else len(f.axis_members(axis_dims[0]))
        elif len(axis_dims) > 1:
            size *= max(1, min(f.cell_count(), _cartesian(f, req, axis_dims)))
    if size > MAX_PIVOT_CELLS * 50:
        raise HTTPException(
            400,
            f"Tablo çok büyük ({size:,} hücre). Bir boyutu filtreye taşıyın ya da eleman seçin.".replace(",", "."),
        )


@router.post("/files/{name}/pivot")
def file_pivot(name: str, req: PivotRequest):
    f = _open(name)
    try:
        _check_pivot_size(f, req)
        return f.pivot(rows=req.rows, columns=req.columns, filters={k: v for k, v in req.filters.items() if v},
                       max_cells=MAX_PIVOT_CELLS)
    except HyperFileError as error:
        raise HTTPException(400, str(error))
    finally:
        f.close()


class RowsRequest(BaseModel):
    filters: dict[str, list[str]] = {}


@router.post("/files/{name}/rows")
def file_cell_rows(name: str, req: RowsRequest):
    """Tablodaki bir sayinin satirlari; filters: tablonun filtreleri + hucrenin satiri ve sutunu."""
    f = _open(name)
    try:
        return f.cell_rows({k: v for k, v in req.filters.items() if v})
    except HyperFileError as error:
        raise HTTPException(400, str(error))
    finally:
        f.close()


class StoryRequest(BaseModel):
    filters: dict[str, list[str]] = {}
    year: int | None = None


@router.post("/files/{name}/story")
def file_cell_story(name: str, req: StoryRequest):
    """Sag panel: tablodaki bir sayinin hikayesi (gecen yil, yillar, neyden olustugu). Yalniz okur."""
    f = _open(name)
    try:
        return f.cell_story(req.filters, req.year)
    except HyperFileError as error:
        raise HTTPException(400, str(error))
    finally:
        f.close()


class CellWrite(BaseModel):
    coords: dict[str, str]
    value: float | str | None = None


class CellsRequest(BaseModel):
    cells: list[CellWrite]


def _parse_cell_value(value) -> float | None:
    """Bos -> None (veri yok). Metin ise Turkce bicim dahil sayiya cevrilir."""
    if value is None:
        return None
    if isinstance(value, str):
        if value.strip() == "":
            return None
        if value.strip().startswith("="):
            raise HTTPException(
                400,
                "Hücreye formül yazılmaz. Formülü bir kez ad vererek tanımlayın: "
                "Measures panelinde \"+ Formula\" (örnek: Kâr = Gelir - Gider).",
            )
        number = import_service.to_number(value)
        if number is None:
            raise HTTPException(400, f"Sayı değil: {value}")
        return number
    return float(value)


@router.post("/files/{name}/cells")
def write_cells(name: str, req: CellsRequest):
    if not req.cells:
        return {"written": 0, "values": []}
    if len(req.cells) > 100_000:
        raise HTTPException(400, "Tek seferde en fazla 100.000 hücre yazılabilir")
    parsed = [(c.coords, _parse_cell_value(c.value)) for c in req.cells]
    with _WRITE_LOCK:
        f = _open(name)
        try:
            f.set_cells(parsed)
            return {"written": len(parsed), "values": [f.get_cell(coords) for coords, _ in parsed[:1000]]}
        except HyperFileError as error:
            raise HTTPException(400, str(error))
        finally:
            f.close()


class FormulaRequest(BaseModel):
    dimension: str
    name: str
    expression: str
    number_format: str | None = None    # app/services/numformats.py, for a new formula (YoY % ...)


@router.post("/files/{name}/formulas")
def save_formula(name: str, req: FormulaRequest):
    if req.number_format is not None and not numformats.is_code(req.number_format):
        raise HTTPException(400, "Bilinmeyen sayı biçimi")
    with _WRITE_LOCK:
        f = _open(name)
        try:
            f.set_formula(req.dimension, req.name, req.expression)
            if req.number_format:
                formats = json.loads(f.get_meta("formats") or "{}")
                formats.setdefault("numbers", {}).setdefault(req.dimension, {})[req.name.strip()] = req.number_format
                f.set_meta("formats", json.dumps(formats, ensure_ascii=False))
            return {"formulas": f.formulas()}
        except HyperFileError as error:
            raise HTTPException(400, str(error))
        finally:
            f.close()


@router.delete("/files/{name}/formulas")
def remove_formula(name: str, dimension: str, member: str):
    with _WRITE_LOCK:
        f = _open(name)
        try:
            f.delete_formula(dimension, member)
            return {"formulas": f.formulas()}
        except HyperFileError as error:
            raise HTTPException(400, str(error))
        finally:
            f.close()


_ALIGNMENTS = {"left", "center", "right"}


class FormatsRequest(BaseModel):
    # {"members": {boyut: {eleman: "left|center|right"}}, "dims": {boyut: "left|center|right"},
    #  "numbers": {boyut: {eleman: "pct1" | "int" | ...}}}  (app/services/numformats.py)
    members: dict[str, dict[str, str]] = {}
    dims: dict[str, str] = {}
    numbers: dict[str, dict[str, str]] = {}
    # {"styles": {boyut: {eleman: {"b", "i", "c", "f", "bd"}}}, "cond": {boyut: {eleman: [kural]}}}
    # (app/services/cellstyles.py)
    styles: dict[str, dict[str, dict]] = {}
    cond: dict[str, dict[str, list[dict]]] = {}


@router.put("/files/{name}/formats")
def save_formats(name: str, req: FormatsRequest):
    values = list(req.dims.values()) + [v for m in req.members.values() for v in m.values()]
    if any(v not in _ALIGNMENTS for v in values):
        raise HTTPException(400, "Hizalama yalnızca left, center ya da right olabilir")
    codes = [v for m in req.numbers.values() for v in m.values()]
    if any(not numformats.is_code(c) for c in codes):
        raise HTTPException(400, "Bilinmeyen sayı biçimi")
    if len(values) + len(codes) > 10_000:
        raise HTTPException(400, "Çok fazla biçim")
    numbers = {d: {m: c for m, c in ms.items() if c != "general"} for d, ms in req.numbers.items()}
    numbers = {d: ms for d, ms in numbers.items() if ms}
    try:
        styles = {d: {m: cellstyles.clean_style(s) for m, s in ms.items()} for d, ms in req.styles.items()}
        cond = {d: {m: [cellstyles.clean_rule(r) for r in rs] for m, rs in ms.items()} for d, ms in req.cond.items()}
    except cellstyles.StyleError as error:
        raise HTTPException(400, str(error))
    styles = {d: {m: s for m, s in ms.items() if s} for d, ms in styles.items()}
    styles = {d: ms for d, ms in styles.items() if ms}
    cond = {d: {m: rs for m, rs in ms.items() if rs} for d, ms in cond.items()}
    cond = {d: ms for d, ms in cond.items() if ms}
    if sum(len(ms) for ms in styles.values()) + sum(len(ms) for ms in cond.values()) > 10_000:
        raise HTTPException(400, "Çok fazla biçim")
    out = {"members": req.members, "dims": req.dims, "numbers": numbers}
    if styles:
        out["styles"] = styles
    if cond:
        out["cond"] = cond
    data = json.dumps(out, ensure_ascii=False)
    with _WRITE_LOCK:
        f = _open(name)
        try:
            f.set_meta("formats", data)
            return json.loads(data)
        finally:
            f.close()


class LayoutRequest(BaseModel):
    rows: list[str] = []
    columns: list[str] = []
    filterDims: list[str] = []
    filters: dict[str, list[str]] = {}


@router.put("/files/{name}/layout")
def save_layout(name: str, req: LayoutRequest):
    data = json.dumps(req.model_dump(), ensure_ascii=False)
    if len(data) > 200_000:
        raise HTTPException(400, "Düzen çok büyük")
    with _WRITE_LOCK:
        f = _open(name)
        try:
            known = {d["name"] for d in f.dimensions()}
            known |= {lv["name"] for d in f.date_dimensions() for lv in f.date_levels(d)}
            used = set(req.rows) | set(req.columns) | set(req.filterDims) | set(req.filters)
            unknown = used - known
            if unknown:
                raise HTTPException(400, f"Bilinmeyen boyut: {', '.join(sorted(unknown))}")
            f.set_meta("layout", data)
            return {"saved": True}
        finally:
            f.close()


EXPORT_FORMATS = {
    "xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx"),
    "csv": ("text/csv; charset=utf-8", "csv"),
    "txt": ("text/plain; charset=utf-8", "txt"),
}


@router.post("/files/{name}/export")
def export_pivot(name: str, req: PivotRequest, format: str = "xlsx"):
    if format not in EXPORT_FORMATS:
        raise HTTPException(400, f"Desteklenmeyen biçim: {format}")
    f = _open(name)
    try:
        _check_pivot_size(f, req)
        filters = {k: v for k, v in req.filters.items() if v}
        pivot = f.pivot(rows=req.rows, columns=req.columns, filters=filters, max_cells=MAX_PIVOT_CELLS, totals=False)
        if format != "xlsx":
            stem = _hyper_path(name).stem
            data = export_service.build_delimited(
                req.rows, req.columns, pivot,
                delimiter=";" if format == "csv" else "\t",
                decimal_comma=format == "csv",
            )
            media, ext = EXPORT_FORMATS[format]
            filename = f"{stem}.{ext}"
            return Response(
                content=data, media_type=media,
                headers={"Content-Disposition": f"attachment; filename=\"export.{ext}\"; filename*=UTF-8''{quote(filename)}"},
            )
        placed = set(req.rows) | set(req.columns)
        summed = [
            d["name"] for d in f.dimensions()
            if d["name"] not in placed and not (d["name"] in filters and len(filters[d["name"]]) == 1)
        ]
        shown_filters = {k: v for k, v in filters.items() if k not in placed}
        stem = _hyper_path(name).stem
        data = export_service.build_xlsx(
            file_name=stem,
            rows=req.rows,
            columns=req.columns,
            filters=shown_filters,
            summed=summed,
            pivot=pivot,
            formulas=f.formulas(),
            formats=json.loads(f.get_meta("formats") or "{}"),
            measure_dimension=f.get_meta("measure_dimension"),
        )
    except HyperFileError as error:
        raise HTTPException(400, str(error))
    finally:
        f.close()
    filename = f"{stem}.xlsx"
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename=\"export.xlsx\"; filename*=UTF-8''{quote(filename)}"},
    )


class MemberRequest(BaseModel):
    dimension: str
    name: str
    before: str | None = None


@router.post("/files/{name}/members")
def add_member(name: str, req: MemberRequest):
    with _WRITE_LOCK:
        f = _open(name)
        try:
            f.add_member(req.dimension, req.name, req.before)
            return {"members": f.members(req.dimension)}
        except HyperFileError as error:
            raise HTTPException(400, str(error))
        finally:
            f.close()


@router.get("/files/{name}/members/usage")
def member_usage(name: str, dimension: str, member: str):
    f = _open(name)
    try:
        return f.member_usage(dimension, member)
    except HyperFileError as error:
        raise HTTPException(400, str(error))
    finally:
        f.close()


@router.delete("/files/{name}/members")
def delete_member(name: str, dimension: str, member: str):
    with _WRITE_LOCK:
        f = _open(name)
        try:
            usage = f.member_usage(dimension, member)
            if usage["is_formula"]:
                f.delete_formula(dimension, member)
            else:
                f.delete_member(dimension, member)
            return {"deleted_cells": usage["cells"], "members": f.members(dimension)}
        except HyperFileError as error:
            raise HTTPException(400, str(error))
        finally:
            f.close()
