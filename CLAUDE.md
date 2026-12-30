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

Normal iş: tek agent yapar, testini yazar, tarayıcıda birkaç kez dener, sonunda tüm testleri bir kez çalıştırır. Ana oturum bunu kendisi yapabilir.

`tester` ve `reviewer` yalnızca iki durumda çalışır: Yuri isteyince ya da dışarıdaki insanlara sürüm vermeden önce. Aynı deneme en fazla 3-5 kez tekrarlanır. Bir hata iki denemede düzelmezse dur ve Yuri'ye sor.

Agent'lar bu konuşmayı görmez: görevi verirken hedefi, ilgili dosyaları, sınırı ve başarı ölçütünü yaz.

Yuri'ye özet: ne değişti, sayı öncesi/sonrası, bilinen eksik, ondan istenen tek karar.

## Komutlar (`backend` klasöründe)

- Testler: `python -m pytest -q`
- Tek dosyada Untangle: `python -m app.services.excel_xray dosya.xlsx`
- Ölçüm: `python tools/untangle_benchmark.py KLASOR`
- Tarayıcıda çalışan yeni Python dosyası `app/main.py` içindeki `BROWSER_CODE` listesine eklenir.
