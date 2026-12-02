// Headless UI smoke test: drives Chrome/Chromium over CDP against a running local server.
// Usage: CHROME_BIN=/path/to/chrome LABEL_DATA=/path/to/data node scripts/ui-smoke.mjs
import {spawn, spawnSync} from 'node:child_process';
import {readdirSync, existsSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';

function browserPath() {
  if (process.env.CHROME_BIN) return process.env.CHROME_BIN;
  for (const command of ['chromium', 'chromium-browser', 'google-chrome', 'chrome']) {
    const result = spawnSync(command, ['--version'], {stdio: 'ignore'});
    if (!result.error) return command;
  }
  throw new Error('Chrome/Chromium not found; set CHROME_BIN');
}

const CHROME = browserPath();
const PORT = Number(process.env.CHROME_DEBUG_PORT || 9333);
const BASE = process.env.LABEL_BASE || 'http://127.0.0.1:8788';
const DATA = process.env.LABEL_DATA;
if (!DATA) throw new Error('LABEL_DATA must point to the running service data directory');

const project = readdirSync(DATA).find(name => name.startsWith('project-') && existsSync(`${DATA}/${name}/image.png`));
if (!project) throw new Error('no sample project image under ' + DATA);

const profile = join(tmpdir(), `image-labeling-chrome-${process.pid}`);
const chrome = spawn(CHROME, [
  '--headless=new', '--no-sandbox', '--disable-gpu', '--disable-dev-shm-usage',
  `--remote-debugging-port=${PORT}`, `--user-data-dir=${profile}`, 'about:blank',
], {stdio: 'ignore'});

const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));

async function debuggerUrl() {
  for (let attempt = 0; attempt < 60; attempt += 1) {
    try {
      const list = await (await fetch(`http://127.0.0.1:${PORT}/json/list`)).json();
      const page = list.find(item => item.type === 'page');
      if (page) return page.webSocketDebuggerUrl;
    } catch { /* not ready */ }
    await sleep(250);
  }
  throw new Error('chrome devtools not reachable');
}

const socket = new WebSocket(await debuggerUrl());
await new Promise(resolve => socket.addEventListener('open', resolve, {once: true}));
let nextId = 1;
const pending = new Map();
socket.addEventListener('message', event => {
  const message = JSON.parse(event.data);
  if (message.id && pending.has(message.id)) {
    pending.get(message.id)(message);
    pending.delete(message.id);
  }
});
function send(method, params = {}) {
  const id = nextId++;
  socket.send(JSON.stringify({id, method, params}));
  return new Promise(resolve => pending.set(id, resolve));
}

await send('Runtime.enable');
await send('Page.enable');
await send('Page.navigate', {url: `${BASE}/?debug=1`});
await sleep(1500);

