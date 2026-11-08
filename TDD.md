# Gerçek dikey TDD kaydı

Her dilimde test yazıldı, aşağıdaki kırmızı çalışma gözlendi, yalnız sonra uygulama
kodu eklendi ve tam paket tekrar çalıştırıldı. Çıktılar değiştirilmeden `evidence/`
altında saklandı. Test süreleri gerçek çıktılardadır.

| Dilim | Gerçek RED nedeni | GREEN kanıtı |
|---|---|---|
| 01 Kimlik / CSRF / güvenlik başlıkları | app modülü yok: auth application missing | 01-auth-green.txt: 1 passed |
| 02 HTTPS hostname ve DNS adres doğrulama | security modülü yok: URL security missing | 02-url-green.txt: 2 passed |
| 03 Sınırlı çocuk süreç / timeout / çıktı doğrulama | worker modülü yok: bounded worker missing | 03-worker-green.txt: 3 passed |
| 04 Asenkron iş / indirme / kapasite / TTL | POST /api/jobs 404, jobs manager yok | 04-jobs-green.txt: 6 passed |
| 05 Türkçe mobil işlem arayüzü | Türkçe HTML yerine geçici tek satır vardı | 05-ui-green.txt: 7 passed |
| 06 Gerçek indirme ve dönüştürme regresyonu | Generic bilinmeyen yükseklik ve başarı sonrası MaxDownloadsReached; finish_download yok | 06-conversion-green.txt: 8 passed, 2 skipped; 06-live-green.txt: 2 passed |
| 07 Güvenilmeyen Unicode kimlik girdisi | compare_digest str için TypeError | 07-hardening-green.txt: 11 passed, 2 skipped |
| 08 Gerçek Gunicorn WSGI yaşam döngüsü | wsgi.py yok | 08-runtime-green.txt: 12 passed, 2 skipped |
| 09 Extractor oynatma listesi reddi | guarded_downloader yok | 09-playlist-green-final.txt: 15 passed (canlı testler dahil) |

04 diliminde kapasite rezerv hesabı ilk yeşil denemede fazla sıkıydı; beklenen 12
iş kabulünü sağlamayınca düzeltildi ve aynı testler tekrar yeşile döndü.

Son çevrimdışı çalışma: **13 passed, 2 skipped in 2.37s**.
Son canlı dahil çalışma: **15 passed in 10.56s**.
Samplelib MP4: **1521560 bytes**, HTTP 200, FFprobe doğrulandı.
Samplelib MP3: **139953 bytes**, HTTP 200, FFprobe doğrulandı.
`pip check`: **No broken requirements found.**

390×844 statik tarayıcı önizlemesi: innerWidth=390, scrollWidth=390; mobil taşma yok.
UI tasarım kontrolü: krem/teal, işlem odaklı yüzey, soldan hizalı hiyerarşi; dekoratif
özellik kartları/gradient/glass/fake metrics yok. Ekran görüntüsüyle görsel inceleme
yapıldı. Bu, dağıtılmış alan adında HTTPS oturum testi değildir.

VPS/SSH/nginx/DNS/HTTPS işlemi bu alt görevde yapılmadı. Parent dağıtıp bağımsız
uçtan uca doğrulayacaktır.
