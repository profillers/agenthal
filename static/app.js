'use strict';
(() => {
  const statusLine = document.querySelector('#status');
  const result = document.querySelector('#result');
  const download = document.querySelector('#download');
  if (!statusLine || !result || !download) return;
  let timer;
  function state(message, kind = '') {
    statusLine.textContent = message;
    result.className = 'result' + (kind ? ' ' + kind : '');
    const activeForm = document.querySelector('#job-form, #login-form');
    if (activeForm) activeForm.setAttribute('aria-busy', String(kind === 'busy'));
  }
  function storage(action, value) {
    try {
      if (action === 'get') return sessionStorage.getItem('agenthal-job');
      if (action === 'set') sessionStorage.setItem('agenthal-job', value);
      if (action === 'remove') sessionStorage.removeItem('agenthal-job');
    } catch (_) { /* Storage is optional; the current operation can continue. */ }
    return null;
  }
  async function api(path, data) {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 20000);
    try {
      const response = await fetch(path, {
        method: data ? 'POST' : 'GET', credentials: 'same-origin',
        headers: data ? {'Content-Type': 'application/json', 'X-AgentHAL': '1'} : {},
        body: data ? JSON.stringify(data) : undefined, signal: controller.signal
      });
      let body;
      try { body = await response.json(); }
      catch (_) { throw new Error('Sunucudan geçerli bir yanıt alınamadı. Yeniden dene.'); }
      if (!response.ok) throw new Error(body.error || 'İşlem tamamlanamadı.');
      return body;
    } finally { clearTimeout(timeout); }
  }
  function errorMessage(error) {
    if (error.name === 'AbortError') return 'Bağlantı zaman aşımına uğradı. Yeniden dene veya sayfayı yenile.';
    if (error instanceof TypeError) return 'Sunucuya ulaşılamadı. Bağlantını kontrol edip yeniden dene.';
    return error.message || 'İşlem tamamlanamadı. Yeniden dene.';
  }
  const login = document.querySelector('#login-form');
  if (login) login.addEventListener('submit', async event => {
    event.preventDefault();
    const button = login.querySelector('button');
    const key = document.querySelector('#key');
    button.disabled = true;
    state('Giriş doğrulanıyor…', 'busy');
    try {
      await api('/login', {key: key.value});
      key.value = '';
      location.replace(login.dataset.next || '/cepte/');
    } catch (error) {
      state(errorMessage(error), 'error');
      button.disabled = false;
    }
  });
  const form = document.querySelector('#job-form');
  if (!form) return;
  const button = form.querySelector('button');
  async function poll(id) {
    try {
      const job = await api('/api/jobs/' + encodeURIComponent(id));
      if (job.status === 'ready') {
        const link = new URL(job.download_url, location.origin);
        if (link.origin !== location.origin || !link.pathname.startsWith('/download/')) throw new Error('Dosya bağlantısı doğrulanamadı. Yeniden dene.');
        state('Hazır. Dosyanı indirebilirsin. Dosyalar 1 saat saklanır.', 'success');
        download.href = link.pathname + link.search;
        download.hidden = false;
        button.disabled = false;
        storage('remove');
        return;
      }
      if (job.status === 'error') { storage('remove'); throw new Error(job.error || 'Dosya hazırlanamadı. Başka bir bağlantı dene.'); }
      state(job.status === 'queued' ? 'Sırada. Birazdan hazırlanacak…' : 'Dosyan hazırlanıyor. Bu işlem birkaç dakika sürebilir…', 'busy');
      timer = setTimeout(() => poll(id), 1500);
    } catch (error) {
      state(errorMessage(error), 'error');
      button.disabled = false;
    }
  }
  form.addEventListener('submit', async event => {
    event.preventDefault();
    clearTimeout(timer);
    download.hidden = true;
    download.removeAttribute('href');
    button.disabled = true;
    state('Bağlantı kontrol ediliyor…', 'busy');
    try {
      const job = await api('/api/jobs', {url: document.querySelector('#url').value.trim(), format: form.querySelector('input[name=format]:checked').value});
      storage('set', job.id);
      poll(job.id);
    } catch (error) {
      state(errorMessage(error), 'error');
      button.disabled = false;
    }
  });
  const previous = storage('get');
  if (previous && /^[0-9a-f-]{36}$/.test(previous)) { button.disabled = true; poll(previous); }
})();
