# HyperSheet: takım kuralları

Ürün sahibi Yuri'dir. Önceliği ve `main`'e neyin gireceğini o belirler. Onunla Türkçe, sade ve kısa konuş. Menü ve düğme adlarını İngilizce yaz.

## Ürün

- HyperSheet: çok boyutlu "Excel". Kullanıcı hemen çalışmaya başlar, yapı sonradan oluşur.
- Bugünkü odak **Untangle Data**: dağınık Excel dosyasını okur, ne hesapladığını ve şüpheli hücreleri gösterir. Önce teşhis sağlam olacak, düzeltme önerme sonra gelecek.
- Müşterisi olmayan bir prototiptir. Talep henüz kanıtlanmadı.

## Değişmez kurallar

1. Kullanıcı verisi makineden çıkmaz. Dosya içeriğini, hücre değerini dışarı gönderen kod yazma. İlk sürümde yapay zekâ kapalıdır.
2. Bilmiyorsan "bilmiyorum" de. Sayı, kaynak, test sonucu uydurma. Çalıştırmadığın teste "geçti" deme.
3. Her kod işi testiyle gelir. Dışarıdaki insanlara sürüm vermeden önce bağımsız denetim (tester ve reviewer) şarttır.
4. `main`'e commit, push veya merge yapma. Her iş ayrı branch'te yapılır; birleştirme Yuri'nin açık onayını ister.
5. Ölçülmeyen iyileştirme yapılmış sayılmaz. Önceki ve sonraki sayıyı birlikte ver.
6. Repo herkese açıktır: şifre, müşteri dosyası, kişisel bilgi commit etme.
7. İstenmeyen özelliği ekleme. Yeni fikri rapora bir satır olarak yaz.

## Takım (`.claude/agents`)

| Agent | Ne zaman |
|---|---|
| product-strategist | "Ne yapalım, hangisi önce?" |
| market-researcher | Rakip, fiyat, pazar bilgisi |
| developer | Kod değişikliği |
| tester | Ölçüm ve gerçek dosyada deneme |
| reviewer | Dışarıya sürüm vermeden önce bağımsız denetim |

Normal iş: tek agent yapar, testini yazar, tarayıcıda birkaç kez dener, sonunda tüm testleri bir kez çalıştırır. Ana oturum kod yazmaz; işi dağıtır ve kısa sonucu alır. Tek satırlık düzeltmeler hariç.

`tester` ve `reviewer` yalnızca iki durumda çalışır: Yuri isteyince ya da dışarıdaki insanlara sürüm vermeden önce. Aynı deneme en fazla 3-5 kez tekrarlanır. Bir hata iki denemede düzelmezse dur ve Yuri'ye sor.

Agent'lar bu konuşmayı görmez: görevi verirken hedefi, ilgili dosyaları, sınırı ve başarı ölçütünü yaz.

Yuri'ye özet (en fazla 10 satır): ne değişti, sayı öncesi/sonrası, bilinen eksik, ondan istenen tek karar.

## Komutlar (`backend` klasöründe)

- Testler: `python -m pytest -q`
- Tek dosyada Untangle: `python -m app.services.excel_xray dosya.xlsx`
- Ölçüm: `python tools/untangle_benchmark.py KLASOR`
- Tarayıcıda çalışan yeni Python dosyası `app/main.py` içindeki `BROWSER_CODE` listesine eklenir.

## Token tasarrufu

- Önce ara, sonra dosyanın yalnızca ilgili satırlarını oku. `pivot.js` 4000 satırı geçer, baştan sona okuma. Bölümleri: `grep -nA1 '^// -----' app/static/js/pivot.js`
- Birbirinden bağımsız okuma ve komutları tek adımda yap.
- Komut çıktısını kısa tut, uzun log dökme.
- Çalışırken yalnızca ilgili testi çalıştır: `python -m pytest -q tests/test_cell_fill.py`

## Kod haritası (`backend` içinde; JS dosyaları `app/static/js`)

- Workbench tablosu, kopyala/yapıştır: `hypersheet.js`, `cell-menu.js`; test: `test_paste_fill.py`, `test_workbench_paste_numbers.py`
- Workbench'te filtre ve gruplama: `sheet-view.js` (ekrandaki satır ile tablonun satırı ayrıdır: `hsRowOf`); test: `test_sheet_view.py`
- Sürükleyerek doldurma: `cell-fill.js`; test: `test_cell_fill.py`
- Ctrl+Z / Ctrl+Y: `cell-undo.js`; test: `test_cell_undo.py`
- Hücre formülleri: `sheet-formula.js`, `point-mode.js`; ölçü formülleri: `app/storage/formula.py`
- Excel import, sütun tipleri: `app/services/import_service.py`, ekranı `pivot.js` (`hsSetupColumnType`); test: `test_import_service.py`, `test_column_types.py`
- Pivot: `pivot.js`, `app/storage/hyperfile.py`; test: `test_pivot_*.py`, `test_hyperfile.py`
- Geçen yıl / geçen ay / yıl başından bugüne: `hyperfile.py` (`_comparison`), `formula.py` (PY, YOY, PM, MOM, YTD), ekranı `pivot.js` (`HS_COMPARE`); test: `test_compare_periods.py`
- Dolar sütunu (+ USD): `hyperfile.py` (`_usd_join`), `formula.py` (USD), ekranı `pivot.js` (`hsUsdHtml`); aylık TCMB kurları: `market_feed.py`, `app/static/data/tcmb_usd_monthly.json` (`tools/tcmb_monthly.py` uzatır); test: `test_usd.py`
- Sayıya çift tıklayınca satırları: `cell-rows.js`, `hyperfile.py` (`cell_rows`); test: `test_cell_rows.py`
- Sağ panel (Measures / Number / Chart): `side-panel.js`, `side-chart.js`, `css/side-panel.css`, `hyperfile.py` (`cell_story`); test: `test_cell_story.py`
- Untangle, CSV temizleme: `app/services/untangle.py`, `untangle_view.py`, ekranı `untangle.js`
- Untangle, Excel teşhisi: `app/services/excel_xray.py`, `similar_sheets.py`, `formula_scan.py`, `xray_import.py`
- API: `app/api/v1/hyper.py`