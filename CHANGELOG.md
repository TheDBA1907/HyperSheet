# HyperSheet sürümleri

## v0.3 (30 Aralık 2026)

- Workbook: hücreye yazarken filtre ya da kitap değiştirince rakam kaybolmaz, yazıldığı hücreye kaydedilir.
- Workbook'ta Enter'a basmadan Workbench'e geçince rakam kaydedilir. Workbench'ten çıkarken de öyle.
- Workbench: Tab ile dolu bir hücreye geçip yazınca yeni rakam eskisinin yerine geçer.

Bilinen eksikler (v0.4'e kaldı):

- Workbook'ta hücreye yazarken Tab'a basmak sayfayı dondurabilir.
- Formül eklenirken yazılmakta olan rakam kaybolabilir ya da yarım kaydedilebilir.

## v0.2 (29 Aralık 2026)

- Workbook: bir rakam yazınca formüller ve toplamlar kendiliğinden güncellenir.
- Untangle Data: her formül taranır, benzer sayfalar karşılaştırılır, formüle elle eklenmiş rakam bulunur.
- Üç görünüm: Burgundy, Teal, Purple.
- Takvimde seçili dönem daha okunaklı.
- Sürüm numarası logonun yanında görünür.

Bilinen eksikler:

- Workbook'ta hücreye yazarken Tab'a basmak sayfayı dondurabilir.
- Formül eklenirken yazılmakta olan rakam kaybolabilir.
- İkisinin düzeltmesi ayrı bir branch'te (`fix-tab-freeze-lost-digit`), henüz bitmedi.
- Workbench'te Tab ile dolu bir hücreye geçip yazınca, yeni rakam eskisinin sonuna eklenir (612000 yerine 612000999). v0.1'de de var.
- Workbook'ta Enter'a basmadan Workbench'e geçilirse yazılan rakam kaydedilmez. v0.1'de de var.

## v0.1 (28 Aralık 2026)

- Untangle a messy CSV: dağınık CSV'yi soru sorarak temizler, temiz sayfayı ve raporunu Workbench'te açar.
- Workbench: birden çok sayfa.
- Workbench: 5000 satır sınırı kalktı; yapıştırırken satır ve rakam kaybolmaz.
