# AgentHAL / Cepte

Türkçe, özel erişimli medya indirme uygulaması ve uygulama merkezi. Flask + yt-dlp Python API + FFmpeg.

## Uygulama merkezi

- `/`: herkese açık uygulama kataloğu; arama ve kategori filtreleri tarayıcıda çalışır.
- `/cepte/`: Cepte medya aracı; mevcut erişim anahtarı ve güvenli oturum çerezi korunur.
- `/uygulama-cevirici/`: LG webOS paketi ve Android/iOS kaynak projesi üretimi.
- `/dosya-donustur/`: Filee dosya dönüştürme aracı.
- `/hazirlik/`: HAS Hazırlık Kütüphanesi.
- One Piece Takibi ve COP31 & Elektrikli Gündem (mobilite) **yayından kaldırıldı**:
  katalogda bulunmaz, normal `create_app` bu modüllerin rotalarını kaydetmez.
  `/one-piece/`, `/one-piece/media/<dosya>`, `/api/onepiece`, `/mobilite/` ve
  `/api/mobility` eski adresleri anonim ve oturumlu ziyaretçide 404 döner;
  eski içerik veya giriş ekranı sunulmaz, yönlendirme yapılmaz.
- Bu kaldırma veri silmez: `/opt/agenthal/content`, indirilmiş medya/ZIM arşivleri
  ve kullanıcı dosyaları korunur. Tarihsel modül, şablon ve statik kaynaklar
  bağımsız doğrulama/güvenlik testleri için kalabilir; üretimde kayıtlı değildir.
  Zamanlanmış yayıncı işleri bu kaynak değişikliğinin kapsamı dışındadır.
- Yeni bir uygulama kurulduğunda `app_catalog.json` dosyasına `id`, `name`,
  `description`, `category`, `path`, `icon`, `formats` alanları eklenir.
  Katalog her sayfa isteğinde okunur; liste değişikliği için sunucu yeniden başlatılmaz.
- Katalog kaydı **uygulamanın kendisini oluşturmaz**: ilgili uygulama rotası veya
  ters vekil servisi ayrıca kurulmalıdır. Yalnız yerel `/uygulama/` yolları kabul edilir.
- Liste ve şablonlarda erişim anahtarı tutulmaz. Ana sayfadan uygulamaya ve
  uygulamadan ana sayfaya bağlantılar bulunur.

## HAS Hazırlık Kütüphanesi

- `/hazirlik/`: HAS_Prepper_Disk fikrinden uyarlanan Türkçe ZIM başlangıç kütüphanesi.
  Mevcut AgentHAL oturumu ve `data-next` giriş sözleşmesini kullanır; anonim
  ziyaretçi yalnız giriş ekranını görür. Uygulama kataloğundaki kimliği `hazirlik`.
- `/hazirlik/ara?kitap=<id>&q=<sorgu>`: manifestteki sabit arşivde en fazla 20 sonuç;
  `/hazirlik/oku/<id>?entry=<arşiv-yolu>`: HTML olarak yorumlanmayan, sınırlandırılmış salt metin
  okuma, aynı kitapta gezinme ve yeniden arama. Ham arşiv HTML'i çalıştırılmaz;
  görseller, scriptler, stiller, formlar ve dış bağlantılar aktarılmaz.
- `/api/prepper/library`: yalnız yetkili katalog. Servis/manifest hataları Türkçe
  güvenli 503, geçersiz sorgu/yol 400, bilinmeyen kitap 404, oturumsuz API/arama/okuma 401.
- Bağımsız Kiwix yalnız `127.0.0.1:8788` üzerinde dinler. Proxy ve yönlendirme
  kapalıdır; socket timeout 5 saniye, 2 eşzamanlı çağrı; XML 256 KiB / 32 derinlik /
  4096 düğüm, HTML 2 MiB, gösterilen metin 100.000 karakter / 100 aynı-kitap bağlantısı.
- `PREPPER_MANIFEST` varsayılan `/opt/agenthal/content/prepper-library.json`;
  `PREPPER_KIWIX_BASE` varsayılan `http://127.0.0.1:8788`. Kurulum, gerçek dosya
  SHA-256/boyut/lisans doğrulaması, manifest şeması ve kaynak systemd unit'i
  `deployment/prepper/README.md` içindedir. Bu depo ZIM dosyalarını içermez.
