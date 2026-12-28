"""Untangle Data, CSV: safe fixes only, everything unsure is a question, nothing is lost;
answers clean the source again from the start."""
from datetime import date, datetime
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
    assert r.report["rows"] == {"before": 5, "after": 3, "blank_removed": 2, "total_rows_removed": 0}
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
    assert column(r, "Tarih") == [date(2026, 4, 3), date(2026, 4, 25)]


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


# ---------------------------------------------------------------- answers

@pytest.fixture
def ask(tmp_path):
    """ask(text) -> answer(answers): every call cleans the same source file again."""
    def start(text):
        p = tmp_path / "a.csv"
        p.write_bytes(text.encode())
        first = clean_csv(p)

        def answer(answers):
            result = clean_csv(p, answers, first.report["sha256"])
            assert p.read_bytes() == text.encode()
            return result
        return answer
    return start


def ids(result):
    return [q["id"] for q in result.report["questions"]]


def assert_ready(result):
    assert result.report["questions"] == []
    assert result.report["ready"] is True and result.report["message"] == "Yüklemeye hazır"


EXAMPLE = """Hesap No;Şube;Kalem Kodu;Tarih;Tutar
12345678901234567890; IŞIK ;120.001;03.04.2026;1.234,56
00123;ışık;120.002;05.04.2026;1.234
;;;;
00124;Ege   Bölge;120.003;06.04.2026;abc
00125;Marmara;120.004;07.04.2026;100,00;fazla
;Toplam;;;2.468,56
"""
EXAMPLE_ANSWERS = {
    "date_order:Tarih": "dmy", "same_name:Şube:isik": "same", "total_row:7": "total",
    "not_a_number:Tutar:abc": "empty", "long_row:6": "drop_extra",
}


def test_example_from_questions_to_ready(ask):
    answer = ask(EXAMPLE)
    first = answer({})
    assert set(ids(first)) == set(EXAMPLE_ANSWERS)
    assert first.report["message"] == "Yüklemeye hazır değil: 5 soru var"

    r = answer(EXAMPLE_ANSWERS)
    assert r.headers == ["Hesap No", "Şube", "Kalem Kodu", "Tarih", "Tutar"]
    assert r.rows == [
        [LONG, "IŞIK", "120.001", date(2026, 4, 3), D("1234.56")],
        ["00123", "IŞIK", "120.002", date(2026, 4, 5), D(1234)],
        ["00124", "Ege Bölge", "120.003", date(2026, 4, 6), None],
        ["00125", "Marmara", "120.004", date(2026, 4, 7), D("100.00")],
    ]
    assert r.report["total_rows"] == [{"line": 7, "type": "total", "rows": 4, "columns": [
        {"column": "Tutar", "file_total": D("2468.56"), "calculated_total": D("2568.56"),
         "difference": D("-100.00"),
         "likely_cause": "Fark, 6. satırdaki tutarla (100,00) aynı: dosyadaki toplam bu satırı içermiyor olabilir."}]}]
    assert question(r, "total_difference")["lines"] == [6, 7]
    assert ids(r) == ["total_difference:7:Tutar:-100.00"] and not r.report["ready"]

    r = answer({**EXAMPLE_ANSWERS, "total_difference:7:Tutar:-100.00": "accept"})
    assert_ready(r)
    assert r.report["rows"] == {"before": 6, "after": 4, "blank_removed": 1, "total_rows_removed": 1}


def test_each_answer_starts_from_the_source(ask):
    answer = ask("Ad;Tutar\nA;1,5\nC;3\nB;abc\n")
    assert column(answer({"not_a_number:Tutar:abc": "empty"}), "Tutar") == [D("1.5"), D(3), None]
    assert column(answer({"not_a_number:Tutar:abc": {"replace": "2,5"}}), "Tutar") == [D("1.5"), D(3), D("2.5")]
    assert column(answer({}), "Tutar") == [D("1.5"), D(3), "abc"]


