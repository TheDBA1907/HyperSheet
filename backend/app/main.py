from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.encoders import jsonable_encoder

from app.api.v1.system import router as system_router
from app.api.v1.excel import router as excel_router
from app.api.v1.hyper import router as hyper_router
from app.api.v1.market import router as market_router


app = FastAPI(title="HyperSheet")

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

# API routers
app.include_router(system_router, prefix="/api/v1")
app.include_router(excel_router, prefix="/api/v1")
app.include_router(hyper_router, prefix="/api/v1")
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


@app.get("/local")
async def local_workbook(request: Request):
    """Local (preview): the workbook is opened and calculated in the browser, never sent here."""
    return templates.TemplateResponse(request=request, name="local.html", context={})


@app.get("/health")
def health():
    return JSONResponse(
        {
            "status": "ok",
            "service": "HyperSheet API"
        }
    )
