from fastapi import APIRouter

from app.services import market_feed

router = APIRouter(prefix="/market", tags=["market"])


@router.get("/catalog")
def market_catalog():
    """All instruments by menu (names in en/de/es/tr), with default selections."""
    return market_feed.catalog()


@router.get("/quotes")
def market_quotes(codes: str = "", refresh: bool = False):
    """End-of-day values for the given comma-separated codes (TCMB + FRED, cached 30 min)."""
    wanted = [c.strip() for c in codes.split(",") if c.strip()]
    return market_feed.quotes(wanted, refresh=refresh)