def test_wrong_answers_are_refused(ask, tmp_path):
    answer = ask("Ad;Tutar\nA;1,5\nC;3\nB;abc\n")
    assert ids(answer({})) == ["not_a_number:Tutar:abc"]
    for bad in ({"not_a_number:Tutar:abc": "sil"}, {"not_a_number:Tutar:abc": "replace"},
                {"not_a_number:Tutar:abc": {"replace": "xyz"}}, {"not_a_number:Tutar:yok": "empty"}):
        with pytest.raises(UntangleError):
            answer(bad)
    with pytest.raises(UntangleError):                          # answers without the file they belong to
        clean_csv(tmp_path / "a.csv", {"not_a_number:Tutar:abc": "empty"})
    (tmp_path / "a.csv").write_text("Ad;Tutar\nA;abc\n")        # the file changed in the meantime
    with pytest.raises(UntangleError):
        answer({"not_a_number:Tutar:abc": "empty"})


# --- dates

def test_date_order_answer_gives_real_dates(ask):
    answer = ask("Tarih\n03.04.2026\n05.06.2026 14:30\n")
    r = answer({"date_order:Tarih": "dmy"})
    assert column(r, "Tarih") == [date(2026, 4, 3), datetime(2026, 6, 5, 14, 30)]
    assert_ready(r)
    assert column(answer({"date_order:Tarih": "mdy"}), "Tarih") == [date(2026, 3, 4), datetime(2026, 5, 6, 14, 30)]


def test_date_that_does_not_fit_the_answered_order_is_asked(ask):
    answer = ask("Tarih\n25.04.2026\n04.25.2026\n")
    r = answer({"date_order:Tarih": "dmy"})
    assert column(r, "Tarih") == [date(2026, 4, 25), "04.25.2026"] and ids(r) == ["invalid_date:Tarih:04.25.2026"]
    r = answer({"date_order:Tarih": "dmy", "invalid_date:Tarih:04.25.2026": {"replace": "26.04.2026"}})
    assert column(r, "Tarih") == [date(2026, 4, 25), date(2026, 4, 26)]
    assert_ready(r)


def test_two_digit_years_are_asked(ask):
    answer = ask("Tarih\n25.04.26\n")
    assert ids(answer({})) == ["century:Tarih"] and column(answer({}), "Tarih") == ["25.04.26"]
    assert column(answer({"century:Tarih": "2000"}), "Tarih") == [date(2026, 4, 25)]


# --- total rows

def test_matching_total_row_is_removed(ask):
    r = ask("Şube;Tutar\nEge;10,50\nMarmara;20,00\nToplam;30,50\n")({"total_row:4": "total"})
    assert r.rows == [["Ege", D("10.50")], ["Marmara", D("20.00")]]
    assert r.report["total_rows"][0]["columns"][0]["difference"] == 0
    t = r.report["totals"]["Tutar"]
    assert (t["before"], t["total_rows_removed"], t["after"]) == (D("61.00"), D("30.50"), D("30.50"))
    assert_ready(r)


def test_subtotals_and_grand_total(ask):
    r = ask("Şube;Tutar\nA;1\nB;2\nAra Toplam;3\nC;4\nAra Toplam;4\nGenel Toplam;7\n")(
        {"total_row:4": "subtotal", "total_row:6": "subtotal", "total_row:7": "total"})
    assert [t["columns"][0]["calculated_total"] for t in r.report["total_rows"]] == [D(3), D(4), D(7)]
    assert len(r.rows) == 3
    assert_ready(r)


def test_total_row_that_is_data_stays(ask):
    r = ask("Firma;Tutar\nTotal Enerji;10\nEge;20\n")({"total_row:2": "no"})
    assert r.rows == [["Total Enerji", D(10)], ["Ege", D(20)]]
    assert_ready(r)


def test_difference_is_asked_only_after_the_other_questions(ask):
    answer = ask("Şube;Tutar\nA;10\nB;abc\nC;1\nD;2\nToplam;18\n")
    r = answer({"total_row:6": "total"})
    assert r.report["total_rows"][0]["columns"][0]["difference"] == D(5)
    assert ids(r) == ["not_a_number:Tutar:abc"]
    assert_ready(answer({"total_row:6": "total", "not_a_number:Tutar:abc": {"replace": "5"}}))
    r = answer({"total_row:6": "total", "not_a_number:Tutar:abc": "empty"})
    assert ids(r) == ["total_difference:6:Tutar:5"]
    with pytest.raises(UntangleError):      # accepting a difference of 5 does not accept another one
        answer({"total_row:6": "total", "not_a_number:Tutar:abc": {"replace": "4"},
                "total_difference:6:Tutar:5": "accept"})


# --- same name

