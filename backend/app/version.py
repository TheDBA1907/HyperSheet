"""The version you see next to the logo. Change it together with CHANGELOG.md and the git tag."""
from datetime import date

VERSION = "0.3"
RELEASED = date(2026, 12, 30)
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()   # not strftime: it follows the server's language
LABEL = f"v{VERSION} · {RELEASED.day} {MONTHS[RELEASED.month - 1]}"
