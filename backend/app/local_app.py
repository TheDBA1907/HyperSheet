"""The part of HyperSheet that works on the user's data.

It runs only in the user's browser (app/browser/runtime.py, Pyodide) and in the tests.
The server (app/main.py) never includes it: user data never comes to the server
(kararlar/veri-kullanicida-kalir.md).
"""

from fastapi import FastAPI


def create_local_app() -> FastAPI:
    from app.api.v1.hyper import router as hyper_router
    from app.api.v1.market import local_router as market_local_router

    app = FastAPI(title="HyperSheet (local)")
    app.include_router(hyper_router, prefix="/api/v1")
    app.include_router(market_local_router, prefix="/api/v1")
    return app
