# HAS Hazırlık Kütüphanesi — operatör sözleşmesi

Bu kaynaklar otomatik kurulum veya dağıtım yapmaz. IIAB kurucusu, uzaktan indirilen
shell betiği, Raspberry Pi disk imajı veya hotspot yapılandırması çalıştırılmaz.
Başlangıç kapsamı üç Türkçe ZIM arşivinin sunucuda aranması ve salt metin okunmasıdır;
160 GB tam kütüphane, haritalar ve Wi-Fi erişim noktası **kurulmaz**. Arşivler
sunucuda bulunduğundan arama/okuma sırasında internetten içerik indirilmez; fakat
telefondan AgentHAL sitesine ulaşmak için internet gerekir. Bu bir acil durum
rehberi veya doğrulanmış sağlık/güvenlik talimatı değildir.

## Ayrı, salt okunur Kiwix servisi

`agenthal-prepper-library.service`, operatörün önceden kurduğu `/usr/bin/kiwix-serve`
ikilisini kullanır. İkili veya ZIM dosyaları bu depoda dağıtılmaz. Operatör ikilinin
kaynağını/sürümünü, güvenlik güncellemelerini ve aşağıdaki bayraklarla çalıştığını
kendi hedef sisteminde doğrulamalıdır. AgentHAL ana servisine yeni ayrıcalık veya
yazma alanı eklemeyin; var olan kimlik doğrulama, CSP ve Filee kısıtlarını koruyun.

Beklenen, uygulama tarafından yazılamayan dosyalar:

- `/opt/agenthal/prepper-library/wikibooks_tr_all_maxi_2026-09.zim`
- `/opt/agenthal/prepper-library/wikisource_tr_all_maxi_2026-10.zim`
- `/opt/agenthal/prepper-library/wikiquote_tr_all_maxi_2026-07.zim`
- `/opt/agenthal/content/prepper-library.json`

Dizinler root sahipliğinde, hizmet hesabına yalnız okuma/geçiş izniyle tutulmalıdır;
ZIM'ler ve manifest için root:agenthal 0640, dizinler için 0750 uygundur. Mevcut
hizmet hesabının okuma iznini doğrulayın; kullanıcı sırrını veya SITE_TOKEN'ı bu
servise aktarmayın. Unit `UnsetEnvironment=SITE_TOKEN` kullanır.

Servis yalnız `127.0.0.1:8788` dinler, iki HTTP iş parçacığı ve bir Kiwix aramasıyla
sınırlandırılır. `IPAddressDeny=any` / `IPAddressAllow=localhost` ve diğer systemd
kısıtları korunur. `AF_NETLINK`, Kiwix'in yerel arayüz keşfi için gereklidir;
çıkarıldığında dinleme soketi kurulmadan servis hata verebilir. Bu izin dış ağa
çıkışı açmaz. Kiwix'i nginx üzerinden genel internete yayınlamayın; `/content`,
`/search`, `/catalog` için doğrudan public proxy rotası **eklemeyin**.

Operatör, dosyaları ve unit'i gözden geçirdikten sonra açıkça dağıtım yapmaya karar
verirse aşağıdaki komutları **kendi terminalinde** uygular; testler bunları çalıştırmaz:

```sh
sudo systemd-analyze verify deployment/prepper/agenthal-prepper-library.service
sudo install -o root -g root -m 0644 deployment/prepper/agenthal-prepper-library.service /etc/systemd/system/agenthal-prepper-library.service
sudo systemctl daemon-reload
sudo systemctl enable --now agenthal-prepper-library.service
sudo systemctl status --no-pager agenthal-prepper-library.service
curl --fail --max-time 5 http://127.0.0.1:8788/catalog/v2/entries
```

Unit yeni dosya adlarına göre değişirse manifesti de aynı sürüme göre güncelleyin.
Önceki unit ve manifesti koruyun; geri dönüşte yalnız bu servisin sürümünü geri
alın. Ana uygulama dağıtımı ayrı adımdır: yerel test başarısı HTTPS yayını değildir.

## Manifest ve uygulama ayarları

- `PREPPER_MANIFEST`: varsayılan `/opt/agenthal/content/prepper-library.json`.
- `PREPPER_KIWIX_BASE`: varsayılan `http://127.0.0.1:8788`. Yalnız tam IPv4 loopback
  adresi ve açık port kabul edilir; kullanıcı bu ayarı istekten değiştiremez.
  Testler ayrılmış, geçici loopback portu kullanır. DNS adı, başka host, HTTPS,
  kullanıcı bilgisi, sorgu, fragment veya taban yol kabul edilmez.

