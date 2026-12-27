# HyperSheet piyasa araştırması

Tarih: 2026-12-27

**Kaynaklar hakkında, önce bunu okuyun.** İlk sürüm yalnızca arama özetlerine dayanıyordu. Aynı gün yapılan ikinci turda kaynakların çoğu açılıp okundu ve rapor buna göre düzeltildi.

- **✓**: sayfa açıldı ve buradaki bilgi sayfada görüldü. Kaynağın kendisinin doğru söylediği anlamına gelmez.
- **✓ olmayan bağlantı**: sayfa açılamadı ya da denenmedi; bilgi yalnızca arama özetinden. Karar vermeden önce doğrulayın. Neyin değiştiği bölüm 7'de.
- **[OLGU]**: kaynakta öyle aktarılan bilgi. **[KULLANICI YORUMU]**: bir kullanıcının görüşü. **[TAHMİN]**: benim yorumum.
- **Eşleşme belirsiz**: arama özeti birden çok sayfayı birleştirmiş; bilginin hangi sayfadan geldiği kesin değil. En olası sayfayı verdim.
- Kullanıcı yorumları Türkçeye özetlenerek aktarıldı; birebir alıntı değildir. Teşvikli olduğu görülen yorumlar belirtildi.
- Mevzuat bölümleri hukuki görüş değildir.

## 1. Özet

**Öneri: yön değiştir.**

"Bankalar için çok boyutlu Excel" bu haliyle zayıf bir başlangıç. Motoru koruyun, giriş noktasını ve ilk müşteriyi değiştirin.

- **Fikir yeni değil, talep dar kalmış.** Improv 1991'de çıktı, 1996'da kapandı. Mirasçısı Quantrix hâlâ satılıyor, masaüstünde çalışıyor. Avrupa iş ortağının fiyatı kullanıcı başına yılda 2.730 dolar. Yani "çok boyutlu ve yerel" tek başına fark yaratmıyor (bölüm 6.1 ve 6.7).
- **Banka yanlış ilk müşteri.** Satın alma uzun sürer. Ayrıca Avrupa'da denetçi, büyük bankaların son kullanıcı uygulamalarını veri kalitesi yönetimine katmasını ve önemli elle yapılan işleri belgelemesini bekliyor. İz bırakmayan yeni bir yerel dosya türü bu beklentiye ters düşer (6.6).
- **"Veri dışarı çıkmaz" iyi bir kapı açıcı, yeterli bir satın alma nedeni değil.** Excel dosyası da yerelde durabilir.
- **"Excel röntgeni" iyi bir kapı açıcı, ama tek başına ürün değil.** XCubes benzer bir taramayı ücretsiz veriyor ve dosyanın tarayıcıdan çıkmadığını söylüyor (6.1). Sizde kalan fark: her ay için ayrı sayfa tutan dosyayı kendiliğinden tek modele çevirmek ve modeli de yerelde tutmak. XCubes modeli bulutta tutuyor.

**Yeni yön [TAHMİN]:** "Dağınık Excel dosyanı kendi bilgisayarında düzenli bir modele çevir; veri hiç dışarı çıkmasın." Hata taraması ücretsiz giriş, para kazandıran kısım dönüşüm ve sonrası. İlk müşteri çok şirketli holding ve orta-büyük grupların bütçe/raporlama ekibi. Banka, referans ve güvenlik belgelerinden sonra.

Bu yön ilk sürümdekinden **daha zayıf**: ayırt edici sandığımız parçanın ücretsiz rakibi var, kalan fark dar. Bölüm 4'teki testler olumsuz çıkarsa öneri **bırak** olur.

## 2. Rakip karşılaştırma tablosu

Tablodaki tüm web kaynakları: erişim 2026-12-27; ✓ olmayanlar yalnızca arama özeti. "Tarih yok", yayın tarihinin özette görünmediği anlamına gelir. Güçlü ve zayıf yanlar bölüm 6.1 ve 6.2'deki yorumlardan çıkardığım **[TAHMİN]** değerlendirmeleridir; diğer sütunlar, aksi yazılmadıkça **[OLGU]**.