const script = `(async () => {
  const waitFor = async (check, label, timeout = 15000) => {
    const start = Date.now();
    while (Date.now() - start < timeout) {
      const value = check();
      if (value) return value;
      await new Promise(resolve => setTimeout(resolve, 100));
    }
    throw new Error('timeout: ' + label);
  };
  const blob = await (await fetch('/api/v1/projects/${project}/image')).blob();
  const transfer = new DataTransfer();
  transfer.items.add(new File([blob], 'probe.png', {type: 'image/png'}));
  const input = document.querySelector('#imageInput');
  input.files = transfer.files;
  input.dispatchEvent(new Event('change', {bubbles: true}));
  await waitFor(() => document.querySelector('#imageInfo').textContent.includes('×'), 'image loaded');

  const revision = window.imageLabeling.store.document.revision;
  const box = (x1, y1, x2, y2) => ({space: 'pixel', format: 'xyxy', convention: 'half_open', x1, y1, x2, y2});
  const add = (id, label, category, objectType, index, bbox) => ({op: 'add', reason: 'smoke', object: {id, label, category, objectType, index, bbox, source: 'model', locked: false, active: true, createdAt: 'x', updatedAt: 'x', note: ''}});
  const proposal = {baseRevision: revision, model: 'smoke', rejected: [], messages: [], previewDocument: null, operations: [
    add('obj-c1', 'C1', 'character', null, 1, box(40, 30, 260, 470)),
    add('obj-o1', 'O1-PHONE', 'other', 'PHONE', 1, box(300, 200, 340, 260)),
    add('obj-o2', 'O2-SERVER-RACK', 'other', 'SERVER-RACK', 2, box(500, 60, 700, 420)),
  ]};
  const originalFetch = window.fetch;
  window.fetch = async (url, options) => String(url).includes('/model/proposals')
    ? new Response(JSON.stringify(proposal), {status: 200, headers: {'Content-Type': 'application/json'}})
    : originalFetch(url, options);

  document.querySelector('#initialModelButton').click();
  await waitFor(() => document.querySelectorAll('.proposal').length === 3, 'proposal cards');
  const cards = document.querySelectorAll('.proposal').length;
  const hiddenByDefault = window.imageLabeling.canvas.proposalItems().length === 0;
  const threeButtons = [...document.querySelectorAll('.proposal')].every(card => card.querySelectorAll('.button-row button').length === 3);
  const acceptAllEnabled = ![...document.querySelectorAll('#proposalList > button')].find(item => item.textContent.includes('接受全部')).disabled;
  document.querySelector('.proposal [data-toggle]').click();
  const singleVisible = window.imageLabeling.canvas.proposalItems().length === 1 && document.querySelector('.proposal [data-toggle]').textContent === '隐藏';
  document.querySelector('.proposal [data-toggle]').click();
  const singleHidden = window.imageLabeling.canvas.proposalItems().length === 0 && document.querySelector('.proposal [data-toggle]').textContent === '查看';
  document.querySelector('#proposalToggleButton').click();
  const allVisible = window.imageLabeling.canvas.proposalItems().length === 3 && document.querySelectorAll('.proposal').length === 3;
  document.querySelector('#proposalToggleButton').click();
  const allHiddenListStays = window.imageLabeling.canvas.proposalItems().length === 0 && document.querySelectorAll('.proposal').length === 3;
  document.querySelector('#proposalToggleButton').click();

  [...document.querySelectorAll('#proposalList > button')].find(item => item.textContent.includes('接受全部')).click();
  await waitFor(() => document.querySelectorAll('.proposal').length === 0, 'accept all');
  const layerNames = [...document.querySelectorAll('#layerList input.layer-rename')].map(item => item.value);

  const phoneRow = [...document.querySelectorAll('#layerList .layer-row')].find(row => (row.querySelector('input.layer-rename')?.value || '').includes('PHONE'));
  phoneRow.click();
  const filtered = document.querySelectorAll('#objectList .object-row').length;
  const scope = document.querySelector('#objectScope').textContent;
  document.querySelector('#objectList .object-row').click();
  const before = document.querySelector('#bboxX1').value;
  const bbox = document.querySelector('#bboxX1');
  bbox.value = String(Number(before) + 5);
  bbox.dispatchEvent(new Event('change', {bubbles: true}));
  const undoEnabled = !document.querySelector('#objectUndoButton').disabled;
  document.querySelector('#objectUndoButton').click();
  const restored = document.querySelector('#bboxX1').value === before;

  document.querySelector('#saveButton').click();
  await waitFor(() => document.querySelector('#saveState').textContent.includes('已保存'), 'saved');
  const xmlResponse = await fetch('/api/v1/projects/' + window.imageLabeling.store.projectId + '/xml');
  const xml = await xmlResponse.text();

  document.querySelector('#catalogButton').click();
  await waitFor(() => document.querySelector('#catalogDialog').open, 'catalog dialog');
  const catalogChips = document.querySelectorAll('#catalogChips .chip').length;
  const catalogStatus = document.querySelector('#catalogStatus').textContent;
  document.querySelector('#catalogCloseButton').click();
  const catalogClosed = !document.querySelector('#catalogDialog').open;

  document.querySelector('#modelSettingsButton').click();
  await waitFor(() => document.querySelector('#settingsDialog').open, 'settings dialog');
  const settingsEndpoint = document.querySelector('#settingEndpoint').value;
  const settingsKeyBlank = document.querySelector('#settingApiKey').value === '';
  const settingsKeyState = document.querySelector('#settingKeyState').textContent;
  document.querySelector('#settingsSaveButton').click();
  await waitFor(() => document.querySelector('#settingsMessage').textContent.includes('已保存'), 'settings saved');
  const cached = JSON.parse(localStorage.getItem('imagelabeling.modelSettings.v1') || '{}');
  document.querySelector('#settingsCloseButton').click();
  const settingsClosed = !document.querySelector('#settingsDialog').open;

  document.querySelector('#catalogButton').click();
  await waitFor(() => document.querySelector('#catalogDialog').open, 'catalog dialog reopen');
  const catalogXml = '<objectCatalog><expected category="character" minimum="1" required="true"/><expected category="other" allowAnyType="true"/></objectCatalog>';
  const transferCatalog = new DataTransfer();
  transferCatalog.items.add(new File([catalogXml], 'catalog.xml', {type: 'application/xml'}));
  const catalogInput = document.querySelector('#catalogXmlInput');
  catalogInput.files = transferCatalog.files;
  catalogInput.dispatchEvent(new Event('change', {bubbles: true}));
  await waitFor(() => document.querySelectorAll('#catalogChips .chip').length === 2, 'imported catalog');
  const importedCatalogChips = document.querySelectorAll('#catalogChips .chip').length;
  const importedCatalogStatus = document.querySelector('#catalogStatus').textContent;
  document.querySelector('#catalogCloseButton').click();

  window.fetch = originalFetch;
  return JSON.stringify({hiddenByDefault, threeButtons, acceptAllEnabled, singleVisible, singleHidden, allVisible, allHiddenListStays, cards, layerNames, filtered, scope, undoEnabled, restored, saveState: document.querySelector('#saveState').textContent, xmlStatus: xmlResponse.status, saved: xml.includes('<annotation'), catalogChips, catalogStatus, catalogClosed, importedCatalogChips, importedCatalogStatus, settingsEndpoint, settingsKeyBlank, settingsKeyState, cacheEndpoint: cached.endpoint || '', cacheModel: cached.model || '', cacheHasApiKey: Object.hasOwn(cached, 'apiKey'), settingsClosed});
})()`;

const result = await send('Runtime.evaluate', {expression: script, awaitPromise: true, returnByValue: true});
if (result.result?.exceptionDetails) {
  console.error(JSON.stringify(result.result.exceptionDetails).slice(0, 1200));
  process.exitCode = 1;
} else {
  console.log(result.result?.result?.value);
}
socket.close();
chrome.kill('SIGKILL');