- Arşivler sunucuda bulunduğundan içerik internetten yeniden indirilmez; **telefondan
  siteye ulaşmak için internet gerekir**. Tam IIAB/Raspberry Pi, Wi-Fi hotspot,
  haritalar veya 160 GB kütüphane kurulumu değildir. Acil durum talimatı garantisi yoktur.
- Kaynak `schematrix/HAS_Prepper_Disk`, referans commit
  `c6c89434b51afa19d026a48dbef4ec7747c90d14`, MIT © 2026 Burak Bozkurt.
  Tam bildirim `THIRD_PARTY_NOTICES.md` içindedir; ZIM içerik lisansları bağımsızdır.
- `tests/test_prepper.py` sentetik manifest/yerel HTTP ile katalog, arama, metin
  okuyucu, auth/CSP, hatalar ve kaynak sınırlarını sınar. Bu testler gerçek ZIM
  veya canlı HTTPS dağıtım kanıtı değildir. Kaynak değişikliği otomatik dağıtım yapmaz.

## Dosya Dönüştür / Filee

- `/dosya-donustur/`: Türkçe dosya aracı; oturumu olmayanlara giriş formu gösterir.
  Yükleme, iş durumu ve indirme API'leri mevcut AgentHAL girişini gerektirir.
  Uygulama kataloğundaki kimliği `dosya-donustur`.
- Gerçek motor **KnifeLemon/Filee** resmî Linux CLI'sidir; FFmpeg'i tek başına
  Filee gibi sunan alternatif yoktur. Bu depo Filee ikilisini, motorlarını veya
  başka projelerin bağımlılıklarını içermez. Kaynak: https://github.com/KnifeLemon/Filee
- İlk sürüm: PNG/JPG/JPEG/WEBP → PNG/JPG/WEBP/PDF ve MP4 → MP3.
  PDF **girişi**, çok sayfalı çıktı, animasyon, SVG/HTML, arşiv, URL,
  WAV/MP3 girişi, keyfî preset/flag ve yerinde kaynak değiştirme desteklenmez.
- Dosyalar **sunucuya yüklenir**; çevrimdışı/yerel gizlilik vaadi verilmez.
  Kaynak ve çıktı yüklemeden itibaren 1 saat sonra silinir (janitor en fazla
  30 saniyelik aralıkla çalışır). Süresi dolan kayıt istek anında erişime kapanır.
  Başarısız işin dosyaları hemen temizlenir. Dosya sistemi/izin hatasında araç
  güvenli biçimde kapanır; silinemeyen veriye operatör müdahale etmelidir.

### Operatör sözleşmesi — otomatik kurulum/dağıtım yok

- `FILEE_RUNNER`: uygulama ayarı veya ortam değişkeni; varsayılan
  `/usr/local/libexec/agenthal-filee`. Üretimde ana servisin kısıtları korunarak
  `/usr/local/libexec/agenthal-filee-client` olarak ayarlanır; bu root sahibi istemci
  yalnız yerel Unix soketindeki, ayrıca kaynakları sınırlı worker'a iş gönderir.
  Worker yalnız root sahibi sandbox runner'ı çalıştırır; kurulum ayrıntıları
  `deployment/filee/README.md` dosyasındadır.
  Eksik/çalıştırılamaz runner: 503; doğrudan Filee çalıştırma fallback'i yoktur.
- `FILEE_DATA_DIR`: uygulama ayarı/ortam değişkeni; varsayılan `DATA_DIR/filee`
  (üretimde `/var/lib/agenthal/filee`). Kök dizin hizmet kullanıcısına ait 0700,
  gerçek dizin olmalıdır; symlink veya paylaşılan veri dizini kabul edilmez.
- Runner çağrısı tam olarak aşağıdaki argv'dir; shell kullanılmaz:
  ```text
  /usr/local/libexec/agenthal-filee-client /var/lib/agenthal/filee/<UUID-v4> convert input.<izinli-uzantı> --to <hedef> -o output --json
  ```
  Beklenen tek çıktı `output/input.<hedef>`; JSON'un başarı iddiası yerine
  dosyanın kendisi bağımsız doğrulanır. Çocuk ortamı yalnız PATH/LANG içerir.
  stdin/stdout/stderr kapalıdır; kaynak adları ve iç hatalar istemciye aktarılmaz.
