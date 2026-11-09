# Uygulama Çevirici

`/uygulama-cevirici/` AgentHAL oturumu ile korunan site → uygulama kabuğu oluşturucusudur.

## Çıktılar

- LG webOS: hosted web app kaynak ZIP'i ve gerçek `ares-package` komutuyla IPK.
- Android: Android Studio'da derlenecek Java WebView kaynak ZIP'i; **APK/AAB üretilmez**.
- iOS: SwiftUI/WKWebView kaynakları + XcodeGen proje tanımı; **IPA üretilmez**. macOS, Xcode, XcodeGen ve Apple imzalama gerekir.
- Samsung Tizen, otomatik mağaza yayını, otomatik TV kumanda uyarlaması, özel ikon yükleme ve çevrimdışı site kopyalama bu sürümde yoktur.

URL sunucu tarafından indirilmez. Kullanıcı herkese açık HTTPS adresi ve paketleme hakkını onaylar. Bu, alan adı sahipliğinin doğrulandığı anlamına gelmez. Paketleme başarısı gerçek cihaz uyumluluğu veya mağaza kabulü değildir.

## webOS paketleme aracı

Python sunucusundan bağımsız ve salt okunur bir araç dizini kullanın. Node.js 20+ gerekir. Denenen sürümler: Node.js 26.12.1 ve `@webos-tools/cli` 3.2.6.

```sh
npm ci --ignore-scripts --prefix tools/webos
npm audit --omit=dev --prefix tools/webos
```

`tools/webos/package.json` sabit sürümler ve güvenlik düzeltmeli alt bağımlılık override'ları içerir. Varsayılan CLI bağımlılıklarında bulunan advisory'ler nedeniyle body-parser 2.4.0, glob 14.0.4 ve minimatch 11.0.5 sabitlenmiştir; kurulum ardından gerçek paketleme testi yeniden yapılmalıdır. `--ignore-scripts` paketleme için test edilmiştir; cihaz SSH bağlantısının yerel hızlandırıcıları bu kurulum kapsamında değildir.

Hizmete `WEBOS_PACKAGE_BIN` ile `ares-package` yürütülebilir dosyasının mutlak yolunu verin; `PATH` içinde Node bulunmalıdır. Hizmet kullanıcısı araçları okuyabilmeli, DATA_DIR altında geçici dosya oluşturabilmelidir. HOME için uygulamanın özel yazılabilir veri dizini kullanılabilir; kimlik bilgisi içeren genel kullanıcı home'u kullanmayın.

## API

Bütün POST istekleri mevcut AgentHAL oturum çerezi, JSON, `X-AgentHAL: 1` ve aynı Origin ister.

- `POST /api/sitewrap/export` → `application/zip`
- `POST /api/sitewrap/webos` → gerçek `.ipk`; CLI yoksa açık hata, sahte paket yok.

Gövde örneği (gerçek anahtar içermez):

```json
{"url":"https://example.com/","name":"Deneme","app_id":"com.sirketim.deneme","version":"1.0.0","platform":"webos","rights_confirmed":true}
```

Platform `webos`, `android` veya `ios`. Proje ZIP'inin README dosyasında hedefe özel kurulum ve derleme adımları bulunur. URL'lerde kullanıcı bilgisi, özel/yerel IP, sorgu ve fragment kabul edilmez. Sunucu URL'ye istek atmadığından DNS/erişilebilirlik veya sitenin WebView uyumluluğu doğrulanmaz.

## Kontrol

```sh
WEBOS_PACKAGE_BIN=/absolute/path/to/ares-package python -m pytest -q tests/test_sitewrap.py tests/test_sitewrap_ui.py tests/test_sitewrap_integration.py
```

Fiziksel LG TV, Android cihaz ve iOS cihaz testi ayrı kabul aşamalarıdır. Kaynak ZIP doğrulamasını yerel mobil derleme başarısı olarak raporlamayın.

Resmî kaynaklar:
- https://webostv.developer.lge.com/develop/getting-started/web-app-types
- https://webostv.developer.lge.com/develop/tools/cli-dev-guide
- https://webostv.developer.lge.com/develop/getting-started/developer-mode-app
- https://developer.apple.com/app-store/review/guidelines/#minimum-functionality
