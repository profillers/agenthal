const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const elements = new Map();
function element(id) {
  if (!elements.has(id)) elements.set(id, {id, listeners: {}, files: [], disabled: false, hidden: true, value: '', textContent: '', children: [], classList: {add(){}, remove(){}}, addEventListener(type, fn){this.listeners[type] = fn;}, replaceChildren(...items){this.children = items; this.value = items[0]?.value || '';}, appendChild(item){this.children.push(item);}, removeAttribute(name){delete this[name];}});
  return elements.get(id);
}
const scheduled = [], requests = [];
const id = '12345678-1234-4123-8123-123456789012';
let state = 'ready';
const context = {console, document: {getElementById: element, createElement: () => ({})},
  location: {origin: 'https://agenthal.tech'}, FormData: class {constructor(){this.values = [];} append(...args){this.values.push(args);}},
  setTimeout(fn){scheduled.push(fn);}, Date,
  fetch: async (url, options) => {requests.push({url, options}); return {ok: true, json: async () => options?.method === 'POST' ? {id, status:'queued'} : {id, status:state, download_url:'/api/filee/download/' + id}};}
};
vm.runInNewContext(fs.readFileSync(process.argv[2], 'utf8'), context);
(async () => {
  const file = element('filee-file'), form = element('filee-form'), target = element('filee-target'), status = element('filee-status'), download = element('filee-download');
  file.files = [{name:'test.png', size:100}]; file.listeners.change();
  assert.deepEqual(target.children.map(x => x.value), ['jpg','webp','pdf']);
  target.value = 'webp';
  await form.listeners.submit({preventDefault(){}});
  assert.equal(requests[0].url, '/api/filee/jobs');
  assert.equal(requests[0].options.headers['X-AgentHAL'], '1');
  assert.equal(requests[0].options.headers['Content-Type'], undefined);
  await scheduled.shift()();
  assert.equal(download.hidden, false);
  assert.equal(download.href, '/api/filee/download/' + id);
  assert.match(status.textContent, /hazır/i);
  file.files = [{name:'blocked.svg', size:100}]; file.listeners.change();
  assert.equal(element('filee-submit').disabled, true);
  assert.equal(download.hidden, true);
  file.files = [{name:'big.png', size:21 * 1024 * 1024}]; file.listeners.change();
  assert.match(status.textContent, /20 MiB/);
  file.files = [{name:'clip.MP4', size:100}]; file.listeners.change();
  assert.deepEqual(target.children.map(x => x.value), ['mp3']);
  state = 'error';
  await form.listeners.submit({preventDefault(){}});
  await scheduled.shift()();
  assert.equal(download.hidden, true);
  assert.match(status.textContent, /dönüştürülemedi/);
  assert.equal(element('filee-submit').disabled, false);
  console.log('Filee UI: format, size, multipart, ready, error verified');
})().catch(error => {console.error(error); process.exitCode = 1;});
