# Filee Linux çalışma ortamı

Bu dizindeki `sandbox_runner.py`, Filee'nin masaüstü arayüzünü değil resmî `filee-cli` aracını çalıştırır. Web arayüzü yalnızca doğrulanan, izinli dönüşümleri sunar. Filee MIT lisanslıdır: Copyright (c) 2026 Myeonggu Kim (KnifeLemon) and Filee contributors. Resmî paketteki LICENSE ve üçüncü taraf bildirimlerini koruyun; dönüştürme motorlarının lisansları ayrıdır.

## Sabitlenmiş ve doğrulanmış paket

- Kaynak: https://github.com/KnifeLemon/Filee/releases/tag/v2.4.1
- Paket: `Filee-2.4.1-linux-x64.tar.gz`
- SHA-256: `2d4fd69e9227a640befed7fb5b39a00d3bbef2d73d96806d2a37ec47cd4574ea`
- Resmî checksum imzası, aynı etiketin `Directory.Build.props` dosyasındaki `FileeUpdatePublicKey` ile ECDSA/SHA-256 olarak doğrulandı. Çalıştırılabilir dosyalar Git'e eklenmez.
- Kurulu dizin: `/opt/agenthal/filee-tools/v2.4.1/Filee-2.4.1-linux-x64` (root sahibi, servis kullanıcısı için salt okunur).
- Sandbox çalıştırıcısı: `/usr/local/libexec/agenthal-filee` (root:root, 0755).
- Web uygulamasının `FILEE_RUNNER` ayarı: `/usr/local/libexec/agenthal-filee-client`.
- Ayrı servis: `agenthal-filee-worker.service`; soket: `/run/agenthal-filee/broker.sock` (agenthal sahibi, 0600). Web istemcisi ve worker aynı `agenthal` UID'siyle çalışır; `SO_PEERCRED` belirli bir systemd servisini değil bu UID'yi doğrular.
- Broker kodu `/usr/local/libexec/agenthal-filee-broker.py` olarak, istemci ve sandbox kodu gibi root sahibi kurulmalıdır. Worker ana sitenin EnvironmentFile dosyasını veya erişim anahtarlarını almaz.
- İş dizini: `/var/lib/agenthal/filee/<UUID-v4>` (agenthal:agenthal, 0700).

## Güvenlik sözleşmesi

Çalıştırıcı yalnızca şu biçimi kabul eder; dosya yolu veya ek bayrak eklenemez:

```
/usr/local/libexec/agenthal-filee /var/lib/agenthal/filee/UUID convert input.png --to webp -o output --json
```

`UUID` burada gerçek UUID-v4 ile değiştirilmesi gereken yer tutucudur. Girdi normal dosya olmalı; symlink kabul edilmez. Filee, bubblewrap ile yeni kullanıcı/PID/ağ/mount ad alanlarında, capabilities olmadan çalışır. Konuk ortamında sadece ilgili iş dizini yazılabilir; sitenin kaynakları ve anahtar dosyaları bağlanmaz. Ana servisin ortam değişkenleri konuk ortama aktarılmaz. Yalnızca çalışma için gereken sistem kitaplıkları ve yazı tipleri salt okunur bağlanır. Dönüşüm sırasında ağ erişimi veya otomatik motor indirme kullanılmaz. FFmpeg sistemden keşfedilir.

CPU süresi, çıktı dosyası, dosya tanıtıcıları ve süreç sayısı sınırlandırılır; .NET GC ve ImageMagick bellek sınırları ayrıca uygulanır. Web kuyruğunun süre, toplam çalışma alanı ve çıktı doğrulamaları bunun yerine geçmez; iki katman da gereklidir. Ana servis cgroup bellek sınırı da korunur.

## systemd / nginx ön koşulları

- Ana web servisinin `NoNewPrivileges`, `ProtectSystem`, `ProtectHome`, `ProtectKernelTunables`, `ProtectKernelModules`, capabilities ve mevcut kaynak sınırlarını kaldırmayın. Web süreci dönüştürmeyi Unix soketi üzerinden ayrı worker'a iletir.
- Worker kendi izole ağının loopback arayüzünü kurarken `AF_NETLINK` gerektirir. Worker izinli aileleri `AF_INET AF_INET6 AF_UNIX AF_NETLINK` olabilir; ana web servisine AF_NETLINK eklemek gerekmez.
- Ana servisin proc alt-bağlarını maskeleyen `ProtectKernelTunables` / `ProtectKernelModules` ayarları bubblewrap'ın yeni özel proc bağlamasını engeller. Bu nedenle worker ayrı, yetkisiz kullanıcı bağlamında ve 600 MiB / %90 CPU sınırıyla çalışır; worker birimi bu iki proc-maskeleme ayarını içermez. Ana servisin ayarları aynen korunur. Worker'da capabilities yoktur ve yüklenen dosya yalnızca bubblewrap içindeki Filee'ye gider. Host `/proc` dizinini bağlamayın, özel proc'u kaldırmayın, genel kabuk çalıştırma yetkisi vermeyin.
- Broker istekleri en fazla 4096 bayt ve sabit sekiz argümandır; soket eşinin UID'si doğrulanır. Tek iş sırayla yürütülür; istemci koptuğunda veya süre aşıldığında alt süreç grubu sonlandırılıp toplanır. Taşıma veya servis hatasında sandbox dışı alternatif yoktur.
- Sadece yeni multipart yükleme uç noktasında nginx gövde sınırını yükseltin. Diğer uç noktaların mevcut küçük gövde sınırını koruyun.
- Uygulama tek Gunicorn worker ile çalışır; süreç içi kuyruk için workers/preload/reload ayarları rastgele değiştirilmez.

## Gerçek test ve bilinen tuzak

Resmî Filee ile ağsız sandbox içinde PNG→WEBP, PNG→PDF ve MP4→MP3 gerçek çıktı üretti. PNG→WEBP ayrıca `NoNewPrivileges`, `ProtectSystem=strict`, `ProtectHome`, 600 MiB bellek ve %90 CPU sınırı olan geçici systemd biriminde doğrulandı.

`RLIMIT_NOFILE=128`, DLL mevcut olduğu halde .NET'in `System.Threading.Tasks.Parallel` için yanıltıcı `FileNotFoundException` vermesine yol açtı. Yalnız bu sınırı 768'e yükseltmek gerçek dönüşümü düzeltti; servis hard limit'i 1024 olarak korundu. Böyle bir hatada DLL indirmeden veya sandbox'ı kaldırmadan önce dosya tanıtıcı sınırını ve birim kısıtlarını kontrol edin.

Canlıya almadan önce mevcut site işleri bitmiş olmalı; kaynakları ve nginx/systemd yapılandırmasını yedekleyin. Ayrı sahne dizininde tüm testleri koşun. Yayın sonrasında HTTPS üzerinden gerçek yükle–dönüştür–indir, farklı tarayıcı sahipliği, giriş/CSRF, TTL ve mevcut uygulama yollarını doğrulayın. Sağlık veya işlem başarısızlığında önceki sürüme dönün.
