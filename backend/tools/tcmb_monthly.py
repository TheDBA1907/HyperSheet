"""Monthly average of the TCMB dollar rate (buying) -> app/static/data/tcmb_usd_monthly.json

Finished months never change, so they come with the app and need no internet. The server adds the
months after them (app/services/market_feed.py, monthly_usd). Run it now and then to extend the file:

    python tools/tcmb_monthly.py            # from the last month in the file
    python tools/tcmb_monthly.py 2015       # everything from 2015 on
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services import market_feed  # noqa: E402

if __name__ == "__main__":
    known = {} if len(sys.argv) > 1 else market_feed.bundled_usd()
    first = (int(sys.argv[1]), 1) if len(sys.argv) > 1 else market_feed.first_open_month(known)
    months = {**known, **market_feed.fetch_usd_months(first, market_feed.istanbul_today())}
    market_feed.USD_FILE.parent.mkdir(exist_ok=True)
    market_feed.USD_FILE.write_text(json.dumps(
        {"source": "TCMB", "rate": "USD/TRY ForexBuying, average of the bulletins of the month",
         "months": dict(sorted(months.items()))}, indent=1) + "\n", encoding="utf-8")
    print(f"{len(months)} months, last: {max(months)} {months[max(months)]}")
