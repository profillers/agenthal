# AgentHAL proje kuralları

## Dil ve kapsam
- Kullanıcıya durum ve sonuçları Türkçe bildir.
- Bu depo AgentHAL web uygulamasının kaynak kodunu, statik dosyalarını ve testlerini içerir.
- Canlı sunucuyu, cron zamanlamalarını veya erişim anahtarlarını yalnızca GitHub senkronizasyonu için değiştirme.

## GitHub senkronizasyonu
- Kullanıcının talebi: bu projede yapılan her tamamlanmış değişikliği GitHub ile senkronize et.
- Depo özel (private) kalmalıdır. Görünürlüğü kullanıcı açıkça istemedikçe değiştirme.
- Her mantıksal değişiklikten sonra ilgili testleri çalıştır, değişiklikleri ve gizli bilgi riskini incele, yalnızca bu işe ait dosyaları commit et ve origin'e normal push yap.
- Mevcut ortamda test komutu: `/opt/data/agenthal-venv/bin/python -m pytest -q -p no:cacheprovider --ignore=tests/test_runtime.py`.
- Runtime testi 8767 portunu açar; çalışan hizmetle çakışma riski yoksa ayrıca çalıştır. Ağ testleri yalnızca açıkça etkinleştirildiğinde koşar.
- Push sonrasında uzak dal SHA değerini `git ls-remote origin refs/heads/main` ile yerel HEAD'e karşı doğrula. Push başarısızsa senkronize olduğunu söyleme; nedeni bildir ve yerel commit'i koru.
- Force push, reset, geçmiş yeniden yazımı veya başka bir kişinin değişikliğini silme işlemi yapma.
- `.env`, SITE_TOKEN, GitHub token'ları, SSH özel anahtarları, kullanıcı verileri, indirilmiş medya, oturumlar, loglar ve ortam ayarları commit edilmez. Testlerdeki açıkça sentetik test anahtarları gerçek kimlik bilgisi değildir.
- Bu kural ajan tarafından tamamlanan değişikliklere uygulanır; bağımsız dosya izleyicisi veya canlı sunucuya otomatik dağıtım değildir.
