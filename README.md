# AgentHAL / Cepte

Türkçe, özel erişimli medya indirme uygulaması ve uygulama merkezi. Flask + yt-dlp Python API + FFmpeg.

## Uygulama merkezi

- `/`: herkese açık uygulama kataloğu; arama ve kategori filtreleri tarayıcıda çalışır.
- `/cepte/`: Cepte medya aracı; mevcut erişim anahtarı ve güvenli oturum çerezi korunur.
- Yeni bir uygulama kurulduğunda `app_catalog.json` dosyasına `id`, `name`,
  `description`, `category`, `path`, `icon`, `formats` alanları eklenir.
  Katalog her sayfa isteğinde okunur; liste değişikliği için sunucu yeniden başlatılmaz.
- Katalog kaydı **uygulamanın kendisini oluşturmaz**: ilgili uygulama rotası veya
  ters vekil servisi ayrıca kurulmalıdır. Yalnız yerel `/uygulama/` yolları kabul edilir.
- Liste ve şablonlarda erişim anahtarı tutulmaz. Ana sayfadan uygulamaya ve
  uygulamadan ana sayfaya bağlantılar bulunur.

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
- Bütün POST istekleri JSON, **`X-AgentHAL: 1`** ve gerçek origin ile birebir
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
