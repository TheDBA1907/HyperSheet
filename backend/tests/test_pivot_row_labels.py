"""Tarih sutunu olan Excel: Rows = Sehir, Kategori, Musteri (Tarih toplanir) -> satirlar gelir,
ve arayuzde satir etiketleri bos gorunmez (9 Ara 2026 hatasi)."""
import datetime as dt
import re
from pathlib import Path

from openpyxl import Workbook

from app.services.import_service import import_to_hyper
from app.storage.hyperfile import HyperFile

PIVOT_JS = Path(__file__).resolve().parents[1] / "app/static/js/pivot.js"


def test_date_column_summed_with_three_row_dimensions(tmp_path):
    wb = Workbook()
    ws = wb.active
    ws.append(["Tarih", "Müşteri", "Şehir", "Kategori", "Tutar (TL)"])
    cities, cats = ["İstanbul", "Ankara", "İzmir"], ["A", "B"]
    for i in range(12):
        ws.append([dt.datetime(2026, 1, 5) + dt.timedelta(days=i * 9), f"M{i % 4}",
                   cities[i % 3], cats[i % 2], 100.0 + i])
        ws.cell(ws.max_row, 1).number_format = "DD.MM.YYYY"
    wb.save(tmp_path / "s.xlsx")
    roles = {"Tarih": "dimension", "Müşteri": "dimension", "Şehir": "dimension",
             "Kategori": "dimension", "Tutar (TL)": "measure"}
    import_to_hyper(tmp_path / "s.xlsx", tmp_path / "s.hyper", roles)
    with HyperFile.open(tmp_path / "s.hyper") as f:
        piv = f.pivot(rows=["Şehir", "Kategori", "Müşteri"], columns=["Measures"])
    assert len(piv["values"]) == 12
    assert sum(v[0] for v in piv["values"]) == sum(100.0 + i for i in range(12))
    assert [h[0] for h in piv["row_subtotals"][0]["row_headers"]] == cities


def test_row_label_columns_have_no_guessed_type():
    """AG Grid tahmin ettigi tipi (Tarih -> dateString) sutunda tutar; Rows degisince
    'İstanbul' gecersiz tarih sayilip bos gosteriliyordu. Etiket sutunlari tip tahmini yapmamali."""
    src = PIVOT_JS.read_text(encoding="utf-8")
    block = re.search(r"rowDims\.map\(\(dim, i\) => \(\{(.*?)\}\)\)\)", src, re.S)
    assert block and "cellDataType: false" in block.group(1)


def test_filter_pick_does_not_follow_dimension_to_rows():
    """Filters'ta Şehir = Antalya, Müşteri = Kaya Tekstil seçilip ikisi Rows'a taşınınca seçim
    görünmeden kalıyor, tablo 0 satır oluyordu. Rows/Columns'a giden boyutun seçimi silinmeli
    (takvimden seçilen dönemler hariç) ve kalan bir seçim çipte görünmeli."""
    src = PIVOT_JS.read_text(encoding="utf-8")
    move = re.search(r"function hsMoveDimension\(.*?\n}\n", src, re.S).group(0)
    assert 'if (!target || (target !== "filters" && !hsDateLevel(dim))) {' in move
    assert "delete layout.filters[dim];" in move
    assert 'const picked = zone !== "filters" && l.filters[d] && l.filters[d].length' in src


def test_hidden_filter_on_row_dimensions_gives_zero_rows(tmp_path):
    """Sunucu tarafı: satırdaki iki boyuta kesişmeyen seçim -> 0 satır (arayüzün önlemesi gereken durum)."""
    with HyperFile.create(tmp_path / "f.hyper") as f:
        f.add_dimension("Şehir", ["Bursa", "Antalya"])
        f.add_dimension("Müşteri", ["Kaya", "Yıldız"])
        f.add_dimension("Measures", ["Tutar"])
        f.set_cells([({"Şehir": "Bursa", "Müşteri": "Kaya", "Measures": "Tutar"}, 1.0),
                     ({"Şehir": "Antalya", "Müşteri": "Yıldız", "Measures": "Tutar"}, 2.0)])
        piv = f.pivot(rows=["Şehir", "Müşteri"], columns=["Measures"],
                      filters={"Şehir": ["Antalya"], "Müşteri": ["Kaya"]})
        assert piv["values"] == []
        assert len(f.pivot(rows=["Şehir", "Müşteri"], columns=["Measures"])["values"]) == 2


def test_group_rows_use_arrows_not_boxes():
    """Gruplar ▸ (kapalı) / ▾ (açık) okla gösterilir; ok hücre değerine yazılmaz (kopyalanan etiket düz kalır)."""
    src = PIVOT_JS.read_text(encoding="utf-8")
    assert "⊞" not in src and "⊟" not in src
    assert 'result.open[r] ? "▾" : "▸"' in src
    # one press on the arrow toggles at once; a double-click must not toggle twice
    assert 'arrow.addEventListener("mousedown"' in src and "if (event.detail > 1) return;" in src
    assert "onCellDoubleClicked" in src
    assert "if (sub) row[`r${i}`] = i === sub - 1 ? label : \"\";" in src
    css = (PIVOT_JS.parents[1] / "css/hypersheet.css").read_text(encoding="utf-8")
    assert ".hs-twisty" in css


def test_first_view_text_dimensions_on_rows_months_on_columns():
    """Make a Model / Import sonrası ilk görünüm (9 Ara, kullanıcının seçimi): metin boyutları
    satırda az elemanlıdan çoğa, ay sütunda; tek ölçü Filters'ta görünür, gizli bir şey yok."""
    src = PIVOT_JS.read_text(encoding="utf-8")
    fn = re.search(r"function hsDefaultLayout\(model\) \{.*?\n}\n", src, re.S).group(0)
    assert ".sort((a, b) => a.count - b.count || a.index - b.index)" in fn
    assert 'lv.level === "Month"' in fn and "layout.columns.push(month.name)" in fn
    assert "d.count <= HS_DEFAULT_MAX_ROW_MEMBERS" in fn
    assert "layout.filterDims.push(measureDim);" in fn
    assert "const HS_DEFAULT_MAX_ROW_MEMBERS = 50;" in src


def test_logo_reloads_and_keeps_open_workbooks():
    """Logoya tıklayınca sayfa yenilenir; açık kitaplar (kaydedilmemiş değişiklikler dahil) ve
    Workbench, Market Data'ya gidip gelirken olduğu gibi saklanıp geri gelir."""
    src = PIVOT_JS.read_text(encoding="utf-8")
    assert 'const reload = () => hsStashAndGo(null);' in src
    assert "if (url) window.location.href = url; else window.location.reload();" in src
    html = (PIVOT_JS.parents[2] / "templates/index.html").read_text(encoding="utf-8")
    assert 'class="logo logo-reload" role="button"' in html