- Runner zorunlu olarak **ağsız**, yalnız iş dizinini `/work` altında yazılabilir
  bağlayan OS sandbox'ı kurmalıdır. Host sırlarını/diğer işleri bağlamamalı;
  motor indirmemeli veya kurucu çalıştırmamalıdır. CPU/bellek/iş parçacığı/dosya
  boyutu/PID sınırları ve sandbox yetenekleri operatör tarafından doğrulanır.
  Python katmanı bu sandbox'ın yerine geçmez. İstenen bağımlılık Pillow 13.0.0'dır.
- Tek WSGI worker korunmalıdır: kuyruk ve sahiplik bellektedir. İkinci worker,
  preload/reload veya aynı veri köküyle ikinci servis güvenli değildir. Yeniden
  başlatma önceki işleri ve sahiplikleri geçersiz kılar; başlangıçta yalnız UUID
  biçimli, sınırlı eski iş dizinleri temizlenir. Bilinmeyen girişte, aşırı büyük
  eski ağaçta veya 16'dan fazla kök girişinde araç güvenli kapanır; operatör inceler.
- 1 etkin dönüştürme, bitmiş/hatalı/sıradaki işler dahil en fazla **4 kayıt**.
  Multipart ayrıştırması için ayrıca 1 eşzamanlı kabul kapısı vardır. Kuyruk veya
  disk rezervi doluysa 429. 20 MiB giriş, 50 MiB çıktı, 16 milyon piksel ve tek
  görüntü karesi sınırı uygulanır. Her iş için 100 MiB ayrılır; toplam iş alanı
  rezervi en fazla 400 MiB. Tek multipart spool'u buna yaklaşık 20 MiB ekleyebilir.
  Yeni işten önce en az 100 MiB + 64 MiB boş disk aranır.
- Çalışma sırasında 50 ms aralıklarla tüm iş ağacı ölçülür: 100 MiB, 16 giriş,
  sınırlı derinlik; symlink/hardlink/özel dosya reddedilir. Limit/90 sn zaman aşımı
  veya kapanışta **tüm süreç grubu** öldürülür. Son ölçüm çıkıştan sonra da yapılır.
  Bunlar örneklemeli yumuşak limitlerdir; ani aşımı mutlak engellemek için runner
  rlimit/cgroup sınırları ve ayrılmış dosya sistemi kotası da gerekir.
- İndirme, izinli tam basename'i `O_NOFOLLOW` ve dizin fd'leriyle açar; aynı açık
  fd üzerinde regular-file, link sayısı, boyut ve biçim başlığı doğrulanır.
  Görseller Pillow ile sınırlı doğrulanır; PDF başlık/EOF ve MP3 başlığı kontrolü
  tam içerik zararsızlığı garantisi değildir. Dosyalar daima ek olarak indirilir;
  tarayıcıda HTML/SVG önizlemesi yoktur. Kaynak SHA-256'sı işlem sonunda değişmemelidir.
- Nginx'te **yalnız tam `POST /api/filee/jobs` rotası** için en fazla 20 MiB +
  64 KiB gövde izni gerekir; diğer rotaların küçük limitlerini büyütmeyin.
  Flask global 4096 bayt sınırını korur; yalnız bu endpoint per-request limit alır.
  Multipart için de `X-AgentHAL: 1`, tam Origin ve same-origin Fetch Metadata
  kontrolü sürer. CORS açılmaz. Rate limit ve TLS operatör sorumluluğundadır.

### Yeni HTTP uçları ve sahiplik

