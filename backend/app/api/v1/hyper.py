"""HyperSheet dosya API'si (DuckDB .hyper dosyalari).

Uc noktalar (/api/v1/hyper):
  POST /import/preview          Excel yukle (ya da onceki yuklemeyi kullan), rol tahmini al
  POST /import/commit           Onaylanan rollerle .hyper dosyasi olustur
  POST /import/sql              SQL Server'dan sorgu sonucu (sonra /import/commit)
  POST /import/xray             Excel rontgeni: dosya ne hesapliyor, kalibi bozan hucreler
  POST /import/xray/commit      Rontgenin buldugu yapiyla .hyper olustur
  GET  /files                   Son acilan kitaplar + varsayilan klasor
  GET  /browse?path=            Klasor gezgini (Open / Save as), yalniz .hyper ve izinli klasorler
  POST /files/open              Diskteki .hyper dosyasini ac
  POST /files/{id}/save-as      Baska klasore / adla kaydet
  GET  /files/{name}/model      Boyutlar ve elemanlar
  POST /files/{name}/pivot      Pivot sorgusu
  POST /files/{name}/cells      Hucrelere deger yaz (veri girisi)
  POST /files/{name}/formulas   Formul ekle / guncelle (Kâr = Gelir - Gider)
  DELETE /files/{name}/formulas Formulu sil
  PUT  /files/{name}/formats    Bicimler (hizalama): olcuye / boyuta bagli
  PUT  /files/{name}/layout     Pivot duzeni (satir / sutun / filtre), dosyayla birlikte saklanir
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

from urllib.parse import quote

from fastapi import APIRouter, File, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel

from app.services import excel_xray, export_service, import_service, market_feed, sql_source, workbook_registry, xray_import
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


def _roots() -> list[Path]:
    return workbook_registry.allowed_roots(WORKBOOKS_DIR)


def _resolve(key: str) -> Path:
    """Kitap kimligi (id) ya da eski usul ad -> dosya yolu."""
    found = workbook_registry.find(key, WORKBOOKS_DIR, _roots())
    return found if found is not None else _hyper_path(key)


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
    path = _resolve(name)
    if not path.exists():
        raise HTTPException(404, f"Dosya bulunamadı: {path.stem}")
    try:
        f = HyperFile.open(path)
    except HyperFileError as error:
        raise HTTPException(400, str(error))
    f.market_codes = market_feed.formula_codes()
    f.market_value = _market_resolver(f)
    return f


# ----------------------------------------------------------------------
# Excel aktarma
# ----------------------------------------------------------------------

@router.post("/import/preview")
async def import_preview(
    file: UploadFile | None = File(default=None),
    upload_id: str | None = Form(default=None),
    sheet: str | None = Form(default=None),
):
    """Ilk cagrida dosyayi yukler; sayfa degistirirken upload_id ile tekrar yukleme yapilmaz."""
    if file is not None and file.filename:
        if not file.filename.lower().endswith((".xlsx", ".xlsm") + import_service.TABLE_SUFFIXES):
            raise HTTPException(400, "Yalnızca Excel (.xlsx, .xlsm) ve CSV (.csv, .txt, .tsv) dosyaları destekleniyor")
        UPLOADS_DIR.mkdir(exist_ok=True)
        upload_id = uuid.uuid4().hex
        safe = Path(file.filename).name
        path = UPLOADS_DIR / f"{upload_id}_{safe}"
        path.write_bytes(await file.read())
        original = safe
    elif upload_id:
        path = _upload_path(upload_id)
        original = path.name.split("_", 1)[1]
    else:
        raise HTTPException(400, "Dosya seçilmedi")

    try:
        result = import_service.preview(path, sheet)
    except HyperFileError as error:
        raise HTTPException(400, str(error))

    suggested = Path(original).stem
    return {"upload_id": upload_id, "original_filename": original, "suggested_name": suggested, **result}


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


class XrayRequest(BaseModel):
    upload_id: str


@router.post("/import/xray")
def import_xray(req: XrayRequest):
    """Excel rontgeni: dosya ne hesapliyor (sayfa yapisi, okunur kurallar, kalibi bozan hucreler)."""
    path = _upload_path(req.upload_id)
    if import_service.source_kind(path) != "excel":
        raise HTTPException(400, "Röntgen yalnızca Excel dosyalarında çalışır")
    try:
        result = excel_xray.to_dict(excel_xray.analyze(str(path)))
    except Exception as error:   # bozuk / desteklenmeyen dosya: kullaniciya anlasilir mesaj
        raise HTTPException(400, f"Dosya incelenemedi: {error}")
    return {"original_filename": path.name.split("_", 1)[1], **result}


class XrayCommitRequest(BaseModel):
    upload_id: str
    name: str
    column_dimension: str
    model: int = 0
    overwrite: bool = False


@router.post("/import/xray/commit")
def import_xray_commit(req: XrayCommitRequest):
    """Rontgenin buldugu yapiyla .hyper olustur (Ay x Bolge x Kalem, adli formuller)."""
    source = _upload_path(req.upload_id)
    if import_service.source_kind(source) != "excel":
        raise HTTPException(400, "Röntgen yalnızca Excel dosyalarında çalışır")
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
        workbook_registry.touch(target)
        return {"file": target.stem, "id": workbook_registry.workbook_id(target), **stats}


class ColumnRole(BaseModel):
    name: str
    role: str


class CommitRequest(BaseModel):
    upload_id: str
    sheet: str | None = None
    name: str
    columns: list[ColumnRole]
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
            source, target, {c.name: c.role for c in req.columns}, req.sheet
        )
    except HyperFileError as error:
        raise HTTPException(400, str(error))
    source.unlink(missing_ok=True)
    workbook_registry.touch(target)
    return {"file": target.stem, "id": workbook_registry.workbook_id(target), **stats}


# ----------------------------------------------------------------------
# Dosyalar
# ----------------------------------------------------------------------

@router.get("/files")
def list_files():
    """Son acilan kitaplar + varsayilan klasordekiler (en yenisi once)."""
    return workbook_registry.list_workbooks(WORKBOOKS_DIR, _roots())


@router.get("/browse")
def browse(path: str | None = None):
    """Klasor gezgini (Open / Save as): yalniz klasorler ve .hyper dosyalari, izinli kokler icinde."""
    roots = _roots()
    target = Path(path).expanduser() if path else workbook_registry.last_folder(WORKBOOKS_DIR)
    if not target.is_dir():
        target = WORKBOOKS_DIR if WORKBOOKS_DIR.is_dir() else roots[0]
    if not workbook_registry.within_roots(target, roots):
        if path:
            raise HTTPException(403, "Bu klasöre erişim yok")
        target = roots[0]          # kendiliginden secilen klasor izinli degilse: ilk izinli klasor
    result = workbook_registry.browse(target, roots)
    result["default"] = str(WORKBOOKS_DIR.resolve())
    return result


class OpenRequest(BaseModel):
    path: str


@router.post("/files/open")
def open_workbook(req: OpenRequest):
    """Diskteki bir .hyper dosyasini ac (son acilanlara ekler)."""
    path = Path(req.path).expanduser()
    if path.suffix.lower() != workbook_registry.SUFFIX:
        raise HTTPException(400, "Yalnızca .hyper dosyaları açılabilir")
    if not workbook_registry.within_roots(path, _roots()):
        raise HTTPException(403, "Bu klasöre erişim yok")
    if not path.is_file():
        raise HTTPException(404, f"Dosya bulunamadı: {path}")
    try:
        HyperFile.open(path).close()           # gercekten bir HyperSheet dosyasi mi
    except HyperFileError as error:
        raise HTTPException(400, str(error))
    except Exception as error:
        raise HTTPException(400, f"Dosya açılamadı: {error}")
    path = path.resolve()
    workbook_registry.touch(path)
    return {"id": workbook_registry.workbook_id(path), "name": path.stem, "path": str(path)}


class SaveAsRequest(BaseModel):
    folder: str
    name: str
    overwrite: bool = False


@router.post("/files/{name}/save-as")
def save_as(name: str, req: SaveAsRequest):
    """Kitabin bir kopyasini baska klasore / baska adla kaydet; bundan sonra o kopya acik olur."""
    source = _resolve(name)
    if not source.is_file():
        raise HTTPException(404, "Dosya bulunamadı")
    folder = Path(req.folder).expanduser()
    if not folder.is_dir():
        raise HTTPException(400, f"Klasör bulunamadı: {folder}")
    if not workbook_registry.within_roots(folder, _roots()):
        raise HTTPException(403, "Bu klasöre erişim yok")
    new_name = req.name.strip()
    if new_name.lower().endswith(workbook_registry.SUFFIX):
        new_name = new_name[: -len(workbook_registry.SUFFIX)]
    if not _SAFE_NAME.match(new_name) or new_name.startswith("."):
        raise HTTPException(400, "Dosya adı yalnızca harf, rakam, boşluk ve - _ . ( ) içerebilir")
    target = (folder / f"{new_name}{workbook_registry.SUFFIX}").resolve()
    if target == source.resolve():
        raise HTTPException(400, "Aynı dosya: kaydetmek için Save yeterli")
    with _WRITE_LOCK:
        if target.exists() and not req.overwrite:
            raise HTTPException(409, f"'{target.name}' bu klasörde zaten var")
        try:
            shutil.copy2(source, target)
        except OSError as error:
            raise HTTPException(400, f"Kaydedilemedi: {error}")
    workbook_registry.touch(target)
    return {"id": workbook_registry.workbook_id(target), "name": target.stem, "path": str(target)}


@router.get("/files/{name}/model")
def file_model(name: str):
    path = _resolve(name)
    f = _open(name)
    try:
        return {
            "id": workbook_registry.workbook_id(path),
            "name": path.stem,
            "path": str(path.resolve()),
            "folder": str(path.resolve().parent),
            "dimensions": f.dimensions(),
            "measure_dimension": f.get_meta("measure_dimension"),
            "formulas": f.formulas(),
            "formats": json.loads(f.get_meta("formats") or "{}"),
            "layout": json.loads(f.get_meta("layout") or "null"),
            "source_file": f.get_meta("source_file"),
            "source_sheet": f.get_meta("source_sheet"),
        }
    finally:
        f.close()


class PivotRequest(BaseModel):
    rows: list[str] = []
    columns: list[str] = []
    filters: dict[str, list[str]] = {}


def _check_pivot_size(f: HyperFile, req: "PivotRequest") -> None:
    """Tablo cok buyukse hesaplamadan once uyar."""
    size = 1
    for dim in req.rows + req.columns:
        wanted = req.filters.get(dim)
        size *= len(wanted) if wanted else len(f.members(dim))
    if size > MAX_PIVOT_CELLS:
        raise HTTPException(
            400,
            f"Tablo çok büyük ({size:,} hücre). Bir boyutu filtreye taşıyın ya da eleman seçin.".replace(",", "."),
        )


@router.post("/files/{name}/pivot")
def file_pivot(name: str, req: PivotRequest):
    f = _open(name)
    try:
        _check_pivot_size(f, req)
        return f.pivot(rows=req.rows, columns=req.columns, filters={k: v for k, v in req.filters.items() if v})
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


@router.post("/files/{name}/formulas")
def save_formula(name: str, req: FormulaRequest):
    with _WRITE_LOCK:
        f = _open(name)
        try:
            f.set_formula(req.dimension, req.name, req.expression)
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
    # {"members": {boyut: {eleman: "left|center|right"}}, "dims": {boyut: "left|center|right"}}
    members: dict[str, dict[str, str]] = {}
    dims: dict[str, str] = {}


@router.put("/files/{name}/formats")
def save_formats(name: str, req: FormatsRequest):
    values = list(req.dims.values()) + [v for m in req.members.values() for v in m.values()]
    if any(v not in _ALIGNMENTS for v in values):
        raise HTTPException(400, "Hizalama yalnızca left, center ya da right olabilir")
    if len(values) > 10_000:
        raise HTTPException(400, "Çok fazla biçim")
    data = json.dumps({"members": req.members, "dims": req.dims}, ensure_ascii=False)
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
        pivot = f.pivot(rows=req.rows, columns=req.columns, filters=filters)
        if format != "xlsx":
            stem = _resolve(name).stem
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
        stem = _resolve(name).stem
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
