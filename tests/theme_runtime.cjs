/* Execute the shipped script in a fresh minimal DOM, not a rewritten model. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync(process.argv[2], 'utf8');
function boot(saved, blocked = false) {
  const events = {}, windowEvents = {}, attributes = {'data-theme': 'gece'};
  const metas = {'color-scheme': {}, 'theme-color': {}};
  let value = saved, writes = 0;
  const controls = [0, 1].map(() => ({value: 'gece', addEventListener(name, fn) { this[name] = fn; }}));
  const storage = {
    getItem(key) { assert.equal(key, 'agenthal-theme'); if (blocked) throw Error('denied'); return value; },
    setItem(key, next) { assert.equal(key, 'agenthal-theme'); if (blocked) throw Error('denied'); value = next; writes++; }
  };
  const document = {
    documentElement: {setAttribute(key, val) { attributes[key] = val; }},
    querySelector(selector) { const name = selector.includes('theme-color') ? 'theme-color' : 'color-scheme'; return {setAttribute(key, val) {metas[name][key] = val;}}; },
    querySelectorAll(selector) { assert.equal(selector, '[data-theme-select]'); return controls; },
    addEventListener(name, fn) { events[name] = fn; }
  };
  const window = {localStorage: storage, addEventListener(name, fn) { windowEvents[name] = fn; }};
  vm.runInNewContext(source, {document, window});
  return {attributes, metas, controls, storage, get value() {return value;}, get writes() {return writes;},
    ready() {events.DOMContentLoaded();},
    sync(next, key = 'agenthal-theme', area = storage) {windowEvents.storage({key, newValue: next, storageArea: area});}};
}
for (const theme of ['android', 'ios', 'dashboard', 'editorial', 'gece']) {
  const page = boot(theme);
  assert.equal(page.attributes['data-theme'], theme, 'must apply before DOMContentLoaded');
  assert.equal(page.metas['color-scheme'].content, ['gece', 'dashboard'].includes(theme) ? 'dark' : 'light');
  page.ready();
  assert.ok(page.controls.every(control => control.value === theme));
  page.controls[0].value = 'ios';
  page.controls[0].change({target: page.controls[0]});
  assert.equal(page.attributes['data-theme'], 'ios');
  assert.equal(page.value, 'ios');
  assert.equal(page.controls[1].value, 'ios');
  page.sync('android');
  assert.equal(page.attributes['data-theme'], 'android');
  page.sync('javascript:alert(1)');
  page.sync('dashboard', 'unrelated');
  page.sync('dashboard', 'agenthal-theme', {});
  assert.equal(page.attributes['data-theme'], 'android');
  page.sync(null);
  assert.equal(page.attributes['data-theme'], 'gece');
  page.sync('editorial');
  page.sync(null, null); // localStorage.clear() in another tab
  assert.equal(page.attributes['data-theme'], 'gece');
  page.controls[0].value = '__proto__';
  page.controls[0].change({target: page.controls[0]});
  assert.equal(page.attributes['data-theme'], 'gece');
  assert.equal(page.writes, 1, 'storage sync never writes back');
}
for (const invalid of [null, '', '__proto__', 'constructor', 'IOS', '<img src=x onerror=alert(1)>']) {
  const page = boot(invalid);
  assert.equal(page.attributes['data-theme'], 'gece');
}
const blocked = boot('ios', true);
assert.equal(blocked.attributes['data-theme'], 'gece');
blocked.ready();
blocked.controls[0].value = 'editorial';
blocked.controls[0].change({target: blocked.controls[0]});
assert.equal(blocked.attributes['data-theme'], 'editorial', 'selection works when storage unavailable');
assert.equal(blocked.controls[1].value, 'editorial');
console.log('PASS: early enum validation, all selectors, persistence, blocked storage, tab sync, no write loops');
