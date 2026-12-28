"""Untangle Data, CSV: safe fixes only, everything unsure is a question, nothing is lost."""
from decimal import Decimal as D

import pytest

from app.services import untangle
from app.services.untangle import UntangleError, clean_csv


@pytest.fixture
def clean(tmp_path):
    def run(text, encoding="utf-8"):
        p = tmp_path / "t.csv"
        p.write_bytes(text.encode(encoding))
        result = clean_csv(p)
        assert p.read_bytes() == text.encode(encoding)      # the source is never modified
        return result
    return run


def column(result, name):
    i = result.headers.index(name)
    return [r[i] for r in result.rows]


def col_type(result, name):
    return next(c["type"] for c in result.report["columns"] if c["name"] == name)


def kinds(result):
    return [q["kind"] for q in result.report["questions"]]


def question(result, kind):
    found = [q for q in result.report["questions"] if q["kind"] == kind]
    assert len(found) == 1, kinds(result)
    return found[0]


# --- safe fixes

def test_clean_file_has_no_questions(clean):
    r = clean("Şube;Tutar\n  Ege   Bölge ;1.234,56\n\n;;\nMarmara;\nAkdeniz;0\n")
    assert r.rows == [["Ege Bölge", D("1234.56")], ["Marmara", None], ["Akdeniz", D(0)]]   # empty is not zero
    assert r.report["ready"] and r.report["questions"] == []
    assert r.report["rows"] == {"before": 5, "after": 3, "blank_removed": 2}
    assert [c["line"] for c in r.report["changes"] if c["kind"] == "blank_row"] == [3, 4]
    assert {"kind": "spaces", "line": 2, "column": "Şube", "before": "  Ege   Bölge ", "after": "Ege Bölge"} \
        in r.report["changes"]
    assert r.report["totals"]["Tutar"]["before"] == r.report["totals"]["Tutar"]["after"] == D("1234.56")


def test_windows_1254(clean):
    r = clean("Şube;Tutar\nIğdır;5\n", "cp1254")
    assert r.rows == [["Iğdır", D(5)]] and r.report["encoding"] == "cp1254"


def test_totals_are_exact(clean):
    r = clean("Ad;Tutar\n" + "A;0,10\n" * 3)
    assert r.report["totals"]["Tutar"]["after"] == D("0.30")


# --- "abc" in a number column

def test_text_in_number_column(clean):
    r = clean("Ad;Tutar\nA;10,50\nB;abc\nC;20,00\n")
    assert column(r, "Tutar") == [D("10.50"), "abc", D("20.00")]
    q = question(r, "not_a_number")
    assert q["lines"] == [3] and q["values"] == ["abc"]
    assert r.report["totals"]["Tutar"]["not_counted"] == [{"line": 3, "value": "abc"}]
    assert not r.report["ready"]


def test_mostly_text_column_is_asked_not_converted(clean):
    r = clean("Not;Tutar\nyok;1\nvar;2\n5;3\n")
    assert column(r, "Not") == ["yok", "var", "5"] and kinds(r) == ["mixed_column"]


# --- rows longer than the header

def test_long_row_keeps_every_cell(clean):
    r = clean("Ad;Tutar\nA;5\nB;7;fazla\nC;8;;\n")
    assert r.headers == ["Ad", "Tutar", "Sütun 3"]
    assert r.rows == [["A", D(5), None], ["B", "7", "fazla"], ["C", D(8), None]]
    assert question(r, "long_row")["lines"] == [3]
    assert r.report["totals"]["Tutar"]["not_counted"] == [{"line": 3, "value": "7"}]


# --- "Toplam" rows

@pytest.mark.parametrize("label", ["Toplam", "TOPLAM", "Genel Toplam", "ARA TOPLAM:", "Ege Toplamı", "Total"])
def test_total_row_is_kept_and_asked(clean, label):
    r = clean(f"Şube;Tutar\nEge;10,50\nMarmara;20,00\n{label};30,50\n")
    assert len(r.rows) == 3 and kinds(r) == ["total_row"]
    assert question(r, "total_row")["lines"] == [4]
    t = r.report["totals"]["Tutar"]
    assert t["after"] == D("61.00") and t["without_total_rows"] == D("30.50")


# --- 1.234 and 1.234,56

def test_dot_is_thousands_when_the_column_shows_it(clean):
    r = clean("Ad;Tutar\nA;1.234\nB;1.234,56\n")
    assert column(r, "Tutar") == [D(1234), D("1234.56")] and r.report["ready"]


@pytest.mark.parametrize("text", ["Ad;Tutar\nA;1.234\nB;500\n", "Ad,Tutar\nA,1.234\nB,500\n"])
def test_1234_alone_is_asked_whatever_the_delimiter(clean, text):
    r = clean(text)
    assert column(r, "Tutar") == ["1.234", "500"] and kinds(r) == ["number_format"]


def test_turkish_numbers_in_a_comma_file(clean):
    r = clean('Ad,Tutar\nA,"1.234,56"\nB,1.234\nC,"1,5"\n')
    assert column(r, "Tutar") == [D("1234.56"), D(1234), D("1.5")] and r.report["ready"]


