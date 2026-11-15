'use strict';
(() => {
  const byId = id => document.getElementById(id);
  const form = byId('filee-form');
  if (!form) return;
  const input = byId('filee-file'), target = byId('filee-target');
  const button = byId('filee-submit'), status = byId('filee-status');
  const download = byId('filee-download'), drop = byId('filee-drop');
  const formats = new Map([
    ['png', ['jpg', 'webp', 'pdf']], ['jpg', ['png', 'webp', 'pdf']],
    ['jpeg', ['png', 'webp', 'pdf']], ['webp', ['png', 'jpg', 'pdf']], ['mp4', ['mp3']]
  ]);
  const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
  let selected = null, busy = false;
  function resetDownload() { download.hidden = true; download.removeAttribute('href'); }
  function choose() {
    if (busy) return;
    resetDownload(); selected = null;
    target.replaceChildren(); target.disabled = true; button.disabled = true;
    const file = input.files[0];
    byId('filee-name').textContent = file ? file.name : 'Henüz dosya seçilmedi.';
    if (!file) { status.textContent = 'Dosyanı seçerek başla.'; return; }
    const extension = file.name.split('.').pop().toLowerCase();
    if (!formats.has(extension)) { status.textContent = 'Bu dosya biçimi desteklenmiyor.'; return; }
    if (file.size <= 0 || file.size > 20 * 1024 * 1024) { status.textContent = 'En fazla 20 MiB boyutunda, boş olmayan bir dosya seçin.'; return; }
    const options = formats.get(extension).map(value => {
      const option = document.createElement('option'); option.value = value; option.textContent = value.toUpperCase(); return option;
    });
    target.replaceChildren(...options); target.disabled = false; button.disabled = false;
    selected = file; status.textContent = 'Hedef biçimi seçip dönüştürmeyi başlatın.';
  }
  function finish(message) {
    status.textContent = message; busy = false; input.disabled = false; target.disabled = false; button.disabled = false;
  }
  async function poll(id, deadline) {
    try {
      if (Date.now() > deadline) throw new Error();
      const response = await fetch('/api/filee/jobs/' + id, {credentials: 'same-origin'});
      if (!response.ok) throw new Error();
      const record = await response.json();
      if (record.status === 'ready') {
        if (record.download_url !== '/api/filee/download/' + id) throw new Error();
        download.href = record.download_url; download.hidden = false;
        finish('Dosyanız hazır. 1 saat dolmadan indirin.');
      } else if (record.status === 'error') {
        finish('Dosya dönüştürülemedi. Dosyanızı ve hedef biçimi kontrol edin.');
      } else if (record.status === 'queued' || record.status === 'running') {
        status.textContent = record.status === 'queued' ? 'Sırada bekliyor…' : 'Dönüştürülüyor…';
        setTimeout(() => poll(id, deadline), 1000);
      } else throw new Error();
    } catch (_) { resetDownload(); finish('İş bilgisi alınamadı. Oturumunuzu ve bağlantınızı kontrol edin.'); }
  }
  input.addEventListener('change', choose);
  drop.addEventListener('dragover', event => { event.preventDefault(); if (!busy) drop.classList.add('is-dragging'); });
  drop.addEventListener('dragleave', () => drop.classList.remove('is-dragging'));
  drop.addEventListener('drop', event => {
    event.preventDefault(); drop.classList.remove('is-dragging');
    if (busy) return;
    if (event.dataTransfer.files.length !== 1) { status.textContent = 'Tek dosya bırakın.'; return; }
    input.files = event.dataTransfer.files; choose();
  });
  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (busy || !selected || !formats.get(selected.name.split('.').pop().toLowerCase()).includes(target.value)) return;
    resetDownload(); busy = true; button.disabled = true; input.disabled = true; target.disabled = true;
    status.textContent = 'Sunucuya yükleniyor…';
    const data = new FormData(); data.append('file', selected); data.append('target', target.value);
    try {
      const response = await fetch('/api/filee/jobs', {method: 'POST', headers: {'X-AgentHAL': '1'}, credentials: 'same-origin', body: data});
      if (!response.ok) {
        const messages = {400: 'Dosya veya hedef biçim geçersiz.', 401: 'Önce uygulama merkezinden giriş yapın.', 403: 'Oturum doğrulanamadı. Sayfayı yenileyin.', 413: 'Dosya çok büyük. En fazla 20 MiB yükleyin.', 429: 'Kuyruk dolu. Daha sonra tekrar deneyin.', 503: 'Dönüştürme hizmeti şu anda kullanılamıyor.'};
        finish(messages[response.status] || 'Yükleme başarısız. Tekrar deneyin.'); return;
      }
      const record = await response.json();
      if (!uuid.test(record.id)) throw new Error();
      status.textContent = 'Sırada bekliyor…';
      setTimeout(() => poll(record.id, Date.now() + 8 * 60 * 1000), 1000);
    } catch (_) { finish('Yükleme başarısız. Bağlantınızı kontrol edin.'); }
  });
})();
