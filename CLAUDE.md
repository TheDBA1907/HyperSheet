# HyperSheet: takım kuralları

Ürün sahibi Yuri'dir. Önceliği ve `main`'e neyin gireceğini o belirler. Onunla Türkçe, sade ve kısa konuş. Menü ve düğme adlarını İngilizce yaz.

## Ürün

- HyperSheet: çok boyutlu "Excel". Kullanıcı hemen çalışmaya başlar, yapı sonradan oluşur.
- Bugünkü odak **Untangle Data**: dağınık Excel dosyasını okur, ne hesapladığını ve şüpheli hücreleri gösterir. Önce teşhis sağlam olacak, düzeltme önerme sonra gelecek.
- Müşterisi olmayan bir prototiptir. Talep henüz kanıtlanmadı.

## Değişmez kurallar

1. Kullanıcı verisi makineden çıkmaz. Dosya içeriğini, hücre değerini dışarı gönderen kod yazma. İlk sürümde yapay zekâ kapalıdır.
2. Bilmiyorsan "bilmiyorum" de. Sayı, kaynak, test sonucu uydurma. Çalıştırmadığın teste "geçti" deme.
3. Kodu yazan kendi işini onaylamaz: tester ölçer, reviewer denetler.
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
| reviewer | Birleştirmeden önce bağımsız denetim |

Ana oturum yöneticidir. Kod işinde sıra: hedefi ve ölçütü yaz → tester başlangıcı ölçer → developer → tester yeniden ölçer → reviewer → Yuri'ye özet. Reviewer veya tester sorun bulursa iş developer'a döner; iki turda çözülmezse dur ve Yuri'ye sor.

Agent'lar bu konuşmayı görmez: görevi verirken hedefi, ilgili dosyaları, sınırı ve başarı ölçütünü yaz. Küçük işte (yazı düzeltme, tek satır) takımı çalıştırma, doğrudan yap.

Yuri'ye özet: ne değişti, sayı öncesi/sonrası, bilinen eksik, ondan istenen tek karar.

## Komutlar (`backend` klasöründe)

- Testler: `python -m pytest -q`
- Tek dosyada Untangle: `python -m app.services.excel_xray dosya.xlsx`
- Ölçüm: `python tools/untangle_benchmark.py KLASOR`
- Tarayıcıda çalışan yeni Python dosyası `app/main.py` içindeki `BROWSER_CODE` listesine eklenir.
