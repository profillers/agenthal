'use strict';
(() => {
  const form = document.querySelector('#wrap-form');
  if (!form) return;
  const build = document.querySelector('#wrap-build');
  const source = document.querySelector('#wrap-source');
  const status = document.querySelector('#wrap-status');
  const result = document.querySelector('.wrap-result');
  const download = document.querySelector('#wrap-download');
  let blobURL = null;
  let busy = false;
  const descriptions = {
    webos: {icon: 'Tek renk', title: 'LG webOS uygulama paketi', type: '.IPK / KURULUM PAKETİ', engine: 'webOS Hosted Web App', description: "Siteni TV'de açan, internet bağlantısı gerektiren bir webOS uygulama kabuğu. Kaynak projeyi ayrıca indirebilirsin.", install: "LG TV'de Developer Mode ve bilgisayarda webOS CLI gerekir. IPK dosyası, TV tarayıcısında tıklanarak kurulmaz. Geliştirici oturumunun süresi dolabilir.", warning: 'Paket oluşturulması, gerçek TV uyumluluğu veya LG mağaza onayı anlamına gelmez. Bu sürümde fiziksel TV testi yapılmaz.', button: 'LG TV paketi oluştur (.ipk) ↓'},
    android: {icon: 'Geometrik', title: 'Android kaynak projesi', type: '.ZIP / KAYNAK PROJE', engine: 'Android WebView', description: 'Siteni açan Android uygulama projesi. Bu çıktı kurulabilir APK veya AAB değildir; Android Studio ile derlenmelidir.', install: "Kaynak ZIP'i aç, README yönergeleriyle Android Studio'da derle. Dağıtım için kendi imzalama anahtarını kullan. Bu sunucuda Android derlemesi yapılmaz.", warning: 'Android TV için özel kumanda arayüzü üretilmez. Kamera, indirme, giriş ve ödeme akışlarını gerçek cihazda ayrıca test et.', button: 'Android kaynak projesini oluştur (.zip) ↓'},
    ios: {icon: 'Eklenmeli', title: 'iOS kaynak projesi', type: '.ZIP / KAYNAK PROJE', engine: 'SwiftUI + WKWebView', description: 'Siteni açan iPhone / iPad uygulaması için Swift kaynakları ve XcodeGen proje tanımı. Bu çıktı kurulabilir IPA değildir.', install: "macOS, Xcode ve XcodeGen gerekir. README ile Xcode projesini oluştur; kendi Apple geliştirici hesabınla imzala ve cihazında test et.", warning: 'Sadece siteyi sarmalayan uygulamalarda App Store kabulü garanti değildir. Dağıtım ve Apple imzalama işlemleri otomatik yapılmaz.', button: 'iOS kaynak projesini oluştur (.zip) ↓'}
  };
  function platform() { return form.querySelector('input[name=platform]:checked').value; }
  function clearDownload() {
    download.hidden = true;
    download.removeAttribute('href');
    if (blobURL) { URL.revokeObjectURL(blobURL); blobURL = null; }
  }
  function state(message, kind) {
    status.textContent = message;
    result.dataset.state = kind;
  }
  function update() {
    const p = platform();
    const d = descriptions[p];
    for (const [field, key] of [['title','title'],['type','type'],['engine','engine'],['icon','icon'],['description','description'],['install','install'],['warning','warning']]) {
      document.querySelector('#output-' + field).textContent = d[key];
    }
    build.textContent = d.button;
    build.dataset.kind = p === 'webos' ? 'ipk' : 'source';
    source.hidden = p !== 'webos';
  }
  form.addEventListener('input', () => {
    if (busy) return;
    clearDownload();
    state('Bilgiler değişti. Yeni çıktıyı oluşturabilirsin.', 'idle');
    update();
  });
  async function generate(kind) {
    if (busy || !form.reportValidity()) return;
    const data = Object.fromEntries(new FormData(form));
    data.rights_confirmed = document.querySelector('#wrap-rights').checked;
    data.url = data.url.trim();
    data.name = data.name.trim();
    data.app_id = data.app_id.trim();
    data.version = data.version.trim();
    const selected = platform();
    const isIPK = selected === 'webos' && kind === 'ipk';
    const filename = data.app_id + '-' + data.version + '-' + selected + (isIPK ? '.ipk' : '-source.zip');
    busy = true;
    clearDownload();
    form.setAttribute('aria-busy', 'true');
    const controls = [...form.querySelectorAll('input, button')];
    controls.forEach(el => { el.disabled = true; });
    state(isIPK ? 'webOS CLI ile gerçek IPK paketi oluşturuluyor…' : 'Kaynak dosyalar hazırlanıyor…', 'busy');
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 90000);
    try {
      const response = await fetch(isIPK ? '/api/sitewrap/webos' : '/api/sitewrap/export', {
        method: 'POST', credentials: 'same-origin', headers: {'Content-Type': 'application/json', 'X-AgentHAL': '1'},
        body: JSON.stringify(data), signal: controller.signal
      });
      if (!response.ok) {
        let error = 'Dosya oluşturulamadı. Tekrar dene.';
        try { error = (await response.json()).error || error; } catch (_) { /* Keep safe generic error. */ }
        throw new Error(error);
      }
      const type = response.headers.get('Content-Type') || '';
      if (!(isIPK ? /octet-stream|ipk/.test(type) : /zip/.test(type))) throw new Error('Sunucu beklenen dosya türünü döndürmedi.');
      const blob = await response.blob();
      if (!blob.size) throw new Error('Sunucu boş dosya döndürdü.');
      blobURL = URL.createObjectURL(blob);
      download.href = blobURL;
      download.download = filename;
      download.textContent = filename + ' · Dosyayı indir ↓';
      download.hidden = false;
      state(isIPK ? 'IPK paketi hazır. Kurulum için sağdaki yönergeleri izle; gerçek TV testi ayrıca gerekir.' : 'Kaynak proje hazır. Bu ZIP kurulabilir APK / IPA değildir; derleme adımları README dosyasında.', 'ready');
    } catch (error) {
      state(error.name === 'AbortError' ? 'İşlem zaman aşımına uğradı. Tekrar deneyebilirsin.' : (error instanceof TypeError ? 'Sunucuya ulaşılamadı. Bağlantını kontrol et.' : error.message), 'error');
    } finally {
      clearTimeout(timeout);
      busy = false;
      controls.forEach(el => { el.disabled = false; });
      form.setAttribute('aria-busy', 'false');
    }
  }
  form.addEventListener('submit', event => { event.preventDefault(); generate(build.dataset.kind); });
  source.addEventListener('click', () => generate('source'));
  window.addEventListener('pagehide', clearDownload);
  update();
})();
