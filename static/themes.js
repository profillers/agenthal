/* Run synchronously in <head>: only a validated, device-local preference.
   No credentials, network calls, URL mutation or application event handlers. */
(() => {
  'use strict';
  const key = 'agenthal-theme';
  const themes = new Map([
    ['android', ['light', '#f1f5eb']],
    ['ios', ['light', '#f2f3f7']],
    ['dashboard', ['dark', '#0b1526']],
    ['editorial', ['light', '#f8f3e7']],
    ['gece', ['dark', '#10151c']]
  ]);
  let current = 'gece';
  function apply(theme) {
    if (!themes.has(theme)) return;
    current = theme;
    document.documentElement.setAttribute('data-theme', theme);
    const [scheme, color] = themes.get(theme);
    const schemeMeta = document.querySelector('meta[name="color-scheme"]');
    const colorMeta = document.querySelector('meta[name="theme-color"]');
    if (schemeMeta) schemeMeta.setAttribute('content', scheme);
    if (colorMeta) colorMeta.setAttribute('content', color);
    document.querySelectorAll('[data-theme-select]').forEach(control => {
      control.value = theme;
    });
  }
  try {
    const saved = window.localStorage.getItem(key);
    if (themes.has(saved)) current = saved;
  } catch (_) { /* Private browsing / disabled storage: retain the default. */ }
  apply(current);
  document.addEventListener('DOMContentLoaded', () => {
    document.querySelectorAll('[data-theme-select]').forEach(control => {
      control.value = current;
      control.addEventListener('change', () => {
        if (!themes.has(control.value)) {
          control.value = current;
          return;
        }
        apply(control.value);
        try { window.localStorage.setItem(key, current); }
        catch (_) { /* The in-memory selection still works for this page. */ }
      });
    });
  });
  window.addEventListener('storage', event => {
    try {
      if (event.storageArea !== window.localStorage) return;
    } catch (_) { return; }
    if (event.key === null || event.key === key) {
      if (event.newValue === null) apply('gece');
      else if (themes.has(event.newValue)) apply(event.newValue);
    }
  });
})();
