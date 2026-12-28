"""Hücreye yazınca / silince fark, yüzde ve ara toplamlar yenilenir (arayüz kuralları).
Repo'da tarayıcı testi yok; bunlar pivot.js'teki kuralların silinmediğini denetler, davranışı değil."""
import re
from pathlib import Path

SRC = (Path(__file__).resolve().parents[1] / "app/static/js/pivot.js").read_text(encoding="utf-8")


def function(name):
    return re.search(rf"function {name}\(.*?\n}}\n", SRC, re.S).group(0)


def test_every_write_asks_for_a_refresh():
    paste = re.search(r"window\.hsPasteText = .*?\n};\n", SRC, re.S).group(0)
    for body in (function("hsWriteCell"), paste):
        assert "hsRefresh.writes += 1;" in body
        assert re.search(r"finally \{.*hsWriteFinished\(\);", body, re.S)
    assert "hsRefresh.needed = true;" in function("hsWriteFinished")


def test_refresh_waits_for_writes_and_open_edits():
    """Yazılmakta olan metin bozulmaz: hem istekten önce hem yanıt gelince bakılır."""
    wait = function("hsRefreshMustWait")
    assert "hsRefresh.writes > 0" in wait and "getEditingCells()" in wait and "#formulaInput" in wait
    assert function("hsRefreshNow").count("hsRefreshMustWait()") == 2
    assert 'addEventListener("cellEditingStopped", hsRefreshSoon)' in SRC
    assert 'input.addEventListener("blur", hsRefreshSoon)' in SRC


def test_late_answer_does_not_cover_a_newer_value():
    assert function("hsWriteCell").count("if (isLatest()) {") == 3


def test_focus_never_moves_to_the_row_that_took_the_place():
    body = function("hsUpdatePivotGrid")
    assert body.index("gridApi.clearFocusedCell();") < body.index("hsRenderPivotGrid(rawResult);")
    assert "if (focus) {" in body