Manifest UTF-8 JSON, en fazla 64 KiB olmalıdır. Üst alanlar:
`upstream_repo` tam `schematrix/HAS_Prepper_Disk`, `upstream_commit` 40 küçük hex
karakter (bu uyarlamanın referansı `c6c89434b51afa19d026a48dbef4ec7747c90d14`),
`books` 1–20 benzersiz arşiv listesi. Her arşiv için zorunlu alanlar:

| Alan | Sözleşme |
| --- | --- |
| `id` | Küçük Latin harfiyle başlayan, en fazla 64 karakter; küçük harf/rakam/tire |
| `name` | Görünen Türkçe isim |
| `language` | Tam `tr` |
| `book_name` | Kiwix içerik kimliği: harf/rakam/altçizgi/tire + `_YYYY-MM` |
| `filename` | Tam `book_name` + `.zim`, yol değil |
| `size_bytes` | Gerçek pozitif dosya boyutu (tamsayı; en fazla 1 TiB) |
| `sha256` | Gerçek dosyanın 64 küçük hex karakterlik özeti |
| `source_url` | Tam dosya adına giden `https://download.kiwix.org/zim/<kategori>/<dosya>.zim` |
| `license` | Kaynağından doğrulanan arşiv lisans bilgisi |

Bütün metin alanları boş olmayan, en fazla 1024 karakterlik ve kontrol karakteri
olmayan değerlerdir. Boyut, SHA-256 ve lisans bilgilerini tahmin etmeyin: arşivin
resmî metadata/lisansını ve yerel dosyanın gerçek değerlerini doğrulayıp manifesti
root hesabıyla atomik değiştirin. Uygulama her istekte tüm ZIM dosyalarının hash'ini
hesaplamaz; manifest, operatörün kurulum doğrulamasının kaydıdır. Katalogdaki
`/content/<book_name>` bağlantısı `ready` durumunu belirler, metadata `<name>` değil.

## Web güvenlik sınırı ve doğrulama

`/hazirlik/` oturumsuza mevcut login formunu gösterir. `/hazirlik/ara`,
`/hazirlik/oku/<id>` ve `/api/prepper/library` mevcut AgentHAL girişini gerektirir
(oturum yoksa 401). Boş/aşırı uzun sorgu veya geçersiz arşiv yolu 400, bilinmeyen
arşiv 404; bozuk manifest, ağ/timeout, hatalı tür/XML veya sınır aşımı ayrıntı
sızdırmadan Türkçe 503 üretir. Form hatası hizmet arızası olarak sunulmaz.

Kiwix çağrılarında ortam proxy'leri ve bütün HTTP yönlendirmeleri kapalıdır;
kullanıcı URL/host/serbest backend yolu gönderemez. Soket timeout'u 5 saniye,
uygulama eşzamanlı backend çağrısı 2 (kapı bekleme 0,1 saniye). XML 256 KiB,
32 derinlik ve 4096 düğümle sınırlıdır; DOCTYPE/ENTITY, NUL ve UTF-8 dışı içerik
reddedilir. Makale HTML girdisi en fazla 2 MiB; çıktı en fazla 100.000 karakter ve
100 aynı-kitap bağlantısıdır. Arama en fazla 20 sonuç gösterir.

Ham arşiv HTML'i aynı origin'de **hiçbir zaman çalıştırılmaz**. Betik/stil/form/
iframe/SVG vb. içerikler atılır; kalan metin ve HTML'den arındırılmış snippet'ler
Jinja otomatik escaping ile gösterilir. Dış bağlantı, başka kitaba geçiş ve
kodlama katmanlarıyla yol geçişi reddedilir. Görseller, CSS, JavaScript, indirme,
makale düzenleme ve tam HTML önizleme sunulmaz. Makale/sonuç ekranlarında aynı
arşivde tekrar arama ve kütüphaneye dönüş bulunur; mevcut beş tema korunur.

```sh
/opt/data/agenthal-venv/bin/python -m pytest -q -p no:cacheprovider --ignore=tests/test_runtime.py
# Yalnız 8767 boşsa:
/opt/data/agenthal-venv/bin/python -m pytest -q -p no:cacheprovider tests/test_runtime.py
```

`tests/test_prepper.py` yalnız sentetik manifest ve yerel HTTP backend kullanır;
hiçbir gerçek erişim anahtarı veya ZIM verisi okumaz. Tarayıcı kabulünde anonim
giriş, yetkili katalog → arama → makale → tekrar arama, beş tema ve mobil/masaüstü
CSP/asset/taşma kontrolü yapılmalıdır. Gerçek Kiwix/ZIM ve canlı HTTPS kabulü ayrı
operatör doğrulamasıdır. Upstream MIT bildirimi `THIRD_PARTY_NOTICES.md` içindedir;
arşivlerin içerik lisansları bu MIT lisansından bağımsızdır.
