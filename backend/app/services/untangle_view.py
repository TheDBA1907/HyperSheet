"""Untangle Data on the screen: one step of the dialog as plain JSON.

The browser keeps the answers; every step cleans the uploaded file again from the start
(app/services/untangle.py). Here the result becomes what the dialog shows: one question with
its rows, and at the end the sheet (Workbench cells) and a short report.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from app.services import workbench
from app.services.untangle import CleanTable, UntangleError, clean_csv, source_rows, tr_number

MAX_SHOWN_ROWS = 50         # rows beside a question; the rest is counted
ROWS_ABOVE_TOTAL = 5        # a total row makes sense only with the rows above it
MAX_EXAMPLES = 20           # per kind of change in the report

CHANGES = {
    "blank_row": "Boş satır silindi", "total_row": "Toplam satırı çıkarıldı", "spaces": "Fazla boşluk silindi",
    "number": "Metin sayıya çevrildi", "date": "Metin tarihe çevrildi", "answer": "Cevabınızla değişti",
    "header": "Sütuna ad verildi", "short_row": "Eksik hücreli satır boşla tamamlandı",
}


def step(path: Path, filename: str, answers: dict | None = None, sha256: str | None = None, sheet: bool = False) -> dict:
    result = clean_csv(path, answers, sha256)
    report = result.report
    questions = report["questions"]
    out = {
        "file": filename, "sha256": report["sha256"],
        "rows": report["rows"]["before"], "columns": len(result.headers),
        "answered": len(report["answers"]), "remaining": len(questions),
        "ready": report["ready"], "message": report["message"],
        "question": _question(path, result, questions[0]) if questions else None,
        "report": _report(result) if report["ready"] else None,
    }
    if sheet:
        if not report["ready"]:
            raise UntangleError(report["message"])
        try:
            cells, formats = workbench.cells_from_table(result.headers, result.rows)
        except ValueError as error:
            raise UntangleError(f"Temiz tablo sayfaya birebir yazılamadı: {error}")
        out["sheet"] = {
            "cells": cells, "formats": formats,
            "numeric_columns": [i for i, c in enumerate(report["columns"]) if c["type"] == "number"],
        }
    return out


def _question(path: Path, result: CleanTable, question: dict) -> dict:
    affected = question["lines"]
    shown = set(affected[:MAX_SHOWN_ROWS])
    if question["kind"] == "total_difference":
        shown.add(affected[-1])         # the total row itself
    if question["kind"] == "total_row":
        shown |= set(range(max(2, affected[0] - ROWS_ABOVE_TOTAL), affected[0]))
    rows = [{"line": line, "cells": cells, "affected": line in affected}
            for line, cells in source_rows(path, shown) if any(c.strip() for c in cells)]
    column = question["column"]
    return {
        "id": question["id"], "kind": question["kind"], "text": question["text"], "options": question["options"],
        "headers": result.headers, "column": result.headers.index(column) if column else None,
        "rows": rows, "more": len(set(affected) - shown),
        "values": question["values"][:MAX_SHOWN_ROWS],
    }


def _text(value) -> str:
    if value is None:
        return "(boş)"
    if isinstance(value, Decimal):
        return tr_number(value)
    if isinstance(value, datetime):
        return value.strftime("%d.%m.%Y %H:%M")
    if isinstance(value, date):
        return f"{value.day:02}.{value.month:02}.{value.year:04}"
    return str(value)


def _report(result: CleanTable) -> dict:
    report = result.report
    counts = Counter(c["kind"] for c in report["changes"])
    examples = defaultdict(list)
    for c in report["changes"]:
        if len(examples[c["kind"]]) < MAX_EXAMPLES:
            examples[c["kind"]].append({
                "line": c["line"], "column": c["column"] or "",
                "before": "" if c["kind"] == "blank_row" else _text(c["before"]),
                "after": "" if c["kind"] in ("blank_row", "total_row") else _text(c["after"])})
    return {
        "rows": report["rows"],
        "totals": [{"column": name, "before": _text(t["before"]), "by_answers": _text(t["by_answers"]) if t["by_answers"] else "",
                    "total_rows_removed": _text(t["total_rows_removed"]) if t["total_rows_removed"] else "",
                    "after": _text(t["after"]),
                    "not_counted": [{"line": n["line"], "value": n["value"]} for n in t["not_counted"][:MAX_EXAMPLES]]}
                   for name, t in report["totals"].items()],
        "changes": [{"kind": kind, "label": label, "count": counts[kind], "examples": examples[kind]}
                    for kind, label in CHANGES.items() if counts[kind]],
        "total_rows": [{"line": t["line"], "rows": t["rows"], "type": t["type"], "columns": [
            {"column": c["column"], "file": _text(c["file_total"]), "calculated": _text(c["calculated_total"]),
             "difference": _text(c["difference"]) if c["difference"] is not None else "?",
             "same": c["difference"] == 0, "cause": c["likely_cause"]} for c in t["columns"]]}
            for t in report["total_rows"]],
    }
