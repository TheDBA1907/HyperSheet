"""v0.3: yazılmakta olan rakam kaybolmaz, yanlış yere gitmez.

Makinede Node yok, bu yüzden test_pivot_refresh.py gibi kaynak metne bakar; gerçek davranış tarayıcıda denendi.
"""
import re
from pathlib import Path

JS = Path(__file__).resolve().parents[1] / "app/static/js"
SRC = (JS / "pivot.js").read_text(encoding="utf-8")


def function(name):
    return re.search(rf"^(?:async )?function {name}\(.*?\n}}\n", SRC, re.S | re.M).group(0)


def before(text, first, second):
    return text.index(first) < text.index(second)


def test_filter_or_workbook_change_saves_the_open_edit_in_its_own_place():
    # the edit ends before the layout, the workbook or the table changes
    assert before(function("hsChangeLayout"), "gridApi.stopEditing()", "hsState.layout = next")
    assert before(function("hsUndoLayout"), "gridApi.stopEditing()", "hsState.layout = ")
    assert before(function("hsOpenFile"), "gridApi.stopEditing()", "hsOpenFileNow(name)")
    assert "hsState.file = name" in function("hsOpenFileNow")
    assert before(function("hsRenderPivotGrid"), "gridApi.stopEditing()", "hsState.rawResult = rawResult")
    # AG Grid reports the edit a moment later: workbook and filters come from the table it was typed in
    assert "Object.assign(result, { layoutKey, layout, file });" in function("hsFetchPivot")
    assert "const l = result.layout;" in function("hsCellCoords")
    write = function("hsWriteCell")
    assert "const { file } = node.data._result;" in write and "hsState.file" not in write
    assert "}, file);" in write   # the "unsaved" mark goes to that workbook too


def test_going_to_the_workbench_saves_the_open_edit():
    assert before(function("hsShowBlankGrid"), "gridApi.stopEditing()", "window.hsPivotMode = false")
    changed = function("hsOnCellValueChanged")
    assert "event.node.data._result" in changed and "hsPivotMode" not in changed and "hsState" not in changed
    assert before(function("hsCaptureBench"), "gridApi.stopEditing()", "gridApi.forEachNode")   # and leaving it


def test_typing_after_tab_replaces_the_old_number_in_the_workbench():
    editor = (JS / "cell-editor.js").read_text(encoding="utf-8")
    assert 'window.event.key === "Tab"' in editor
    assert "ta.setSelectionRange(this.openedByTab ? 0 : end, end);" in editor