def test_english_numbers(clean):
    r = clean('Ad,Tutar\nA,"1,234.56"\nB,"1,234"\n')
    assert column(r, "Tutar") == [D("1234.56"), D(1234)] and r.report["ready"]


@pytest.mark.parametrize("cells", [("1.234,56", "1,234.56"), ("12.50", "1.234"), ("12,50", "1,234")])
def test_conflicting_formats_are_asked(clean, cells):
    r = clean("Ad;Tutar\nA;{}\nB;{}\n".format(*cells))
    assert column(r, "Tutar") == list(cells) and kinds(r) == ["number_format"]


def test_accounting_negative_is_asked(clean):
    r = clean("Ad;Tutar\nA;100,00\nB;(50,00)\nC;25,00-\nD;-5,00\n")
    assert column(r, "Tutar") == [D("100.00"), "(50,00)", "25,00-", D("-5.00")]
    assert question(r, "negative")["lines"] == [3, 4]


def test_currency(clean):
    r = clean("Ad;Tutar\nA;₺1.234,56\nB;10,00 TL\n")
    assert column(r, "Tutar") == [D("1234.56"), D("10.00")] and r.report["ready"]
    r = clean("Ad;Tutar\nA;10,00 TL\nB;10,00 $\n")
    assert column(r, "Tutar") == ["10,00 TL", "10,00 $"] and kinds(r) == ["currency"]


# --- codes

LONG = "12345678901234567890"


@pytest.mark.parametrize("header", ["Hesap No", "Referans"])
def test_20_digit_number_keeps_every_digit(clean, header):
    r = clean(f"{header};Tutar\n{LONG};5\n")
    assert column(r, header) == [LONG] and col_type(r, header) == "code" and r.report["ready"]


def test_120_001_as_a_code(clean):
    r = clean("Hesap Kodu;Tutar\n120.001;5\n320.015;6\n")
    assert column(r, "Hesap Kodu") == ["120.001", "320.015"]
    assert col_type(r, "Hesap Kodu") == "code" and r.report["ready"]


def test_120_001_without_a_telling_header_is_asked(clean):
    r = clean("Kalem;Tutar\n120.001;5\n320.015;6\n")
    assert column(r, "Kalem") == ["120.001", "320.015"] and kinds(r) == ["number_format"]


def test_leading_zeros_and_iban(clean):
    r = clean("Sicil;IBAN\n00123;TR33 0006 1005 1978 6457 8413 26\n00045;TR330006100519786457841326\n")
    assert r.rows == [["00123", "TR33 0006 1005 1978 6457 8413 26"], ["00045", "TR330006100519786457841326"]]
    assert r.report["ready"]


@pytest.mark.parametrize("text", ["X;Y\n00123;a\n45;b\n", "X;Y\n5321234567;a\n", "Toplam Hesap;Y\n1.234,56;a\n"])
def test_maybe_a_code_is_asked(clean, text):
    r = clean(text)
    assert [row[0] for row in r.rows] == [line.split(";")[0] for line in text.splitlines()[1:]]
    assert kinds(r) == ["code_or_number"]


# --- IŞIK / ışık

def test_turkish_i_names_are_asked_not_merged(clean):
    r = clean("Şube;Tutar\nIŞIK;1\nışık;2\nIşık;3\nİzmir;4\nizmir;5\nAnkara;6\n")
    assert column(r, "Şube") == ["IŞIK", "ışık", "Işık", "İzmir", "izmir", "Ankara"]
    assert [q["values"] for q in r.report["questions"]] == [["IŞIK", "ışık", "Işık"], ["İzmir", "izmir"]]
    assert set(kinds(r)) == {"same_name"}


# --- 03.04.2026

def test_date_order_is_asked(clean):
    r = clean("Tarih;Tutar\n03.04.2026;1\n05.06.2026;2\n")
    assert column(r, "Tarih") == ["03.04.2026", "05.06.2026"]
    assert question(r, "date_order")["lines"] == [2, 3]


def test_date_order_is_known_from_the_column(clean):
    r = clean("Tarih;Tutar\n03.04.2026;1\n25.04.2026;2\n")
    assert r.report["ready"] and r.report["columns"][0] == {"name": "Tarih", "type": "date", "reason": "gün/ay/yıl"}
    assert column(r, "Tarih") == ["03.04.2026", "25.04.2026"]


def test_conflicting_and_impossible_dates_are_asked(clean):
    assert kinds(clean("Tarih\n25.04.2026\n04.25.2026\n")) == ["date_order"]
    assert kinds(clean("Tarih\n25.04.2026\n31.02.2026\n")) == ["invalid_date"]


# --- never load what cannot be explained

def test_broken_quote_and_empty_file_are_refused(clean):
    with pytest.raises(UntangleError):
        clean('Ad;Tutar\nA;"5\nB;6\n')
    with pytest.raises(UntangleError):
        clean("\n;;\n")


def test_first_row_with_numbers_is_asked(clean):
    assert "header" in kinds(clean("Ege;10\nMarmara;20\n"))


def test_unexplained_difference_is_refused(clean, monkeypatch):
    monkeypatch.setattr(untangle._Column, "value", lambda self, text: D(999) if text == "20,00" else text)
    with pytest.raises(UntangleError):
        clean("Ad;Tutar\nA;10,00\nB;20,00\n")
