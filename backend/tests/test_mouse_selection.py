"""Mouse tuşu basılı değilken seçim büyümez (hypersheet.js handleCellMouseOver)."""
from test_tab_and_formula_save import function, run


def test_selection_grows_only_while_the_button_is_held():
    code = """
let isSelectingCells = true, selectionEndCell = null; const refreshCellSelection = () => {};
const over = (rowIndex, buttons) => { handleCellMouseOver({ rowIndex, column: { getColId: () => "c0" }, event: { buttons } });
    return [selectionEndCell && selectionEndCell.rowIndex, isSelectingCells]; };
""" + function("hypersheet.js", "handleCellMouseOver")
    # held: grows; released without a mouseup: stops, also when another button is pressed later
    assert run(code + "console.log(JSON.stringify([over(1, 1), over(2, 0), over(3, 1)]));") == [
        [1, True], [1, False], [1, False]]