| Ürün | Satılıyor mu? | Hedef | Fiyat | Güçlü | Zayıf | Veri nerede |
|---|---|---|---|---|---|---|
| **Excel + Power Pivot** | Evet | Herkes | Microsoft 365 Apps: 14 $/kullanıcı/ay ([Microsoft](https://www.microsoft.com/en-us/licensing/news/2026-m365-packaging-pricing-updates) ✓, 1 Temmuz 2026 listesi) | Herkes biliyor, zaten ödenmiş | Sürüm kontrolü, hata bulma; Power Pivot Mac'te yok | Yerel dosya veya Microsoft bulutu |
| **Quantrix** | Evet; satıcı blogu 4 Aralık 2026 tarihli ([Quantrix](https://quantrix.com/2026/12/04/the-best-alternative-to-traditional-spreadsheets-for-complex-financial-modeling) ✓) | Finansal modelciler | Masaüstü 2.730 $/kullanıcı/yıl ([Avrupa iş ortağı](https://www.smartmodelingsolutions.com/quantrix-modeler-qloud/) ✓, Mart 2026) | Olgun, çok boyutlu, masaüstü | Öğrenmesi zor, belge az, pahalı | Masaüstü; Qloud seçeneği bulut |
| **Anaplan** | Evet | Büyük kurum | Liste fiyatı yok; Vendr medyanı yaklaşık 114.609 $/yıl ([CFO Shortlist](https://www.cfoshortlist.com/reports/anaplan-pricing) ✓, 24 Eylül 2026) | Ölçek, ortak çalışma | Maliyet, hız, uzman ihtiyacı | Bulut |
| **Pigment** | Evet | Orta-büyük kurum | Liste fiyatı yok; Vendr medyanı 74.000 $/yıl, ilk yıl toplamı tahmini 300.000–600.000 $ ([CFO Shortlist](https://www.cfoshortlist.com/reports/pigment-pricing) ✓, [ERP Research](https://www.erpresearch.com/erp-add-ons/fpa-planning/pigment/pricing) ✓; 2026) | Esnek modelleme | Öğrenme, büyük veride hız | Bulut; bir dizin "AB'de barındırma" diyor ([European Stack](https://europeanstack.com/software/pigment), tarih yok) |
| **Jedox** | Evet | Orta-büyük şirket | Teklifle; dizinlerde 160 $/kullanıcı/ay başlangıç ([Capterra](https://www.capterra.com/p/130198/Jedox-Budgeting/) ✓, 2026) | Excel eklentisi, çok boyutlu | Kurulum ve iş ortağı ihtiyacı | Azure bulutu veya kurum içi ([ERP Research](https://www.erpresearch.com/erp-add-ons/fpa-planning/jedox) ✓, Ağustos 2026) |
| **Vena** | Evet | Excel kullanan orta-büyük finans | Medyan yaklaşık 34.000 $/yıl ([Concourse](https://www.concourse.ai/insights/vena-pricing) ✓, 2026) | Excel arayüzü | Kurulum süresi, öğrenme | Azure'da çok kiracılı bulut ([Tech Vendor Index](https://techvendorindex.com/compare/adaptive-vs-vena/), 2026) |
| **Datarails** | Evet; Ocak 2026'da 70 M$ yatırım ([SiliconANGLE](https://siliconangle.com/2026/01/21/datarails-raises-70m-inject-ai-smarts-excel-based-finance/), 21 Ocak 2026) | Excel kullanan orta boy finans | Yaklaşık 24.000 $/yıldan başlıyor ([Coefficient](https://coefficient.io/datarails-pricing), 2026, rakip satıcı, eşleşme belirsiz) | Excel'de kalıyor | Eklenti yavaşlığı, kurulum | Bilmiyorum; barındırma yerini doğrulayamadım |
| **IBM Planning Analytics (TM1)** | Evet | Büyük kurum, banka | Kurum içi teklifle; liste tahmini 8.000–12.000 $/profesyonel kullanıcı ([VendorBenchmark](https://vendorbenchmark.com/vendors/ibm-planning-analytics-tm1-pricing) ✓, 2026) | Güçlü motor, kurum içi kurulum | Maliyet, uzmanlık | Bulut veya kurum içi |
| **CubeWeaver** | Dizinlerde listeli; aktif satışı doğrulanmadı | Küçük-orta ekip | 30 €/kullanıcı/ay başlangıç ([Capterra](https://www.capterra.com/p/205848/CubeWeaver/) ✓, 2026) | Çok boyutlu, ucuz | Küçük oyuncu | Bulut ve kurum içi ([SourceForge](https://sourceforge.net/software/product/CubeWeaver/), 2025, eşleşme belirsiz) |
| **XCubes** | Çevrimiçi, ücretsiz başlanabiliyor; gizlilik sayfasında "kuruluş aşamasında" bir Fransız şirketi ([XCubes gizlilik politikası](https://www.xcubes.net/privacy) ✓, 24 Aralık 2026) | Finans ekipleri | Ücretli fiyat görmedim | En yakın rakip: çok boyutlu model, yapay zekâ, senaryo, sürüm karşılaştırma, ücretsiz Excel taraması ([XCubes](https://www.xcubes.net/) ✓, tarih yok, satıcı beyanı) | Çok yeni; model bulutta | Azure, Hollanda; yapay zekâ istekleri ABD'ye gidiyor ([XCubes gizlilik politikası](https://www.xcubes.net/privacy) ✓). Excel taraması tarayıcıda, dosya yüklenmiyor ([XCubes Excel Health Check](https://www.xcubes.net/excel-health-check) ✓, satıcı beyanı) |
| **PerfectXL** | Evet | Excel denetimi yapanlar | 6–9 $/kullanıcı/ay başlangıç ([Capterra](https://www.capterra.com/p/254851/PerfectXL-Explore/) ✓, [Software Advice](https://www.softwareadvice.com/product/504936-PerfectXL-Explore/); 2026) | Dosya haritası ve risk kontrolü | Modelleme yapmıyor | Çelişkili: bir dizin bulut, biri Excel eklentisi diyor |
| **ClusterSeven, Apparity, CIMCON** | Evet | Banka risk ve denetim | Bilmiyorum | Banka tablolarını envanterler ve izler | Tablonun kendisini iyileştirmez | ClusterSeven bulut veya kurum içi ([Mitratech](https://mitratech.com/resource-hub/blog/top-8-model-risk-management-mrm-software-solutions-for-2026/), 2026, satıcı beyanı) |

## 3. En önemli 5 fırsat ve 5 risk

Bu bölümdeki değerlendirmeler **[TAHMİN]**; dayanakları parantezdeki bölümlerde.

### Fırsatlar

1. **Dağınık Excel'den modele otomatik geçiş.** Kod, her ay için ayrı sayfa tutan dosyayı tek modele çeviriyor (6.3). XCubes'ün taraması bu tür dosyalara "önce yeniden düzenlenmeli" notu veriyor (6.1). Bu fark gerçek dosyalarda sınanmadı.
2. **Excel'in kalıcılığı.** Planlama aracı alan şirketler bile Excel'i bırakmıyor (6.2). Excel'i tamamlayan ürünün pazarı, onun yerine geçmeye çalışandan geniş.
3. **Fiyat boşluğu.** Ucuz denetim araçları ile yılda on binlerce dolarlık planlama platformları arasında yer var. Quantrix bu aralıkta, ama öğrenmesi zor bulunuyor (6.1, 6.2).
4. **Bulutsuz çalışma.** Vena ve XCubes bulutta çalışıyor. Buluta dosya yükleyemeyen ekipler için gerçek bir seçenek olabilir.
5. **Türkçe ve yerel biçimler.** Kod Türkçe ay adlarını, Türkçe sayı biçimini ve TCMB kurlarını tanıyor (6.3). Bu, Türkiye'de küçük ama gerçek bir üstünlük.

### Riskler

1. **"İyi fikir ama Excel yeter."** Improv bunu yaşadı, Quantrix niş kaldı (6.7).
2. **Bankada yapısal çatışma.** Avrupa'da denetçi son kullanıcı uygulamalarının dökümünü ve denetimini bekliyor; ürün ise merkezden görünmeyen yerel dosya üretiyor (6.6).
3. **Röntgen şimdiden sıradan.** XCubes benzerini ücretsiz veriyor (6.1); Excel içindeki yapay zekâ araçları da formül açıklama ve hata izleme yapıyor (6.7).
4. **İsim ve dosya uzantısı çakışması.** Hypersheet adı kullanımda, `.hyper` uzantısı Tableau'nun (6.6).
5. **Küçük satıcı riski.** Müşteri ve referans yok, güvenlik belgesi görmedim. Kurumsal alıcı "yarın kapanırsanız dosyam ne olur?" diye sorar. Rows 2026'da satın alındıktan sonra kapatıldı (6.7).

## 4. Kod yazmadan önce doğrulanacak 3 varsayım

Eşik sayıları benim önerimdir **[TAHMİN]**; bilimsel örneklem değildir.

### Varsayım 1: Ekipler, başkasının karmaşık Excel dosyasını çözmek için sık ve pahalı zaman harcıyor

- **Test:** 15 finans/raporlama çalışanıyla görüşün. Son üç ayda yaşanan somut bir olayı, harcanan saati ve sonucunu sorun.
- **Fikri çürüten sonuç:** 15 kişiden 5'inden azı son üç ayda en az yarım gün kaybettiren bir olay anlatabiliyorsa.

### Varsayım 2: Dönüşüm gerçek dosyalarda çalışıyor ve ücretsiz araçtan belirgin biçimde iyi

- **Test:** Mevcut sürümü 10 ekibin gerçek dosyasında, onların bilgisayarında çalıştırın. Dosyayı almayın. Aynı dosyayı, sahibi kabul ederse, XCubes'ün ücretsiz taramasında da deneyin. Hangi bulgunun yeni olduğunu ve oluşan modelin doğru sonuç verip vermediğini dosya sahibi işaretlesin.
- **Fikri çürüten sonuç:** 10 dosyanın 6'sından azında kullanıcının bilmediği ve düzeltmeye değer bulduğu bir sorun çıkıyorsa ya da yanlış alarm güveni bozuyorsa. Ayrıca 10 dosyanın 5'inden azı elle düzeltme olmadan doğru modele dönüşüyorsa.

### Varsayım 3: Birisi bunun için para öder ve BT kurulumuna izin verir

- **Test:** Olumlu tepki veren 10 ekibe ücretli, süreli bir pilot önerin. Aynı anda BT'ye "bunu kurmak için ne gerekir?" diye sorun ve listeyi yazılı alın.
- **Fikri çürüten sonuç:** 10 ekipten en az 2'si ücretli pilota başlamıyorsa ya da BT'lerin çoğu yerel kurulumu ilke olarak reddediyorsa. "Çok beğendik" sözü olumlu sonuç sayılmaz.

## 5. Potansiyel kullanıcılara sorulacak 10 görüşme sorusu

1. En son hazırladığınız bütçe veya yönetim raporunu baştan sona anlatır mısınız? Hangi dosyaları açtınız?
2. En son başka birinden devraldığınız Excel dosyasını anlamak için ne yaptınız, ne kadar sürdü?
3. Son bir yılda bir tabloda sonradan fark edilen hata oldu mu? Nasıl bulundu, ne sonuç doğurdu?
4. Yeni bir şirket, ürün ya da senaryo eklemeniz gereken son seferde dosyada neleri değiştirdiniz?
5. Aynı dosya üzerinde en son kaç kişi çalıştı? Sürümleri nasıl birleştirdiniz?
6. Power Pivot, planlama yazılımı ya da başka bir aracı en son ne zaman denediniz? Neden devam ettiniz ya da bıraktınız?
7. Rakamlar hangi sistemlerden geliyor? Geçen ay bunları dosyaya nasıl taşıdınız?
8. Denetçi ya da yöneticiniz en son bir rakamın kaynağını sorduğunda nasıl gösterdiniz?
9. Ekibinize en son hangi yazılım alındı? Kim istedi, kim onayladı, ne kadar sürdü, hangi bütçeden ödendi?
10. BT ya da bilgi güvenliği en son hangi aracı geri çevirdi? Gerekçe neydi, yerine ne yaptınız?

## 6. Ayrıntılı bulgular

### 6.1 Rakipler

#### Excel ve Power Pivot

- **[OLGU]** Microsoft 365 Apps (büyük kurum) listesi 1 Temmuz 2026'da 12 dolardan 14 dolara çıktı ([Microsoft](https://www.microsoft.com/en-us/licensing/news/2026-m365-packaging-pricing-updates) ✓, 2026; erişim: 2026-12-27, sayfa okundu).
- **[OLGU]** Power Pivot, Mac için Excel'de yok ([SilverPC](https://blog.silverpc.hu/2025/10/22/exploring-the-mac-version-of-excel-why-is-there-no-option-for-power-pivot-and-load-to/), 22 Ekim 2025; erişim: 2026-12-27, yalnızca arama özeti).
- Power Pivot'un hangi Microsoft 365 planlarında tam olarak bulunduğunu **bilmiyorum**; Microsoft destek sayfasının özetleri çelişkiliydi.
- **[TAHMİN]** Asıl rakip budur. Müşteri için ek maliyeti sıfıra yakın, çünkü lisans zaten alınmış.

#### Quantrix

- **[OLGU]** Improv kavramlarına dayanan, Windows ve macOS'ta çalışan çok boyutlu bir modelleme aracı olarak tanımlanıyor ([Wikipedia](https://en.wikipedia.org/wiki/List_of_spreadsheet_software) ✓, yayın tarihi yok; erişim: 2026-12-27, sayfa okundu).
- **[OLGU]** Şirket 2002'de kurulduğunu, 2010'da IDBS tarafından alındığını söylüyor; IDBS bugün Danaher grubunda ([Quantrix](https://quantrix.com/about/our-story/) ✓, yayın tarihi yok, satıcı beyanı; erişim: 2026-12-27, sayfa okundu).
- **[OLGU]** Avrupa iş ortağının sayfasında masaüstü fiyatı Mart 2026 itibarıyla 2.730 dolar/kullanıcı/yıl; Qloud fiyatı teklifle ([Smart Modeling Solutions](https://www.smartmodelingsolutions.com/quantrix-modeler-qloud/) ✓, Mart 2026; erişim: 2026-12-27, sayfa okundu).
- **[OLGU]** Başka dizinler farklı yazıyor: tek seferlik 1.549 dolar ([Capterra](https://www.capterra.com/p/122279/Quantrix-Modeler/) ✓, 2026; erişim: 2026-12-27, sayfa okundu) ve yıllık 2.450 dolar ([GoodFirms](https://www.goodfirms.co/software/quantrix-modeler), 2026; erişim: 2026-12-27, yalnızca arama özeti). Quantrix'in kendi fiyat adresi yalnızca iletişim bilgisi gösteriyor ([Quantrix](https://quantrix.com/pricing/) ✓, yayın tarihi yok; erişim: 2026-12-27, sayfa okundu). En güvenilir rakam iş ortağının tarihli fiyatı.
- **[TAHMİN]** En öğretici rakip bu. Sizin tezinizin çoğunu yıllardır satıyor. Quantrix'i satın alıp bırakmış kişilerle konuşmak, yeni özellik yazmaktan değerlidir.

#### Bulut planlama platformları: Anaplan, Pigment, Jedox, Vena, Datarails

- **[OLGU]** Anaplan fiyat yayımlamıyor. Vendr verisine göre 67 alımın medyanı yılda 114.609 dolar; danışman tahmini, kurulumla birlikte ilk yıl için 500.000 dolar ve üzeri ([CFO Shortlist](https://www.cfoshortlist.com/reports/anaplan-pricing) ✓, 24 Eylül 2026; erişim: 2026-12-27, sayfa okundu).
- **[OLGU]** Pigment tahminleri çok dağınık: girişte 30.000–50.000 dolar, Vendr'de 117 alımın medyanı 74.000 dolar ([CFO Shortlist](https://www.cfoshortlist.com/reports/pigment-pricing) ✓, 24 Eylül 2026; erişim: 2026-12-27, sayfa okundu), ilk yıl toplamı 300.000–600.000 dolar ([ERP Research](https://www.erpresearch.com/erp-add-ons/fpa-planning/pigment/pricing) ✓, 2026; erişim: 2026-12-27, sayfa okundu).
- **[OLGU]** Vena için de çelişki var: Vendr medyanı yılda yaklaşık 34.000 dolar, yalnızca lisans ([Concourse](https://www.concourse.ai/insights/vena-pricing) ✓, 27 Ekim 2026; erişim: 2026-12-27, sayfa okundu), kullanıcı başına ayda yaklaşık 450 dolar, ilk yıl toplamı 75.000–250.000 dolar ([ERP Research](https://www.erpresearch.com/erp-add-ons/fpa-planning/vena-solutions/pricing) ✓, 2026; erişim: 2026-12-27, sayfa okundu).
- **[OLGU]** Datarails için Capterra fiyat göstermiyor, teklif istiyor ([Capterra](https://www.capterra.com/p/177451/DataRails/pricing/) ✓, 2026; erişim: 2026-12-27, sayfa okundu).
- **[OLGU]** Jedox hem Azure bulutunda hem kurum içinde sunuluyor; kullanıcı başına resmî fiyat yayımlanmıyor ([ERP Research](https://www.erpresearch.com/erp-add-ons/fpa-planning/jedox) ✓, Ağustos 2026; erişim: 2026-12-27, sayfa okundu).
- **[TAHMİN]** Bunlar çok kişili süreç satıyor: onay, yetki, veri entegrasyonu. HyperSheet tek kişilik dosya. Bu platformlarla doğrudan yarışamazsınız.

#### Küçük ve doğrudan benzerler

- **[OLGU]** XCubes finans ekipleri için yapay zekâlı, çok boyutlu bir tablo. Hiyerarşi, senaryo, sürüm karşılaştırma, Excel eklentisi, rol ve onay akışı sunduğunu söylüyor ([XCubes](https://www.xcubes.net/) ✓, [belgeler](https://www.xcubes.net/docs) ✓, yayın tarihi yok, satıcı beyanı; erişim: 2026-12-27, sayfa okundu).
- **[OLGU]** XCubes'ün ücretsiz Excel taraması; üzerine elle rakam yazılmış formülleri, kalıba uymayan hücreleri, gömülü oranları, kırık bağlantıları ve döngüleri hücre adresiyle listeliyor. Dosyanın tarayıcıdan çıkmadığını belirtiyor. Ayrıca dosyanın çok boyutlu modele uygunluğuna A–E notu veriyor; her ay için ayrı sekme tutan dosyalar C, yani "önce yeniden düzenlenmeli" ([XCubes Excel Health Check](https://www.xcubes.net/excel-health-check) ✓, yayın tarihi yok, satıcı beyanı; erişim: 2026-12-27, sayfa okundu). Aracı denemedim.
- **[OLGU]** XCubes modelleri Azure'da, Hollanda'da duruyor; yapay zekâ istekleri ABD'deki sağlayıcıya gidiyor. Şirket "kuruluş aşamasında" görünüyor ([XCubes gizlilik politikası](https://www.xcubes.net/privacy) ✓, 24 Aralık 2026; erişim: 2026-12-27, sayfa okundu).
- **[TAHMİN]** XCubes, HyperSheet'e en yakın ve özellikçe önde olan rakip. Ona karşı elinizdeki savunulabilir fark yalnızca ikisi: modelin de yerelde kalması ve dağınık dosyayı otomatik dönüştürme.
- **[OLGU]** Excel Risk Check adlı ikinci bir ücretsiz tarama aracı arama sonuçlarında görünüyor, ama ana sayfası artık bir "/lander" adresine yönleniyor ([Excel Risk Check](https://excelriskcheck.com/) ✓, yayın tarihi yok; erişim: 2026-12-27, sayfa okundu). **[TAHMİN]** Kapanmış olabilir.
- **[OLGU]** OM Core, 2026 ortasında tanıtılan açık kaynak bir çok boyutlu modelleme motoru; gönderi 14 puan almış ([Hacker News](https://news.ycombinator.com/item?id=48733642) ✓, yaklaşık 5 ay önce; erişim: 2026-12-27, sayfa okundu).
- **[OLGU]** Egeria 2018'de "herkes için çok boyutlu tablo" diye tanıtıldı ve 113 puan aldı ([Hacker News](https://news.ycombinator.com/item?id=18656746) ✓, 11 Aralık 2018; erişim: 2026-12-27, sayfa okundu). Bugün satılıp satılmadığını **bilmiyorum**.
- **[TAHMİN]** Bu fikir düzenli olarak yeniden deneniyor. Baktığım örneklerin hiçbirinin geniş kitleye ulaştığına dair kanıt görmedim.

#### Türkiye

- **[OLGU]** XPlan yerli bir bütçe planlama platformu; Excel ile başlanabildiğini ve holdinglere kadar ölçeklendiğini söylüyor, fiyatı teklifle ([XPlan](https://xplan.com.tr/), yayın tarihi yok, satıcı beyanı; erişim: 2026-12-27, yalnızca arama özeti).
- **[OLGU]** 1C:Perform holdingler için bir performans yönetimi çözümü olarak tanıtılıyor ([BThaber](https://bthaber.com/haberler/holding-sirketlerinde-butceleme-cpm-yazilimi-ne-zaman-ve-nicin-gereklidir), yayın tarihi özette yok, tanıtım içeriği olabilir, eşleşme belirsiz; erişim: 2026-12-27, yalnızca arama özeti).
- Türk bankalarının hangi planlama ürününü kullandığını **bilmiyorum**; iki aramada referans bulamadım.

### 6.2 Kullanıcı şikâyetleri

#### Excel

- **[KULLANICI YORUMU]** Finansal model kuran ve başkalarının modelini denetleyen biri, asıl riskin Excel'in kullanıcının niyetini bilmemesi olduğunu yazıyor; Excel'in üstünde finans kavramlarını anlayan bir katman istiyor ([Hacker News](https://news.ycombinator.com/item?id=7803830) ✓, 27 Mayıs 2014; erişim: 2026-12-27, sayfa okundu). HyperSheet tezine en yakın yorum bu, ama tek ve eski.
- **[KULLANICI YORUMU]** Başka bir tartışmada Excel dosyalarının sürüm kontrolü, geri alma, denetim ve kalite kontrolünden yoksun özel yazılımlar olduğu; tek kişinin anladığı bir dosyanın 3–4 sürümünün dolaştığı anlatılıyor ([Hacker News](https://news.ycombinator.com/item?id=45725940) ✓, 27 Ekim 2025; erişim: 2026-12-27, sayfa okundu).
- **[KULLANICI YORUMU]** 2017 tarihli bir yorum, tabloya yanlışlıkla sabit GBPUSD kuru yazılması yüzünden bir işin değerinin 100 yerine 80 milyon dolar çıktığını anlatıyor; örnek kurgusal olabilir ([Hacker News](https://news.ycombinator.com/item?id=15819998) ✓, Kasım 2017; erişim: 2026-12-27, sayfa okundu).
- **[KULLANICI YORUMU]** Ekşi Sözlük'te bir kullanıcı işinin neredeyse tamamının raporlama, dolayısıyla Excel olduğunu yazıyor ([Ekşi Sözlük](https://eksisozluk.com/ileri-derecede-excel-bilmek--5493429?p=6), tarih özette yok; erişim: 2026-12-27, yalnızca arama özeti). Türkçe şikâyet kanıtı zayıf; bunu görüşmelerle tamamlayın.
- **[OLGU]** Panko'nun derlemesinde denetlenen 367 tablonun %24'ünde hata bulundu; yöntemi daha iyi olan yeni denetimlerde oran en az %86 ([Panko](http://panko.shidler.hawaii.edu/SSR/Mypapers/EUSPRIG_2000.htm), 2000; erişim: 2026-12-27, yalnızca arama özeti). Sayfa açılamadı, ikinci aramada da bu rakamlar doğrulanmadı; **kullanmayın**.

#### Power Pivot

- **[KULLANICI YORUMU]** Forumlarda çökme, donma ve büyük modelde takılan yenileme anlatılıyor ([TechNet](https://social.technet.microsoft.com/Forums/lync/en-US/6573fbb5-ebd7-43a4-931c-b04a85e05918/solved-data-model-causes-freeze-power-pivot-causes-crash-in-excel-2013?forum=excel), 2015; [MrExcel](https://www.mrexcel.com/board/threads/power-pivot-refresh-all-in-data-model-very-slow-and-stuck-after-success.1067604/), tarih özette yok; erişim: 2026-12-27, yalnızca arama özeti). Tekil örnekler; ne kadar yaygın olduğunu göstermez.

#### Rakipler

- **Quantrix [KULLANICI YORUMU]:** Biraz öğrenme süresi var, belge az (Ocak 2018, hediye kartı karşılığı yazılmış); arayüz karmaşık, başka sistemlere bağlamak zor (Haziran 2024, teşviksiz) ([Capterra](https://www.capterra.com/p/122279/Quantrix-Modeler/) ✓; erişim: 2026-12-27, sayfa okundu). Aynı kullanıcılar ürünü genel olarak beğeniyor. TrustRadius'ta öğrenmenin çok dik olduğu yazıyor ([TrustRadius](https://www.trustradius.com/products/quantrix-modeler/reviews), tarih özette yok; erişim: 2026-12-27, yalnızca arama özeti).
- **Anaplan [KULLANICI YORUMU]:** Reddit derlemesinde maliyet, yavaş sorgu ve zor alışma öne çıkıyor. Derlemeyi rakibi Datarails yapmış, taraflıdır ([Datarails](https://www.datarails.com/blog/fpa-software-reddit-reviews/) ✓, tarih görünmüyor; erişim: 2026-12-27, sayfa okundu).
- **Pigment [KULLANICI YORUMU]:** Dik öğrenme ve büyük veride yavaşlık ([G2](https://www.g2.com/compare/jedox-vs-pigment-2024-01-19), Aralık 2026 sayfası; erişim: 2026-12-27, yalnızca arama özeti).
- **Jedox [KULLANICI YORUMU]:** Esnek, ama güçlü bir BT ortağı istiyor ([G2](https://www.g2.com/compare/jedox-vs-vena), tarih özette yok, eşleşme belirsiz; erişim: 2026-12-27, yalnızca arama özeti).
- **Vena [KULLANICI YORUMU]:** Kurulum söylenenin iki katı sürebiliyor. Aktaran rakibi Datarails, taraflıdır ([Datarails](https://datarails.com/vena-reviews-pros-and-cons-pricing-competitors) ✓, 23 Eylül 2026; erişim: 2026-12-27, sayfa okundu).
- **Datarails [KULLANICI YORUMU]:** Büyük modellerde yenileme yavaş; bir kullanıcı 10 dakika bekleyip boş ya da sıfır sonuç aldığını yazıyor. Sayfadaki yorumların bir kısmı satıcı daveti ve hediye kartıyla yazılmış ([Capterra](https://www.capterra.com/p/177451/DataRails/) ✓, 2026; erişim: 2026-12-27, sayfa okundu).

#### Excel neden bırakılmıyor?

- **[OLGU]** BARC'ın 804 planlama yazılımı kullanıcısıyla yaptığı ankette şirketlerin %84'ü özel yazılım kullanıyor, %67'si yine de Excel ile çalışıyor ([Mittelstand Cafe, Lucanet bülteni](https://www.mittelstandcafe.de/lucanet-erzielt-spitzenplatzierungen-im-barc-planning-survey-26-2266469.html) ✓, 11 Ağustos 2026, satıcı aktarımı; erişim: 2026-12-27, sayfa okundu).
- **[OLGU]** FP&A Trends 2026 anketinde tablolar %46 ile en yaygın planlama aracı ([FP&A Trends / OneStream](https://fpa-trends.com/sites/default/files/docs/FPA-Trends-Survey-2026-OneStream.pdf) ✓, 2026, satıcı destekli; erişim: 2026-12-27, sayfa okundu).
- **[TAHMİN]** Kullanıcı Excel'den şikâyet ediyor ama ondan ayrılmıyor. "Excel'in yerine geçiyoruz" mesajı bu yüzden zayıf.

### 6.3 Boşluk ve HyperSheet'in eksikleri

**[TAHMİN]** Karşılanmayan ihtiyaç "bir çok boyutlu tablo daha" değil. Elimdeki kanıta en uygun tanım şu: mevcut Excel dosyasını buluta yüklemeden anlamak, hatasını bulmak ve yeniden kurmadan düzenli modele geçirmek. Bunun "anlamak ve hatasını bulmak" kısmını XCubes ücretsiz karşılıyor (6.1); boş kalan kısım, buluta gitmeden dönüştürmek ve kullanmaya devam etmek. Görüşmelerle doğrulanmadı.

#### Bugün kodda olanlar [OLGU]

Kodun yalnızca bir bölümünü okudum; uygulamayı ve testleri çalıştırmadım.

- Kullanıcı verisi, sunucu yerine tarayıcıda çalışan Python içinde işleniyor (`backend/app/main.py`, `backend/app/local_app.py`, `backend/app/browser/runtime.py`).
- Dosya tek bir DuckDB dosyası, uzantısı `.hyper` (`backend/app/storage/hyperfile.py`).
- Excel röntgeni: benzer sayfaları birleştiriyor, formülleri okunur kurala çeviriyor, kalıbı bozan hücreleri buluyor (`backend/app/services/excel_xray.py`; kendi açıklamasında "prototip" yazıyor).
- Serbest başlangıç sayfasından (Workbench) aktarım var (`backend/app/api/v1/hyper.py`). Bu, "yapı sonradan oluşur" ilkesine uygun.
- Türkçe sayı biçimi ve TCMB kurları destekleniyor (`backend/app/services/import_service.py`, `backend/app/services/market_feed.py`).

#### Eksikler ve satışı engelleyecek noktalar

- **[OLGU]** Formüller yalnızca dört işlem, parantez ve aynı boyuttaki adları destekliyor (`backend/app/storage/formula.py`). EĞER, yuvarlama ya da önceki dönem yok. **[TAHMİN]** Gerçek bütçe modellerinin çoğuna yetmez.
- **[OLGU]** Formüldeki piyasa değeri kaynağın en son değeri, tarihe göre değil (`backend/app/storage/formula.py`). **[TAHMİN]** Finansal raporda bu ciddi bir kusur: aynı rapor yarın farklı sonuç verebilir.
- **[OLGU]** SQL Server bağlantısı tarayıcı sürümünde çalışmıyor; kullanıcıya CSV yolu öneriliyor (`backend/app/browser/runtime.py`).
- **[OLGU]** Kitaplar sekmenin belleğinde duruyor ve sayfa kapanınca siliniyor; kalıcı kopya için kaydetmek gerekiyor (`backend/app/browser/runtime.py`). **[TAHMİN]** Veri kaybı korkusu yaratır.
- **[OLGU]** Uygulama ilk açılışta yaklaşık 27 MB indiriyor ve dosyalarını bir sunucudan alıyor (`backend/app/static/js/browser-backend.js`). Yani bugün kurulup çevrimdışı çalışan bir masaüstü programı değil.
- **[OLGU]** Tarayıcının dosyaya doğrudan kaydetme özelliği Firefox ve Safari'de yok ([Can I use](https://caniuse.com/mdn-api_window_showsavefilepicker), yayın tarihi yok; erişim: 2026-12-27, yalnızca arama özeti). HyperSheet'in kaydetme kodunu tümüyle incelemedim.
- **[OLGU]** Dosyayı oluşturan kodda kullanıcı, değişiklik geçmişi, onay veya şifreleme alanı görmedim (`backend/app/storage/hyperfile.py`).
- **[OLGU]** Tarih dışındaki boyutlar düz eleman listesi; hesap planı gibi üst-alt ilişki için alan görmedim (`backend/app/storage/hyperfile.py`).
- **[OLGU]** Altın ve gümüş fiyatı için kullanılan canlidoviz.com kaynağına kodda "geçici, veri lisansı yok" notu düşülmüş (`backend/app/services/market_feed.py`). Satıştan önce kaldırılmalı.

### 6.4 Ürün: satılabilir en küçük sürüm

Bu bölüm **[TAHMİN]**; dayanağı 6.2 ve 6.3.

**Olmalı:**

1. Excel röntgeni: hücre adresli bulgular ve yazdırılabilir kısa rapor. Ücretsiz verin; rakibi ücretsiz.
2. Dağınık dosyadan modele otomatik dönüşüm ve sonucun özgün dosyayla tuttuğunu gösteren kontrol. Satılacak asıl şey bu.
3. Özgün dosyaya dokunmama; düzeltmeleri kullanıcı onayıyla yeni kopyaya yazma.
4. İki dosya sürümünü karşılaştırma. Şikâyetlerde öne çıkan konulardan biri.
5. Bulunan yapıdan çok boyutlu görünüm ve formülleri çalışan Excel'e geri dönüş.
6. İnternetsiz çalışan imzalı bir kurulum ya da müşterinin kendi sunucusuna konan sürüm.
7. Kilitlenme korkusuna karşı: dosya biçiminin belgesi ve tam dışa aktarma.
8. Basit değişiklik geçmişi: kim, ne zaman, neyi değiştirdi.
9. Hesap hiyerarşisi ile koşullu ve dönemsel formüller. Dönüşüm satılacaksa bunlar ertelenemez; rakip hiyerarşiyi şimdiden sunuyor.

**Olmamalı:**

- Çok kullanıcılı onay akışı ve bulut sürümü
- Yapay zekâ
- Canlı piyasa verisi. Gerekirse kullanıcı, tarihli kuru dosyaya kendisi koyar.
- BDDK raporu ya da konsolidasyon modülü
- Excel'in bütün fonksiyonlarını kopyalama çabası


**Sonraki sürüme:** SQL bağlantısı.

### 6.5 Satış

Aksi yazılmadıkça bu bölüm **[TAHMİN]**. Fiyatlar öneri değil, test edilecek başlangıç noktalarıdır.

#### Türkiye

- **İlk müşteri:** 5–50 şirketli holding ya da grup; ay sonu ve bütçe dosyalarını Excel'de birleştiren 3–15 kişilik ekip.
- **Dayanak [OLGU]:** Bir holdingin bütçe ve raporlama ilanı ileri Excel, pivot, makro ve konsolidasyon deneyimi istiyor ([Kariyer.net](https://www.kariyer.net/is-ilani/mistacoglu-holding-anonim-sirketi-butce-ve-raporlama-uzmani-4526365), 12 Ağustos 2026; erişim: 2026-12-27, yalnızca arama özeti). Tek ilan; yalnızca yön gösterir.
- **Karar:** Kullanıcı bütçe/raporlama müdürü, bütçe sahibi mali işler direktörü ya da CFO, veto hakkı BT'de.
- **Fiyat modeli:** Önce sabit ücretli dosya inceleme pilotu, ardından ekip başına yıllık lisans. TL fiyat düzeyini **bilmiyorum**; yerli rakiplerin fiyatını bulamadım.
- **Kanal:** Kurucunun doğrudan ağı, mali müşavir ve finans danışmanları, kurumsal Excel eğitmenleri.
- **Banka:** Eylül 2026 sonunda 67 banka faaliyet gösteriyor **[OLGU]** ([Alomaliye](https://www.alomaliye.com/2026/11/06/bankalarda-sube-sayisi-bir-yilda-184-azaldi/), 6 Kasım 2026, eşleşme belirsiz; erişim: 2026-12-27, yalnızca arama özeti). Müşteri sayısı az, satış uzun. İkinci aşamaya bırakın.

#### Avrupa

- **İlk müşteri:** Orta boy şirketlerin finans kontrol ekipleri ve finansal modelleme danışmanları. Almanca konuşulan pazar güçlü bir aday, ama dil ve yerel destek ister.
- **Karar:** Finans kontrol yöneticisi veya CFO; BT ve veri koruma sorumlusu görüş verir.
- **Fiyat aralığı:** Altta XCubes taraması (ücretsiz) ve PerfectXL (6–9 dolar/ay), üstte Quantrix (2.730 dolar/yıl) var. Kullanıcı başına yılda 300–600 avro aralığını test edin.
- **Basit hesap:** 100 kullanıcı × 400 avro = yılda 40.000 avro. Düşük fiyat, kurumsal satış ekibini taşımaz; ürün kendi kendine satılabilmeli.
- **Kanal:** Quantrix'in Avrupa'da satış, eğitim ve model kurma yapan bir iş ortağı var **[OLGU]** ([Smart Modeling Solutions](https://www.smartmodelingsolutions.com/) ✓, yayın tarihi yok, satıcı beyanı; erişim: 2026-12-27, sayfa okundu). Benzer danışmanlar kanal olabilir. Büyük fuar ve ihale erken.

**Sıra:** Önce Türkiye'de 10–15 yüz yüze test. Avrupa'ya ancak tekrar eden kullanım ve en az birkaç ödeyen ekip görüldükten sonra.

### 6.6 Engeller

#### Banka satın alma ve güvenlik onayı

- **[OLGU]** Bir uyum yazılımı satıcısı, bankaların yapay zekâ satıcılarını almasının 6–12 ay sürdüğünü yazıyor ([RegCore](https://regcore.ai/resources/osfi-e23-vendor-cascade), tarih özette yok, satıcı beyanı, eşleşme belirsiz; erişim: 2026-12-27, yalnızca arama özeti). Bağımsız bir ölçüm bulamadım. Türk bankaları için süreyi **bilmiyorum**.
- **[TAHMİN]** İstenecekler: sızma testi, bileşen listesi, imzalı kurulum, açık giderme süreci, destek taahhüdü, kaynak kod emaneti. Bunların çoğunu depoda aramadım; hazır olduklarını varsaymayın.

#### BDDK

- **[OLGU]** Bankalar birincil ve ikincil sistemlerini yurt içinde bulundurmak zorunda. Bir uygulamanın "birincil sistem" sayılmaması için üzerinde iş süreci yürütülmemesi, hassas ya da sır kapsamında veri işlenmemesi gerekiyor (md. 25; [Lexpera, RG metni](https://www.lexpera.com.tr/resmi-gazete/metin/bankalarin-bilgi-sistemleri-ve-elektronik-bankacilik-hizmetleri-hakkinda-yonetmelik-31069) ✓, 15 Mart 2020; erişim: 2026-12-27, sayfa okundu). **[TAHMİN]** Yerel çalışma burada avantaj; ama banka verisi işleyen HyperSheet "birincil sistem" sayılıp ağır denetime de girebilir.
- **[OLGU]** Aynı yönetmelik, kaynak kodu alınamayan dış uygulamalarda tedarikçinin iş dışı kalma riskine karşı yazılım saklama sözleşmesi yapılmasını, güncellemelerin de buna dahil olmasını istiyor (md. 22; [Lexpera, RG metni](https://www.lexpera.com.tr/resmi-gazete/metin/bankalarin-bilgi-sistemleri-ve-elektronik-bankacilik-hizmetleri-hakkinda-yonetmelik-31069) ✓, 15 Mart 2020; erişim: 2026-12-27, sayfa okundu).
- Yerel bir masaüstü lisansının "destek hizmeti" sayılıp sayılmadığını **bilmiyorum**. [Destek Hizmeti Yönetmeliği](https://www.mevzuat.gov.tr/File/GeneratePdf?mevzuatNo=15481&mevzuatTur=KurumVeKurulusYonetmeligi&mevzuatTertip=5) metnini açamadım (yayın 5 Kasım 2011; erişim: 2026-12-27, yalnızca arama özeti). Bir bankacılık hukukçusuna sorulmalı.
- BDDK'nın son kullanıcı tablolarına özel bir kuralı olup olmadığını **bilmiyorum**. Yukarıdaki yönetmeliğin okuduğum metninde "elektronik tablo" ya da "Excel" geçmiyor. Bu, 2020'deki ilk metindir; sonraki değişiklikleri incelemedim.

#### Müşteri sırrı, KVKK ve GDPR

- **[OLGU]** Müşteri sırrı, müşterinin talebi ya da talimatı olmadan yurt içinde veya dışında üçüncü kişilere aktarılamıyor; yorumcular açık rızanın bile yetmediğini belirtiyor (birincil metin: [Resmî Gazete](https://www.resmigazete.gov.tr/eskiler/2021/06/20210604-6.htm), 4 Haziran 2021; yorum: [Hukuki Haber](https://www.hukukihaber.net/sir-niteligindeki-bilgilerin-paylasilmasi-hakkinda-yonetmelik-neler-getiriyor) ✓, 9 Haziran 2021; erişim: 2026-12-27, ✓ olmayan yalnızca arama özeti). İstisnaları incelemedim.
- **[OLGU]** KVKK'ya göre veri sorumlusu uygun güvenlik için teknik ve idari tedbir almak zorunda ([KVKK](https://kvkk.gov.tr/Icerik/2040/Veri-Guvenligine-Iliskin-Yukumlulukler), yayın tarihi yok; erişim: 2026-12-27, yalnızca arama özeti).
- **[OLGU]** Yurt dışına aktarım kuralları 1 Haziran 2024'te değişti ([KVKK duyurusu](https://www.kvkk.gov.tr/Icerik/7834/6698-Sayili-Kisisel-Verilerin-Korunmasi-Kanununda-Yapilan-Degisiklikler-Hakkinda-Kamuoyu-Duyurusu), 2024; erişim: 2026-12-27, yalnızca arama özeti).
- **[TAHMİN]** Veriye hiç erişmezseniz veri işleyen sayılma riskiniz düşer; ama destek için dosya veya ekran görüntüsü almak bunu değiştirebilir. [EDPB rehberinin](https://www.edpb.europa.eu/system/files/documents/2023-10/EDPB_guidelines_202007_controllerprocessor_final_en.pdf) özetinde yerel yazılım için açık bir yanıt bulamadım (Ekim 2023 dosyası; erişim: 2026-12-27, yalnızca arama özeti).
- **[TAHMİN]** Yerel dosya KVKK sorununu bitirmez. Şifresiz bir dosya e-postayla kolayca yayılabilir. Bu yüzden "tam uyumlu" demeyin.

#### Avrupa: ECB, DORA ve Siber Dayanıklılık Yasası

- **[OLGU]** ECB'nin Mayıs 2024 rehberi, denetlediği büyük bankalardan son kullanıcı uygulamalarını, bunların genel bir dökümüyle birlikte, veri kalitesi yönetimine katmasını bekliyor ([ECB](https://www.bankingsupervision.europa.eu/ecb/pub/pdf/ssm.supervisory_guides240503_riskreporting.en.pdf) ✓, 3 Mayıs 2024; erişim: 2026-12-27, sayfa okundu). Aynı bölümde elle yapılan geçici çözümlerin belgelenmesi, dört göz ilkesi ve değişiklik izi gibi kontrollere bağlanması; veri kalitesini önemli ölçüde etkileyen adımların zamanla BT denetimindeki bir ortama taşınması isteniyor (bölüm 3.5). Rehber yeni bir zorunluluk getirmediğini, beklenti anlattığını belirtiyor.
- **[OLGU]** DORA'nın uygulama standardında kurum içine kurulan yazılım lisansları da kapsam listesinde sayılıyor ([Lexology](https://www.lexology.com/library/detail.aspx?g=2baf5385-3b9e-410a-93f7-0b7b14d31d33), tarih özette yok; erişim: 2026-12-27, yalnızca arama özeti). Aynı konudaki bir soruyu EIOPA reddetti; yanıtın mevcut metinde ve DORA030 numaralı soru-cevapta olduğunu söyledi ([GRC Report](https://www.grcreport.com/post/eiopa-rejects-dora-question-on-on-premise-software-licenses-as-ict-services-under-article-3-21) ✓, 3 Aralık 2026; erişim: 2026-12-27, sayfa okundu). Sonuç: "Veri bizde değil, DORA bizi ilgilendirmez" demek güvenli değil.
- **[OLGU]** AB Siber Dayanıklılık Yasası'nda üreticilerin açık bildirme yükümlülüğü 11 Eylül 2026'da başladı: ilk uyarı 24 saat, tam bildirim 72 saat içinde ([Avrupa Komisyonu](https://digital-strategy.ec.europa.eu/en/policies/cra-reporting) ✓, 23 Kasım 2026; erişim: 2026-12-27, sayfa okundu). Diğer yükümlülüklerin 11 Aralık 2027'de geldiği bilgisini bu sayfada doğrulayamadım. **[TAHMİN]** İndirilen bir masaüstü ürün büyük olasılıkla kapsama girer; hukukçuya doğrulatın.

#### İsim ve marka

- **[OLGU]** hypersheet.io, herkese açık Google Sheets dosyalarını gösterge paneline çeviren bir ürün; iki ayrı aramada da çıktı ([Hypersheet](https://hypersheet.io/), yayın tarihi yok; erişim: 2026-12-27, yalnızca arama özeti). Aynı adresi gösteren GitHub hesabının sloganı "fast, simple, private" ([GitHub](https://github.com/hypersheet), yayın tarihi yok; erişim: 2026-12-27, yalnızca arama özeti). Hem ad hem mesaj sizinkine çok yakın.
- **[OLGU]** "Hyper Sheets" adlı bir kod öğrenme uygulaması ([Microsoft Store](https://apps.microsoft.com/detail/9p8v8n1l3qm9?hl=en-US&gl=ID), yayın tarihi yok; erişim: 2026-12-27, yalnızca arama özeti) ve hiyerarşik tablo diye tanımlanan bir "hypersheet" deposu var ([GitHub](https://github.com/amolk/hypersheet), yayın tarihi yok; erişim: 2026-12-27, yalnızca arama özeti).
- **[OLGU]** `.hyper`, 2018'den beri Tableau'nun standart veri dosyası uzantısı ([Tableau](https://help.tableau.com/current/pro/desktop/en-us/extracting_upgrade.htm) ✓, yayın tarihi yok; erişim: 2026-12-27, sayfa okundu). Sizin biçiminiz farklı. **[TAHMİN]** Tableau kurulu bilgisayarda dosya yanlış programda açılabilir; uzantıyı değiştirin.
- Tescilli bir "HyperSheet" markası olup olmadığını **bilmiyorum**. TÜRKPATENT, EUIPO ve USPTO kayıtlarına erişemedim. Tescil araştırması yapılana kadar ada para harcamayın.

### 6.7 Karşı tez: bu ürün neden başarısız olur?

#### Improv neden tutmadı?

- **[OLGU]** NeXT'te Şubat 1991'de, Windows'ta Mayıs 1993'te çıktı; geliştirme Ağustos 1994'te durdu, ürün Nisan 1996'da bitti ([rip.so](https://rip.so/lotus-improv.html) ✓, yayın tarihi yok; erişim: 2026-12-27, sayfa okundu).
- **Zamanlama ve pazar [OLGU]:** Aynı kaynak, Windows sürümü geldiğinde kurumsal alıcıların Excel'de standartlaştığını savunuyor (aynı link ve erişim). Bu bir blog yorumudur.
- **İç rekabet [OLGU]:** Lotus'un kendi ürünü 1-2-3 ile yarıştı; satış ekibi Improv'u satmayı bilmediği için 1-2-3 satmayı sürdürdü. Mart 1994'te 1-2-3 eklentisi olarak yeniden konumlandırıldı. Excel'in Office paketinde çok ucuza gelmesi ve makro ile geri alma eksikliği de nedenler arasında sayılıyor ([Wikipedia](https://en.wikipedia.org/wiki/Lotus_Improv) ✓, yayın tarihi yok; erişim: 2026-12-27, sayfa okundu).
- **Klonların sonu [OLGU]:** İlk Quantrix'i Lighthouse Design yaptı; şirket Sun Microsystems'e satılınca o ürün de bitti (aynı Wikipedia sayfası). Bugünkü Quantrix şirketi 2002'de başladı ([Quantrix](https://quantrix.com/about/our-story/) ✓, yayın tarihi yok, satıcı beyanı; erişim: 2026-12-27, sayfa okundu).
- **Kullanım biçimi [OLGU]:** Joel Spolsky'ye göre insanlar Excel'i daha çok tablo ve liste için kullanıyordu; Improv hesapta iyi, liste yapmada kötüydü ([Joel on Software](https://www.joelonsoftware.com/2012/01/06/how-trello-is-different/) ✓, 6 Ocak 2012; erişim: 2026-12-27, sayfa okundu). Bu, sektörden birinin açıklamasıdır, ölçüm değil.
- **Kopyalanma [OLGU]:** Bir yoruma göre Excel, veri özetlemeyi esnek tablonun üstüne özellik olarak ekledi ([Equals](https://wrap-text.equals.com/p/introducing-pivot-tables-for-equals), tarih özette yok, satıcı blogu, eşleşme belirsiz; erişim: 2026-12-27, yalnızca arama özeti).

**HyperSheet için anlamı [TAHMİN]:** "Yapı sonradan oluşur" ilkesi Improv'un katılık sorununa doğru cevap. Ama dağıtım, alışkanlık ve "Excel yeter" sorunlarını çözmüyor.

#### En güçlü başarısızlık senaryoları [TAHMİN]

1. **Kimse yeterince acı çekmiyor.** Kullanıcı şikâyet eder, demoyu beğenir, sonra Excel'e döner.
2. **Tek dosya, tek kişi.** Bütçe ekip işidir. Birleştirme ve yetki olmadan ürün bireysel araç kalır, bireysel araca ise düşük fiyat ödenir.
3. **Alan ile kullanan farklı.** Analist ister, BT istemez, CFO adını duymamıştır.
4. **Yapay zekâ boşluğu kapatır.** Üçüncü taraf incelemelere göre Claude for Excel formül açıklıyor ve hatanın kaynağını izliyor **[OLGU]** ([MakerStack](https://makerstack.co/claude-in-excel/) ✓, 2 Mart 2026; erişim: 2026-12-27, sayfa okundu). Copilot'un düzenleme özelliği artık OneDrive'a kaydedilmemiş yerel dosyalarda da çalışıyor **[OLGU]** ([Chris Menard Training](https://chrismenardtraining.com/post/excel-copilot-now-works-on-local-files-edit-with-copilot/) ✓, 12 Mart 2026; erişim: 2026-12-27, sayfa okundu). Sizin farkınız içeriğin dışarı çıkmaması; bunun kaç alıcı için belirleyici olduğu bilinmiyor.
5. **Bağımsız tablo şirketi olarak kalmak zor.** Rows, Şubat 2026'da Superhuman'a satıldı ve 31 Mayıs 2026'da kapandı **[OLGU]** ([Guidady](https://guidady.com/rows-ai/) ✓, 2026; erişim: 2026-12-27, sayfa okundu). Row Zero'yu Databricks aldı **[OLGU]** ([Databricks](https://www.databricks.com/company/newsroom/press-releases/databricks-acquires-row-zero-bringing-live-governed-spreadsheets), 24 Eylül 2026; erişim: 2026-12-27, yalnızca arama özeti).

**Tezin lehine kanıt:** Quantrix'in yıllardır satılıyor olması ödeyen bir niş bulunduğunu gösterir. Planlama yazılımı alanların Excel'i bırakmaması da kalıcı bir ihtiyaca işaret eder. Bunlar, küçük ve kârlı bir ürünün mümkün olabileceğini düşündürür; büyük bir pazar kanıtı değildir.

## 7. Bilmediklerim ve araştırmanın sınırları

- **Doğrulamada değişenler:**
  - Öneri: Röntgen artık "en ayırt edici parça" değil. XCubes benzerini ücretsiz sunuyor.
  - XCubes: "Windows uygulaması" bilgisi yanlıştı. Bugünkü ürün bulutta çalışıyor.
  - Quantrix: 2.730 dolar, iş ortağının sayfasında görüldü. Öğrenme zorluğu, okuyabildiğim Capterra yorumlarında ilk yazıldığı kadar sert değil.
  - Datarails'in 38 dolarlık başlangıç fiyatı ve Jedox'un "çoğu yeni satış bulut" bilgisi sayfalarda yoktu, çıkarıldı.
  - Hacker News yorumları okunan metne göre yeniden yazıldı.
- **Açılamayan önemli kaynaklar:** hypersheet.io ve KVKK (sertifika hatası), mevzuat.gov.tr ve Resmî Gazete (yanıt vermedi), G2, TrustRadius, GoodFirms ve Lexology (erişimi reddetti), Panko (adres bulunamadı). Bazı ikincil kaynaklar hiç denenmedi. Bunların hepsi ✓ işaretsizdir.
- **Fiyatlar:** Anaplan, Pigment, Jedox, Vena, Datarails ve IBM için resmî fiyat görmedim. Üçüncü taraf rakamları birbiriyle çelişiyor.
- **Quantrix:** Kullanıcı sayısını ve gelirini bilmiyorum.
- **XCubes:** Ücretli fiyatını, kullanıcı sayısını ve taramanın gerçek kalitesini bilmiyorum; ürünü denemedim.
- **Türkiye:** Bankaların kullandığı planlama ürünlerini, yerli ürün fiyatlarını ve gerçek satın alma süresini bilmiyorum.
- **Mevzuat:** Bilgi Sistemleri Yönetmeliği'nin yalnızca ilgili maddelerini ve 2020 metnini okudum. Güncel değişiklikleri doğrulamadım.
- **Marka:** Resmî marka kayıtlarına bakılamadı.
- **Yorumlar:** Örneklem küçük, tarihler çoğu yerde eksik, Türkçe yorum çok az. Yaygınlık sonucu çıkarılamaz.
- **Kod:** Seçili dosyaları okudum, uygulamayı çalıştırmadım. "Görmedim" dediğim özellikler okumadığım dosyalarda bulunabilir.
- **En büyük boşluk:** Tek bir potansiyel müşteriyle konuşulmadı. Bu rapor bölüm 4'teki testlerin yerini tutmaz.
