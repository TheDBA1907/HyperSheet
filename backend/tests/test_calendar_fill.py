"""Calendar: Fill right / Fill down seçilen dönemi devam ettirir (pivot.js hsCalFillValues)."""
import json
import re

import pytest

from test_cell_fill import SERIES
from test_tab_and_formula_save import JS, function, run

PIVOT = (JS / "pivot.js").read_text(encoding="utf-8")
CODE = SERIES + re.search(r"^const HS_MONTHS_TR = .*?;\n", PIVOT, re.M).group(0) + "let hsCal = {};\n" + "".join(
    function("pivot.js", n) for n in ("hsCalKey", "hsCalSorted", "hsCalText", "hsCalFillValues"))


@pytest.mark.parametrize("level, picked, selected, count, last", [
    ("Month", ["Ocak 2026"], None, 12, "Aralık 2026"),          # one pick, one cell: to the end of the year
    ("Month", ["Kasım 2026"], None, 2, "Aralık 2026"),
    ("Month", ["Ocak 2026"], {"down": 15, "right": 1}, 15, "Mart 2027"),   # the selected cells decide
    ("Month", ["Ocak 2026", "Şubat 2026"], None, 2, "Şubat 2026"),         # several picks: only those
    ("Month", ["Şubat 2026", "Ocak 2026"], {"down": 4, "right": 1}, 4, "Nisan 2026"),
    ("Month", ["Ocak 2026", "Mart 2026", "Nisan 2026"], {"down": 9, "right": 1}, 3, "Nisan 2026"),   # no series
    ("Quarter", ["2026 Q1"], None, 4, "2026 Q4"),
    ("Half", ["2026 H1"], None, 2, "2026 H2"),
    ("Week", ["2026 W50"], None, 4, "2026 W53"),
    ("Date", ["2026-02-01"], None, 28, "28.02.2026"),
    ("Year", ["2026"], None, 5, "2030"),
])
def test_fill_down(level, picked, selected, count, last):
    cal = json.dumps({"level": level, "selected": selected})
    out = run(CODE + f"hsCal = {cal}; hsCal.picked = new Set({json.dumps(picked)});"
              'const v = hsCalFillValues("down"); console.log(JSON.stringify([v.length, v[v.length - 1]]));')
    assert out == [count, last]