def test_same_name_goes_to_the_whole_column_only(ask):
    answer = ask("Şube;Not\nIŞIK;IŞIK\nışık;b\nEge;c\nışık;d\nIşık;e\n")
    r = answer({"same_name:Şube:isik": "same"})
    assert column(r, "Şube") == ["IŞIK", "IŞIK", "Ege", "IŞIK", "IŞIK"] and column(r, "Not")[0] == "IŞIK"
    assert_ready(r)
    r = answer({"same_name:Şube:isik": {"names": {"IŞIK": "Işık", "ışık": "Işık"}}})
    assert column(r, "Şube") == ["Işık", "Işık", "Ege", "Işık", "Işık"]
    r = answer({"same_name:Şube:isik": "different"})
    assert column(r, "Şube") == ["IŞIK", "ışık", "Ege", "ışık", "Işık"]
    assert_ready(r)


# --- every other question can be answered too

@pytest.mark.parametrize("text, answers, expected", [
    ("X;Y\n1.234;a\n", {"number_format:X": "tr"}, [D(1234)]),
    ("X;Y\n1.234;a\n", {"number_format:X": "en"}, [D("1.234")]),
    ("X;Y\n120.001;a\n", {"number_format:X": "text"}, ["120.001"]),
    ("X;Y\n12.50;a\n1.234;b\n", {"number_format:X": "tr", "not_a_number:X:12.50": {"replace": "12,50"}},
     [D("12.50"), D(1234)]),
    ("X;Y\n10,00;a\n(50,00);b\n", {"negative:X": "yes"}, [D("10.00"), D("-50.00")]),
    ("X;Y\n10,00;a\n(50,00);b\n", {"negative:X": "no"}, [D("10.00"), "(50,00)"]),
    ("X;Y\n10,00 TL;a\n5,00;b\n", {"currency:X": "same"}, [D("10.00"), D("5.00")]),
    ("X;Y\n10,00 TL;a\n5,00 $;b\n", {"currency:X": "text"}, ["10,00 TL", "5,00 $"]),
    ("X;Y\n5321234567;a\n", {"code_or_number:X": "code"}, ["5321234567"]),
    ("X;Y\n5321234567;a\n", {"code_or_number:X": "number"}, [D(5321234567)]),
    ("Toplam Hesap;Y\n1.234,56;a\n", {"code_or_number:Toplam Hesap": "number"}, [D("1234.56")]),
    ("X;Y\nyok;a\nvar;b\n5;c\n", {"mixed_column:X": "text"}, ["yok", "var", "5"]),
    ("Ege;10\nMarmara;20\n", {"header": "data"}, ["Ege", "Marmara"]),
    ("X;Y\na;b;c\n", {"long_row:2": "keep"}, ["a"]),
    ("X,Y\na,1,5\n", {"long_row:2": {"cells": ["a", "1,5"]}}, ["a"]),
])
def test_answers(ask, text, answers, expected):
    r = ask(text)(answers)
    assert [row[0] for row in r.rows] == expected
    assert_ready(r)


def test_corrected_row_is_read_as_numbers(ask):
    r = ask("X,Y\na,1,5\n")({"long_row:2": {"cells": ["a", "1,5"]}})
    assert r.headers == ["X", "Y"] and r.rows == [["a", D("1.5")]]


# --- likely cause of a difference: a hint, never a change

@pytest.mark.parametrize("text, kinds_, cause", [
    ("A;10\nB;20\nToplam;50", {4: "total"}, "iki kez"),                                       # 20 twice
    ("A;1\nB;2\nAra Toplam;3\nC;5\nGenel Toplam;11", {4: "subtotal", 6: "total"}, "ara toplamları"),
    ("A;0,33\nB;0,33\nC;0,33\nToplam;1,00", {5: "total"}, "yuvarlama"),
    ("A;10\nB;20\nToplam;77", {4: "total"}, "bulunamadı"),
])
def test_likely_cause(ask, text, kinds_, cause):
    r = ask("Ad;Tutar\n" + text + "\n")({f"total_row:{line}": a for line, a in kinds_.items()})
    assert cause in r.report["total_rows"][-1]["columns"][0]["likely_cause"]
    assert kinds(r) == ["total_difference"]


def test_likely_cause_points_to_an_emptied_value(ask):
    r = ask("Ad;Tutar\nA;10\nB;x\nC;1\nToplam;18\n")({"total_row:5": "total", "not_a_number:Tutar:x": "empty"})
    assert question(r, "total_difference")["lines"] == [3, 5]
