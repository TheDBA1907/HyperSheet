import io
import mimetypes
import zipfile
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.encoders import jsonable_encoder

from app.api.v1.system import router as system_router
from app.api.v1.market import router as market_router
from app import access
from app.version import LABEL


app = FastAPI(title="HyperSheet")

# Visitors from outside the home network (Cloudflare tunnel) must log in first.
app.middleware("http")(access.gate)
app.add_api_route("/login", access.login_get, methods=["GET"], include_in_schema=False)
app.add_api_route("/login", access.login_post, methods=["POST"], include_in_schema=False)

# Pyodide dosyalari dogru turle sunulsun (tarayici .mjs / .wasm icin bunu ister)
mimetypes.add_type("text/javascript", ".mjs")
mimetypes.add_type("application/wasm", ".wasm")

# Static files
app.mount("/static", StaticFiles(directory="app/static"), name="static")

# HTML templates
templates = Jinja2Templates(directory="app/templates")

STATIC_DIR = Path("app/static")


def asset(path: str) -> str:
    """Static file URL with its modification time, so browsers never use an old copy."""
    try:
        version = int((STATIC_DIR / path).stat().st_mtime)
    except OSError:
        version = 0
    return f"/static/{path}?v={version}"


templates.env.globals["asset"] = asset
templates.env.globals["app_version"] = LABEL

# API routers. User data never comes to the server (kararlar/veri-kullanicida-kalir.md):
# the workbook / import / export endpoints (app/local_app.py) run only in the user's browser.
# Here: system info and market data (not user data).
app.include_router(system_router, prefix="/api/v1")
app.include_router(market_router, prefix="/api/v1")


@app.get("/")
async def home(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={}
    )


# ---------------------------------------------------------
# Market Data (route kept as /market-network for old links)
# ---------------------------------------------------------

@app.get("/market-network")
async def market_network(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="market_network.html",
        context={}
    )


# Tarayicida calisan arka ucun Python kodu (kullanici verisi degil, uygulamanin kendisi)
BROWSER_CODE = [
    "app/local_app.py", "app/api/v1/hyper.py", "app/api/v1/market.py",
    "app/services/excel_xray.py", "app/services/formula_scan.py", "app/services/similar_sheets.py", "app/services/export_service.py", "app/services/import_service.py",
    "app/services/xray_import.py", "app/services/workbench.py", "app/services/untangle.py", "app/services/untangle_view.py", "app/services/numformats.py", "app/services/cellstyles.py", "app/services/xls_convert.py", "app/services/sql_source.py", "app/services/market_feed.py",
    "app/storage/hyperfile.py", "app/storage/formula.py", "app/storage/datelevels.py",
    "app/browser/runtime.py",
]
BROWSER_PACKAGES = ["app", "app/api", "app/api/v1", "app/services", "app/storage", "app/browser"]


@app.get("/browser/app.zip")
def browser_code():
    """HyperSheet'in tarayicida calisan Python kodu, tek zip."""
    root = Path(__file__).resolve().parents[1]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for pkg in BROWSER_PACKAGES:
            z.writestr(f"{pkg}/__init__.py", "")
        for rel in BROWSER_CODE:
            z.write(root / rel, rel)
    return Response(content=buf.getvalue(), media_type="application/zip", headers={"Cache-Control": "no-cache"})


@app.get("/health")
def health():
    return JSONResponse(
        {
            "status": "ok",
            "service": "HyperSheet API"
        }
    )
