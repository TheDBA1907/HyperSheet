"""Highlight cells: seçili hücrelerdeki kuralların listesi ve tek tek silme (cell-style.js)."""
import re

from test_tab_and_formula_save import JS, run

SRC = (JS / "cell-style.js").read_text(encoding="utf-8")


def inner(name):
    return re.search(rf"^    (?:async )?function {name}\(.*?\n    }}\n", SRC, re.S | re.M).group(0)


PAGE = """
const blankCond = {}, window = { hsPivotMode: false }, gridApi = { refreshCells() {} }, hsShowMessage = () => {};
const OP_NAMES = { gt: "greater than", lt: "less than" }; const key = (r, f) => `${r}:${f}`;
let cells = [], saved = null, formats = { cond: {} };
const selection = () => cells, fmt = () => formats;
const hsAlignTarget = (r, f) => ({ kind: "member", dim: "Measures", member: f === "c0" ? "Satış" : "Kâr" });
const saveFormats = async f => { formats = f; };
const A = { op: "gt", v: 5, s: "red" }, B = { op: "lt", v: 1, s: "green" };
""" + "".join(inner(n) for n in ("ruleLines", "removeRule", "shown", "ruleText"))


def test_workbench_lists_each_rule_once_and_deletes_only_that_one():
    assert run(PAGE + """
cells = [0, 1, 2].map(rowIndex => ({ rowIndex, field: "col_1" }));
blankCond["0:col_1"] = [A, B]; blankCond["1:col_1"] = [A]; blankCond["9:col_1"] = [A];
const before = ruleLines().map(l => [ruleText(l.rule), l.keys.length, l.of]);
removeRule(ruleLines()[0]).then(() => console.log(JSON.stringify([before, blankCond, ruleLines().length])));
""") == [[["greater than 5", 2, 3], ["less than 1", 1, 3]],
         {"0:col_1": [{"op": "lt", "v": 1, "s": "green"}], "9:col_1": [{"op": "gt", "v": 5, "s": "red"}]}, 1]


def test_workbook_lists_the_rules_of_each_measure():
    assert run(PAGE + """
window.hsPivotMode = true; formats = { cond: { Measures: { "Satış": [A, B], "Kâr": [A] } } };
cells = [{ rowIndex: 0, field: "r0" }, { rowIndex: 0, field: "c0" }, { rowIndex: 1, field: "c0" }, { rowIndex: 0, field: "c1" }];
const before = ruleLines().map(l => [l.member, l.rule.op]);
removeRule(ruleLines()[0]).then(() => console.log(JSON.stringify([before, formats.cond.Measures])));
""") == [[["Satış", "gt"], ["Satış", "lt"], ["Kâr", "gt"]],
         {"Satış": [{"op": "lt", "v": 1, "s": "green"}], "Kâr": [{"op": "gt", "v": 5, "s": "red"}]}]
