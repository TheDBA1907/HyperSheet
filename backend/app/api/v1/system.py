from fastapi import APIRouter

from app.version import VERSION

router = APIRouter()


@router.get("/system/info")
def get_system_info():
    return {
        "application": "HyperSheet",
        "version": VERSION,
        "environment": "development",
        "database": "disconnected",
        "ai": "disabled"
    }