- `GET /dosya-donustur/`: oturumsuz ziyaretçiye giriş formu gösterir;
  oturumlu ziyaretçiye 32 rastgele baytlık bağımsız
  `agenthal_filee_owner` oturum çerezi üretir (`HttpOnly`, `SameSite=Strict`,
  HTTPS'te `Secure`). Paylaşılan AgentHAL anahtarı sahiplik çerezi yerine geçmez.
- `POST /api/filee/jobs`: tam olarak tek `file` ve tek `target` multipart alanı;
  ekstra/tekrarlı alanlar reddedilir. Sayfa çerezi yoksa 403; başarılı kabul 202
  ve `{id, status: "queued"}`. Kimlik dosya adı değil UUID-v4'tür.
- `GET /api/filee/jobs/<UUID>`: `queued`, `running`, `ready`, `error`;
  hazırsa yalnız bu araca ait indirme bağlantısı. İç dosya yolu/runner çıktısı yoktur.
- `GET /api/filee/download/<UUID>`: mevcut ana oturum **ve aynı bağımsız sahip**
  gerektirir. Başka tarayıcı/eksik sahip/bilinmeyen veya süresi dolan iş: 404;
  ana oturum yok: 401; hazır değil: 409; değiştirilmiş/geçersiz çıktı: 410.

### Filee doğrulama sınırı ve lisans

`tests/test_filee.py` testlerinde açıkça **sahte çalıştırılabilir runner** kullanılır;
Flask multipart → seri kuyruk → gerçek subprocess → doğrulanmış indirme yolu,
sahiplik/CSRF/TTL/disk/symlink yarışı ve süreç grubu öldürme deterministik sınanır.
`tests/test_filee_ui.py` ve Node VM testi gerçek gönderilen JS'yi çalıştırır.
Bunlar gerçek Filee motoru veya canlı HTTPS kanıtı **değildir**. Dağıtımdan önce
operatör gerçek runner ile PNG→WEBP, PNG→PDF, MP4→MP3 işlerini aynı Flask akışında
hizmet kullanıcısı olarak ayrıca doğrulamalı; mobil/masaüstünde beş temayı incelemelidir.
Kaynak deposunun güncellenmesi tek başına canlı dağıtım yapmaz; yayın ve doğrulama ayrı operatör adımlarıdır.

Filee: Copyright (c) 2026 Myeonggu Kim (KnifeLemon) and Filee contributors,
MIT lisansı. Tam izin ve sorumluluk reddi `THIRD_PARTY_NOTICES.md` içindedir.
Filee'nin kendi dağıtımındaki motor/kütüphane lisansları ayrıca korunmalıdır.

## Çalıştırma

Python 3.11+ ve PATH üzerinde gerçek `ffmpeg`, `ffprobe` gerekir. Araç yolları
`shutil.which` ile bulunur; Ubuntu `/usr/bin` de desteklenir. Bu ortamda Python
3.14.9, `/usr/local/bin/ffmpeg` ve `/usr/local/bin/ffprobe` ile test edildi.

```sh
cd /opt/data/agenthal-site
python -m venv /opt/data/agenthal-venv
/opt/data/agenthal-venv/bin/python -m pip install -r requirements.txt
# SITE_TOKEN ve DATA_DIR hizmet yöneticisinin EnvironmentFile dosyasından gelsin.
/opt/data/agenthal-venv/bin/python -m gunicorn -c gunicorn.conf.py wsgi:app
```

- WSGI: **`wsgi:app`**. Testler için `from app import create_app`.
- **SITE_TOKEN zorunlu**; en az 24 karakter ve 10 farklı karakter, öneri
  `secrets.token_urlsafe(32)`. Uygulama rastgeleliği ispatlayamaz; güçlü anahtarı
  operatör üretir. Anahtarı argümanlara, HTML'e, git'e veya günlük dosyalarına koymayın.
- **DATA_DIR** varsayılan `/var/lib/agenthal`; hizmet kullanıcısına ait, yalnızca
  bu uygulamaya ayrılmış dizin. Testlerde geçici dizin kullanılır. Dizin izinleri 0700.
- Tek Gunicorn worker, **8 thread**, `127.0.0.1:8767`. Kuyruk bellektedir.
  Worker sayısını artırmayın; `--preload`, otomatik reload, aynı DATA_DIR ile ikinci
  servis veya otomatik worker recycling kullanmayın. Yeniden başlatma işleri kaybettirir.
- Kullanıcı yetkisi olmayan ayrı Linux hesabı, systemd `KillMode=control-group`,
  `TimeoutStopSec=330`, `MemoryMax=3G`, `TasksMax=128`, `NoNewPrivileges=true`,
  `PrivateTmp=true`, salt okunur uygulama ve yalnız DATA_DIR yazma izni önerilir.
  FFmpeg/libx264/libmp3lame desteğini hedef sunucuda doğrulayın.

## Nginx / HTTPS entegrasyonu

Yalnız nginx yerel 8767 portuna erişsin. Proxy `Host` değerini korusun ve
`X-Forwarded-Proto $scheme` değerini **kendisi yazarak** iletsin. Gunicorn yalnız
127.0.0.1 ve ::1 proxy'lerine güvenir; güvenilmeyen genel `ProxyFix` kullanılmaz.
HTTPS isteklerinde çerez `Secure`, her zaman `HttpOnly; SameSite=Lax` olur.
HTTPS ve HSTS'yi nginx üzerinde ayarlayın. nginx `client_max_body_size 4k` ve
istek hızı sınırlandırması (özellikle `/login`) önerilir.

**Anahtar gizliliği:** Gunicorn access log kapalıdır. nginx access logunu bu
vhost için kapatın veya `$request`/`$request_uri` yerine yalnız `$uri` içeren bir
format kullanın; hata logları, CDN/WAF/analitik ve tarayıcı geçmişi de anahtar içeren
ilk sorguyu kaydedebilir. En güvenli kullanım, çıplak alan adındaki formdan giriştir.
`/?key=...` paylaşımı isteğe bağlıdır; 303 ile anahtarsız `/` adresine döner.
Query anahtarı geçersizse de anahtarsız sayfaya yönlendirir. Çerez bir günlük
client max-age taşır; paylaşılan bearer kimliğidir, sunucu taraflı oturum/çıkış listesi
yoktur. İptal etmek için SITE_TOKEN değiştirin. Dosya TTL'si bundan bağımsızdır.

## HTTP sözleşmesi

- `GET /health` → `{"status":"ok"}`, herkese açık, iş/disk/anahtar bilgisi yok.
- `GET /` → giriş formu veya yetkili işlem ekranı.
- `POST /login` JSON `{"key":"..."}` → çerez.
- `POST /api/jobs` JSON `{"url":"https://...","format":"mp4"}` veya `mp3`
  → **202**, `{"id":"UUID","status":"queued"}`.
- `GET /api/jobs/<UUID>` → queued/running/ready/error; ready durumunda
  `download_url`, hata durumunda Türkçe `error`. Süresi dolan/bilinmeyen UUID: 404.
- `GET /download/<UUID>` → yetkili sabit dosya eki `AgentHAL.mp4` / `AgentHAL.mp3`.
  Hazır olmayan iş: 409. Doğrulanamayan çıktı: 410.
- Filee'nin yukarıda tanımlanan dar multipart istisnası dışında bütün POST istekleri JSON, **`X-AgentHAL: 1`** ve gerçek origin ile birebir
  eşleşen **`Origin: https://agenthal.tech`** ister. Origin yolu/son eğik çizgisi yok.
  Cross-site Fetch Metadata reddedilir; CORS açılmaz. API ve indirme giriş ister.
- Kimlik yok: 401; CSRF: 403; girdi: 400; gövde >4096 bayt: 413;
  kapasite: 429. CSRF kontrolü kimlik kontrolünden önce yapılır.

## Sınırlar ve güvenlik kapsamı

- Tam hostname listesi `security.HOSTS` içindedir: YouTube (`youtube.com`,
  `www.youtube.com`, `m.youtube.com`, `youtu.be`), Instagram (ana/www), Facebook
  (ana/www/m, `fb.watch`), TikTok (ana/www/vm/vt), Vimeo (ana/www/player),
  archive.org (ana/www). Başka alt alan adları otomatik kabul edilmez.
- samplelib.com yalnız **`https://samplelib.com/lib/preview/mp4/sample-5s.mp4`**
  için izinlidir; sosyal platform başarısı olarak sunulmaz.
- HTTPS zorunlu; kullanıcı bilgisi, açık port, IP, ters eğik çizgi, kontrol
  karakteri, fragment ve playlist/list sorguları reddedilir. Çıktı UUID ve sabit
  basename ile seçilir; keyfi dosya yolu/URL indirme uç noktası yoktur.
- Giriş/cookie importu, robot kontrolü veya DRM atlatma yok. Desteklenen extractor,
  platformun sunucu IP'sinden erişilebilir olduğunu garanti etmez.
- yt-dlp ayrı Python çocuğunda çalışır; çocuktan SITE_TOKEN ve tüm proxy env
  değişkenleri çıkarılır, yt-dlp proxy kapalıdır. Python DNS sonuçlarının **tamamı**
  global unicast adres olmalıdır; özel/yerel/multicast adresler reddedilir.
- **Bu tam ağ sandbox'ı değildir.** FFmpeg ve başka yerel kütüphaneler Python DNS
  kancasını kullanmayabilir, yönlendirme/CDN adresleri başlangıç hostname listesiyle
  sınırlanmaz. DNS rebinding/TOCTOU ve ağ dışı medya-parser riskleri için OS/container
  egress firewall ile özel ağları ve metadata uç noktalarını engelleyin; public DNS
  allowlist ve sistem güncellemelerini operatör yönetir.
- Aynı anda 2 iş, toplam 12 kayıt (bitmiş kayıtlar dahil); kuyruk bu sınırın
  parçasıdır. En fazla 300 saniyede süreç grubu öldürülür. FFprobe en fazla 15 sn.
- Çocukta Linux resource sınırları: 1 GiB adres alanı, 150 MiB tek dosya,
  280 CPU sn, 128 descriptor, core dump kapalı. Platformun desteklemediği resource
  sınırları uygulanamayabilir; duvar süresi ve dosya kontrolleri yine çalışır.
- Son dosya en fazla **150 MiB (arayüzde 150 MB)** ve **30 dakika**.
  MP4 H.264/AAC olarak en fazla 1280×720'ye dönüştürülür; MP3 192 kbps istenir.
  FFprobe süre, container, akış türü, boyut ve video yüksekliğini doğrular.
- İş başına 450 MiB geçici alan süreç çalışırken 50 ms aralıklarla kontrol edilir.
  12 kayıt + en çok 2 aktif iş üzerinden genel bütçe 2700 MiB; girişte ek kapasite
  ayrılır. Bu uygulama düzeyi ölçüm **sert filesystem kotası değildir**, kısa
  süreli aşım olabilir. Sert garanti için DATA_DIR filesystem kotası koyun.
- Bitmiş işler 1 saat sonra silinir; periyodik temizlik 60 saniyede, ayrıca
  isteklerde yapılır. Aktif/sıradaki işler TTL temizliğinden muaftır. Başlangıçta
  önceki süreçten kalan UUID dizinleri temizlenir, en fazla 128 giriş taranır;
  fazlasında servis güvenli biçimde başlamaz. UUID olmayan dizinler silinmez.
  Bu nedenle DATA_DIR'ı başka uygulamayla paylaşmayın.
- **24 saat site son kullanma sınırı yoktur.** Yalnız dosya/iş TTL'si vardır.
- CSP self-only, frame-ancestors none, DENY, nosniff, no-referrer, no-store;
  token UI'ya aktarılmaz, hatalar URL/token/traceback döndürmez.

## Testler ve kanıt

```sh
cd /opt/data/agenthal-site
/opt/data/agenthal-venv/bin/python -m pytest -q
LIVE_MEDIA=1 /opt/data/agenthal-venv/bin/python -m pytest tests/test_live.py -q -s
```

Offline testler ağ çağırmaz; kısa yerel FFmpeg fixture'ı ve gerçek subprocess /
Gunicorn yaşam döngüsü kullanır. Runtime testi geçici olarak 8767 portunu açıp
kapatır; çalışan servisle aynı anda çalıştırmayın. Canlı testler Samplelib'den gerçek
MP4 alır ve MP3'e dönüştürür; ikisinde de API → UUID download → FFprobe doğrulanır.
Sosyal platformlarda canlı başarı iddiası yoktur.

`evidence/` altında her dikey dilimin gerçek kırmızı/yeşil pytest çıktıları vardır.
İlk canlı test iki gerçek uyumsuzluğu ortaya çıkardı: bilinmeyen yüksekliği olan
Generic formatın filtrelenmesi ve yt-dlp'nin başarılı ilk indirmeden sonra
`MaxDownloadsReached` yükseltmesi. Ayrı kırmızı regresyon testi sonrası düzeltildi.

Yerel mobil tarayıcı önizlemesi 390×844 boyutunda yatay taşma olmadan incelendi;
bu önizleme statik template görüntüsüdür, dağıtılmış HTTPS oturum testi değildir.

Resmi başvuru kaynakları: Flask web-security dokümanı, yt-dlp YoutubeDL API /
README ve Gunicorn settings. Kurulumdaki sürümler requirements.txt içinde sabittir.
