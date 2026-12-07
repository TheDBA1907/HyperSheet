"""İki ya da daha çok boyut aynı eksendeyse yalnız verisi olan kombinasyonlar gelir
(Excel pivotu gibi): Dept × Kişi × Tarih, her kişi × her tarih değil."""
from app.storage.hyperfile import HyperFile, HyperFileError

import pytest


def _book(tmp_path, people=300, dates=300):
    f = HyperFile.create(tmp_path / "kisiler.hyper")
    f.add_dimension("Dept", ["Java", "Arch"])
    f.add_dimension("Kişi", [f"K{i}" for i in range(people)])
    f.add_dimension("Tarih", [f"2020-01-{i:03d}" for i in range(dates)])
    f.add_dimension("Ölçü", ["Nisan", "Mayıs"])
    cells = []
    for i in range(people):
        for m in ("Nisan", "Mayıs"):
            cells.append(({"Dept": "Java" if i % 2 else "Arch", "Kişi": f"K{i}",
                           "Tarih": f"2020-01-{i:03d}", "Ölçü": m}, 10 + i))
    f.set_cells(cells)
    return f


def test_only_existing_combinations(tmp_path):
    f = _book(tmp_path)
    p = f.pivot(rows=["Dept", "Kişi", "Tarih"], columns=["Ölçü"], max_cells=200_000)
    assert len(p["row_headers"]) == 300          # not 2 × 300 × 300 = 180.000
    assert p["row_headers"][0] == ["Java", "K1", "2020-01-001"]   # member order kept
    assert all(v is not None for row in p["values"] for v in row)
    f.close()


def test_single_dimension_keeps_all_members(tmp_path):
    f = _book(tmp_path, people=3, dates=5)
    p = f.pivot(rows=["Tarih"], columns=["Ölçü"])
    assert len(p["row_headers"]) == 5            # empty dates stay (for typing in)
    f.close()


def test_formula_rows_stay_with_two_dims(tmp_path):
    f = HyperFile.create(tmp_path / "b.hyper")
    f.add_dimension("Bölge", ["Ege", "Marmara", "Akdeniz"])
    f.add_dimension("Kalem", ["Gelir", "Gider"])
    f.set_cells([({"Bölge": "Ege", "Kalem": "Gelir"}, 100), ({"Bölge": "Ege", "Kalem": "Gider"}, 60),
                 ({"Bölge": "Marmara", "Kalem": "Gelir"}, 50)])
    f.set_formula("Kalem", "Kâr", "Gelir - Gider")
    p = f.pivot(rows=["Bölge", "Kalem"])
    t = {tuple(h): v for h, v in zip(p["row_headers"], p["values"])}
    assert t[("Ege", "Kâr")] == [40]
    assert ("Akdeniz", "Gelir") not in t           # no data in Akdeniz
    f.close()


def test_still_too_big(tmp_path):
    f = _book(tmp_path, people=50, dates=50)
    with pytest.raises(HyperFileError):
        f.pivot(rows=["Dept", "Kişi", "Tarih"], columns=["Ölçü"], max_cells=10)
    f.close()


def test_subtotals_for_groups(tmp_path):
    f = HyperFile.create(tmp_path / "s.hyper")
    f.add_dimension("Bölge", ["Ege", "Marmara"])
    f.add_dimension("Şehir", ["İzmir", "Manisa", "İstanbul"])
    f.add_dimension("Kalem", ["Gelir", "Gider"])
    f.set_cells([({"Bölge": "Ege", "Şehir": "İzmir", "Kalem": "Gelir"}, 100),
                 ({"Bölge": "Ege", "Şehir": "Manisa", "Kalem": "Gelir"}, 50),
                 ({"Bölge": "Ege", "Şehir": "İzmir", "Kalem": "Gider"}, 60),
                 ({"Bölge": "Marmara", "Şehir": "İstanbul", "Kalem": "Gelir"}, 300),
                 ({"Bölge": "Marmara", "Şehir": "İstanbul", "Kalem": "Gider"}, 200)])
    f.set_formula("Kalem", "Marj", "(Gelir - Gider) / Gelir")
    p = f.pivot(rows=["Bölge", "Şehir"], columns=["Kalem"])
    sub = p["row_subtotals"][0]
    t = {tuple(h): v for h, v in zip(sub["row_headers"], sub["values"])}
    assert t[("Ege",)][:2] == [150, 60]
    assert abs(t[("Ege",)][2] - 0.6) < 1e-9          # (150-60)/150, not a sum of margins
    assert "row_subtotals" not in f.pivot(rows=["Bölge"], columns=["Kalem"])
    f.close()
