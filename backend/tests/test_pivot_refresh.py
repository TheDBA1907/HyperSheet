"""Hücreye yazınca / silince fark, yüzde ve ara toplamlar yenilenir (arayüz kuralları).
Repo'da tarayıcı testi yok; bunlar pivot.js'teki kuralların silinmediğini denetler, davranışı değil."""
import re
from pathlib import Path

SRC = (Path(__file__).resolve().parents[1] / "app/static/js/pivot.js").read_text(encoding="utf-8")


def function(name):
    return re.search(rf"function {name}\(.*?\n}}\n", SRC, re.S).group(0)


def test_every_write_asks_for_a_refresh():
    paste = re.search(r"window\.hsPasteText = .*?\n};\n", SRC, re.S).group(0)
    assert "await hsWriteBlock(" in paste   # paste and fill share the write
    for body in (function("hsWriteCell"), function("hsWriteBlock")):
        assert "hsRefresh.writes += 1;" in body
        assert re.search(r"finally \{.*hsWriteFinished\(\);", body, re.S)
    assert "hsRefresh.needed = true;" in function("hsWriteFinished")


def test_refresh_waits_for_writes_and_open_edits():
    """Yazılmakta olan metin bozulmaz: hem istekten önce hem yanıt gelince bakılır."""
    wait = function("hsRefreshMustWait")
    typing = function("hsIsTyping")
    assert "hsRefresh.writes > 0" in wait and "getEditingCells()" in typing and "#formulaInput" in typing
    # only a formula change may renew the numbers around an open edit, and that never redraws
    assert "(!hsRefresh.whileTyping && hsIsTyping())" in wait
    update = function("hsUpdatePivotGrid")
    assert update.index("if (hsIsTyping()) {") < update.index("hsRenderPivotGrid(rawResult);")
    assert function("hsRefreshNow").count("hsRefreshMustWait()") == 2
    assert 'addEventListener("cellEditingStopped", hsRefreshSoon)' in SRC
    assert 'input.addEventListener("blur", hsRefreshSoon)' in SRC


def test_late_answer_does_not_cover_a_newer_value():
    assert function("hsWriteCell").count("if (isLatest()) {") == 3


def test_focus_never_moves_to_the_row_that_took_the_place():
    body = function("hsUpdatePivotGrid")
    assert body.index("gridApi.clearFocusedCell();") < body.index("hsRenderPivotGrid(rawResult);")
    assert "if (focus) {" in body


def test_unapplied_formula_bar_text_is_not_overwritten():
    """Çubuktaki kaydedilmemiş metin, onay düğmesi basılıyken ya da odak düğmedeyken de korunur."""
    assert "hsBarEdited ||" in function("hsIsTyping")
    assert "(hsBarEdited && !discard)" in function("hsUpdateFormulaBar")
    assert 'apply.addEventListener("mousedown", event => event.preventDefault());' in SRC


def test_emptied_rows_stay_until_layout_or_workbook_changes():
    assert "hsUpdatePivotGrid(hsKeepEmptied(result, hsState.rawResult))" in function("hsRefreshNow")
    assert "before.layoutKey !== result.layoutKey" in function("hsKeepEmptied")
    assert "hsKeepEmptied" not in function("hsRunPivot")


def test_typed_text_is_shown_as_typed_until_the_server_answers():
    """"1.500" kayıt sürerken 1,5; "1.234,5" NaN görünmemeli."""
    assert 'if (typeof v === "string") {' in function("hsFormatValue")


def test_focus_moves_at_once_after_enter():
    """Kuyrukta bekleyen tuş eski hücreye gitmesin: odak setTimeout ile sonradan taşınmaz."""
    grid = (Path(__file__).resolve().parents[1] / "app/static/js/hypersheet.js").read_text(encoding="utf-8")
    body = re.search(r"function handleGridNavigationKey\(.*?\n}\n", grid, re.S).group(0)
    assert "setTimeout(" not in body
    assert body.rindex("gridApi.stopEditing();") < body.rindex("gridApi.setFocusedCell(")
