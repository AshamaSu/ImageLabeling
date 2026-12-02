import * as api from './api.js';
import {Store, nextLabel} from './state.js';
import {AnnotationCanvas} from './canvas.js';
import {applyOperations} from './operations.js';
import {CATEGORIES, parseLabel} from './labels.js';
import {syncLayers, firstEditableLayer, layerLabel} from './layers.js';
import {$, $$, uid, download, escapeHtml} from './utils.js';

let pendingCatalog = null;
const store = new Store(renderAll);
const canvas = new AnnotationCanvas($('#canvas'), $('#canvasHost'), store);

function toast(message, error = false) {
  $('#saveState').textContent = message;
  $('#saveState').style.color = error ? '#b42318' : '';
}

function showError(title, message, issues = []) {
  $('#errorTitle').textContent = title;
  const lines = [message, ...issues.slice(0, 6).map(item => `• ${item.code}: ${item.message}`)];
  $('#errorBody').innerHTML = lines.map(line => `<div>${escapeHtml(line)}</div>`).join('');
  $('#errorBanner').classList.remove('hidden');
}

function hideError() { $('#errorBanner').classList.add('hidden'); }

function edit(summary, mutator) {
  store.transact(summary, document => {
    mutator(document);
    syncLayers(document);
  });
}

function switchTab(name) {
  $$('[data-tab]').forEach(button => button.classList.toggle('active', button.dataset.tab === name));
  $$('.tab-content').forEach(section => section.classList.add('hidden'));
  $('#' + name + 'Tab').classList.remove('hidden');
}

function newObject(bbox) {
  const category = 'character';
  const selected = store.selectedLayer ? store.layer(store.selectedLayer) : null;
  const layer = selected && selected.id.startsWith('layer-custom-') ? selected : firstEditableLayer(store.document);
  return {
    id: uid(), label: nextLabel(store.document, category), category,
    index: store.document.objects.filter(item => item.category === category).length + 1,
    layerRef: layer?.id, bbox: {space: 'pixel', format: 'xyxy', convention: 'half_open', ...bbox},
    source: 'manual', locked: false, active: true, note: '',
    createdAt: new Date().toISOString(), updatedAt: new Date().toISOString(),
  };
}

async function openImage(file) {
  try {
    hideError();
    const result = await api.createProject(file, pendingCatalog);
    $('#categoryFilter').value = '';
    store.load(result.projectId, result.document);
    await canvas.loadImage(`/api/v1/projects/${result.projectId}/image`);
    $('#emptyHint').classList.add('hidden');
    toast('图片已打开，未保存');
  } catch (error) { showError('打开图片失败', error.message); }
}

function renderAll() {
  const ready = !!store.document;
  for (const id of ['exportXmlButton', 'exportButton', 'validateButton', 'initialModelButton', 'chatModelButton']) $('#' + id).disabled = !ready;
  $('#undoButton').disabled = !store.undoStack.length;
  $('#redoButton').disabled = !store.redoStack.length;
  $('#saveState').textContent = ready ? (store.dirty ? '有未保存修改' : `已保存 revision ${store.document.revision}`) : '未打开图片';
  renderLayers();
  renderObjects();
  renderInspector();
  renderProposal();
  canvas.render();
  const fileName = ready ? store.document.image.fileName : '—';
  $('#canvasFileName').textContent = fileName;
  $('#canvasFileName').title = ready ? fileName : '';
  if (ready) {
    $('#imageInfo').textContent = `${store.document.image.fileName} · ${store.document.image.width}×${store.document.image.height}`;
    const selected = store.selectedObject();
    $('#bboxInfo').textContent = selected
      ? `bbox: ${selected.bbox.x1}, ${selected.bbox.y1}, ${selected.bbox.x2}, ${selected.bbox.y2} · ${selected.bbox.x2 - selected.bbox.x1}×${selected.bbox.y2 - selected.bbox.y1}`
      : 'bbox: —';
  }
}

function renderLayers() {
  const root = $('#layerList');
  root.innerHTML = '';
  const layers = store.document?.layers || [];
  $('#hideAllLayersButton').disabled = !layers.length || layers.every(layer => !layer.visible);
  $('#showAllLayersButton').disabled = !layers.length || layers.every(layer => layer.visible);
  if (!store.document) return;
  const counts = new Map();
  for (const item of store.document.objects) if (item.active !== false) counts.set(item.layerRef, (counts.get(item.layerRef) || 0) + 1);
  if (store.selectedLayer && !store.layer(store.selectedLayer)) store.selectedLayer = null;
  for (const layer of [...layers].sort((a, b) => a.order - b.order)) {
    const row = document.createElement('div');
    row.className = 'layer-row' + (store.selectedLayer === layer.id ? ' active-layer' : '');
    row.title = '点击筛选该图层对象，再次点击取消筛选';
    row.innerHTML = `<span class="swatch layer-color" style="background:${layer.color}"></span><input class="layer-visible" type="checkbox" ${layer.visible ? 'checked' : ''} title="可见"><button class="layer-lock" type="button" title="${layer.locked ? '解锁' : '锁定'}">${layer.locked ? '锁' : '开'}</button><input class="layer-rename" type="text" value="${escapeHtml(layer.name)}"><small class="muted layer-count">${counts.get(layer.id) || 0}</small>`;
    row.onclick = event => {
      if (event.target.closest('input,button')) return;
      store.selectLayer(store.selectedLayer === layer.id ? null : layer.id);
    };
    const visible = row.querySelector('.layer-visible');
    const lock = row.querySelector('.layer-lock');
    const name = row.querySelector('.layer-rename');
    visible.onclick = event => event.stopPropagation();
    visible.onchange = () => {
      if (!visible.checked && store.selectedLayer === layer.id) store.selectedLayer = null;
      edit('切换图层可见', document => { document.layers.find(item => item.id === layer.id).visible = visible.checked; });
    };
    lock.onclick = event => {
      event.stopPropagation();
      edit('切换图层锁定', document => { const target = document.layers.find(item => item.id === layer.id); target.locked = !target.locked; });
    };
    name.onclick = event => event.stopPropagation();
    name.onchange = () => edit('重命名图层', document => { document.layers.find(item => item.id === layer.id).name = name.value.trim() || layer.name; });
    root.append(row);
  }
}

function renderObjects() {
  const root = $('#objectList');
  root.innerHTML = '';
  if (!store.document) return;
  const category = $('#categoryFilter').value;
  const scope = store.selectedLayer ? store.layer(store.selectedLayer) : null;
  $('#objectScope').textContent = scope ? `· ${layerLabel(scope.name)} (${store.document.objects.filter(item => item.active !== false && item.layerRef === scope.id).length})` : '';
  const items = store.document.objects.filter(item =>
    item.active !== false &&
    (!scope || item.layerRef === scope.id) &&
    (!category || item.category === category));
  if (!items.length) {
    root.innerHTML = '<p class="muted">当前筛选下没有对象。</p>';
    return;
  }
  for (const item of items) {
    const row = document.createElement('div');
    row.className = 'object-row' + (store.selected.includes(item.id) ? ' selected' : '');
    const color = store.layer(item.layerRef)?.color || '#64748b';
    row.innerHTML = `<span class="swatch" style="background:${color}"></span><span>${escapeHtml(item.label)}</span><small>${escapeHtml(item.category)}</small>`;
    row.onclick = event => store.select(event.ctrlKey ? [...new Set([...store.selected, item.id])] : [item.id]);
    root.append(row);
  }
}

function renderInspector() {
  const item = store.selectedObject();
  $('#objectForm').classList.toggle('hidden', !item);
  $('#selectionHint').classList.toggle('hidden', !!item);
  if (!store.document) return;
  $('#objectLayer').value = item ? (store.layer(item.layerRef)?.name || '') : '';
  $('#objectParent').innerHTML = '<option value="">无</option>' + store.document.objects
    .filter(candidate => candidate.category === 'character' && candidate.active !== false)
    .map(candidate => `<option value="${candidate.id}">${candidate.label}</option>`).join('');
  if (!item) return;
  $('#objectLabel').value = item.label;
  $('#objectCategory').value = item.category;
  $('#objectParent').value = item.parentRef || '';
  $('#objectLayer').value = item.layerRef;
  for (const key of ['X1', 'Y1', 'X2', 'Y2']) $('#bbox' + key).value = item.bbox[key.toLowerCase()];
  $('#objectNote').value = item.note || '';
  $('#objectLocked').checked = !!item.locked;
}

function removeProposalOperations(operations) {
  const proposal = store.proposal;
  if (!proposal) return;
  const current = proposal.operations[store.proposalPick];
  const oldPick = store.proposalPick;
  proposal.operations = proposal.operations.filter(candidate => !operations.includes(candidate));
  if (!proposal.operations.length) store.proposalPick = -1;
  else if (current && proposal.operations.includes(current)) store.proposalPick = proposal.operations.indexOf(current);
  else store.proposalPick = Math.min(Math.max(oldPick, 0), proposal.operations.length - 1);
}

function renderProposal() {
  const root = $('#proposalList');
  const toolbar = $('#proposalToolbar');
  root.innerHTML = '';
  const proposal = store.proposal;
  if (!proposal) {
    toolbar.classList.add('hidden');
    return;
  }
  if (proposal.baseRevision !== store.document.revision) {
    toolbar.classList.add('hidden');
    root.innerHTML = '<div class="issues error">当前文档已变化，建议已过期，请重新生成。</div>';
    return;
  }
  const total = proposal.operations.length;
  const visible = proposal.operations.filter(operation => store.isProposalVisible(operation)).length;
  toolbar.classList.remove('hidden');
  const toggle = $('#proposalToggleButton');
  const allVisible = total > 0 && visible === total;
  toggle.textContent = allVisible ? `隐藏建议 (${total})` : `显示建议 (${total})`;
  toggle.disabled = total === 0;
  $('#proposalProgress').textContent = total ? `Canvas 已显示 ${visible}/${total} 个建议框` : '';
  if (!total) {
    root.innerHTML = '<div class="notice">没有待确认的合法建议。</div>';
    for (const rejected of proposal.rejected || []) {
      const div = document.createElement('div');
      div.className = 'issues error';
      div.textContent = `已拒绝模型操作：${rejected.reason}`;
      root.append(div);
    }
    return;
  }
  const header = document.createElement('div');
  header.className = 'proposal-head';
  header.innerHTML = `<strong>待确认建议 ${total} 项</strong><span class="muted">清单始终显示；全局按钮控制全部框，卡片首按钮控制单框</span>`;
  root.append(header);
  const all = document.createElement('button');
  all.className = 'primary';
  all.textContent = '接受全部合法建议';
  all.onclick = () => acceptProposal([...proposal.operations]);
  root.append(all);
  proposal.operations.forEach((operation, index) => {
    const card = document.createElement('div');
    const boxVisible = store.isProposalVisible(operation);
    card.className = 'proposal' + (store.proposalPick === index ? ' picked' : '');
    const target = operation.op === 'add' ? operation.object : store.document.objects.find(item => item.id === operation.objectId);
    const kind = {add: '新增', update: '调整框', delete: '删除', relabel: '改标签', move_layer: '换图层'}[operation.op] || operation.op;
    const confidence = operation.confidence != null ? ` · 置信度 ${(operation.confidence * 100).toFixed(0)}%` : '';
    card.innerHTML = `<div class="proposal-title"><span class="badge">${kind}</span><strong>${escapeHtml(target?.label || operation.objectId || '')}</strong><small class="muted">${escapeHtml(target?.category || '')}${confidence}</small></div><p class="proposal-reason">${escapeHtml(operation.reason || '')}</p><div class="button-row"><button type="button" data-toggle>${boxVisible ? '隐藏' : '查看'}</button><button type="button" data-accept>接受</button><button type="button" data-reject>拒绝</button></div>`;
    card.querySelector('[data-toggle]').onclick = () => {
      store.setProposalVisible(operation, !boxVisible);
      store.proposalPick = index;
      if (!boxVisible && target?.id && operation.op !== 'add') canvas.focusObject(target.id);
      store.emit();
    };
    card.onmouseenter = () => { store.proposalPick = index; canvas.render(); card.classList.add('hover'); };
    card.onmouseleave = () => card.classList.remove('hover');
    card.onclick = event => {
      if (event.target.closest('button')) return;
      store.proposalPick = index;
      if (target?.id && operation.op !== 'add') canvas.focusObject(target.id);
      else store.emit();
    };
    card.querySelector('[data-accept]').onclick = () => acceptProposal([operation]);
    card.querySelector('[data-reject]').onclick = () => { removeProposalOperations([operation]); store.emit(); };
    root.append(card);
  });
  for (const rejected of proposal.rejected || []) {
    const div = document.createElement('div');
    div.className = 'issues error';
    div.textContent = `已拒绝模型操作：${rejected.reason}`;
    root.append(div);
  }
}

function acceptProposal(operations) {
  try {
    const next = applyOperations(store.document, operations);
    syncLayers(next);
    store.transact('确认模型建议', document => Object.assign(document, next));
    removeProposalOperations(operations);
    store.emit();
    toast(`已接受 ${operations.length} 项建议，未保存`);
  } catch (error) { showError('接受建议失败', error.message); }
}

$('#proposalToggleButton').onclick = () => {
  if (!store.proposal) return;
  const operations = store.proposal.operations;
  const allVisible = operations.length > 0 && operations.every(operation => store.isProposalVisible(operation));
  store.setAllProposalsVisible(!allVisible);
  switchTab('model');
  store.emit();
};

function saveError(error) {
  if (error.issues?.length) {
    showError('保存失败：文档校验未通过', error.message, error.issues);
    switchTab('validation');
    showValidation({valid: false, issues: error.issues});
  } else {
    showError('保存失败', error.message);
  }
  toast('保存失败', true);
}

$('#imageInput').onchange = event => event.target.files[0] && openImage(event.target.files[0]);
let defaultCatalog = null;

async function ensureDefaultCatalog() {
  if (!defaultCatalog) defaultCatalog = (await api.defaultCatalog()).expected;
  return defaultCatalog;
}

function activeCatalog() {
  if (store.document?.expectedCatalog?.length) return store.document.expectedCatalog;
  return pendingCatalog || defaultCatalog || [];
}

function renderCatalogDialog() {
  const active = activeCatalog();
  $('#catalogChips').innerHTML = active
    .map(item => `<span class="chip">${escapeHtml(item.category)}${item.discoverAll ? ' · 全部可见' : ''}</span>`)
    .join('');
  if (pendingCatalog) {
    $('#catalogStatus').textContent = store.document
      ? `已导入并应用自定义检测清单（${pendingCatalog.length} 类）。`
      : `已导入自定义检测清单（${pendingCatalog.length} 类），打开图片后生效。`;
  } else {
    $('#catalogStatus').textContent = '当前使用默认检测系列。';
  }
}

async function openCatalogDialog() {
  try {
    await ensureDefaultCatalog();
    renderCatalogDialog();
    $('#catalogDialog').showModal();
  } catch (error) { showError('读取检测清单失败', error.message); }
}

$('#catalogButton').onclick = openCatalogDialog;
$('#catalogCloseButton').onclick = () => $('#catalogDialog').close();
$('#catalogDownloadTemplate').onclick = () => download('/api/v1/catalog/template', 'object-catalog-template.xml');
$('#catalogUseDefault').onclick = async () => {
  try {
    const expected = await ensureDefaultCatalog();
    pendingCatalog = null;
    if (store.document) edit('使用默认检测清单', document => { document.expectedCatalog = structuredClone(expected); });
    renderCatalogDialog();
    $('#catalogStatus').textContent = '已切换为默认检测系列。';
  } catch (error) { showError('切换检测清单失败', error.message); }
};
$('#catalogXmlInput').onchange = async event => {
  const file = event.target.files[0];
  if (!file) return;
  try {
    const {expected} = await api.parseCatalog(await file.text());
    pendingCatalog = expected;
    if (store.document) edit('导入检测清单', document => { document.expectedCatalog = structuredClone(expected); });
    renderCatalogDialog();
    $('#catalogStatus').textContent = store.document
      ? `已导入并应用自定义检测清单（${expected.length} 类），未保存。`
      : `已导入自定义检测清单（${expected.length} 类），打开图片后生效。`;
  } catch (error) { showError('检测清单无效', error.message); }
  event.target.value = '';
};
$('#xmlInput').onchange = async event => {
  if (!store.projectId) return toast('请先打开对应原图', true);
  try {
    const result = await api.importXml(store.projectId, await event.target.files[0].text());
    $('#categoryFilter').value = '';
    store.load(store.projectId, result.document);
    store.markImported();
    await canvas.loadImage(`/api/v1/projects/${store.projectId}/image`);
    showValidation(result.validation);
    toast('XML 已载入');
  } catch (error) { showError('导入 XML 失败', error.message); }
};
$('#exportXmlButton').onclick = async () => {
  try {
    hideError();
    syncLayers(store.document);
    const result = await api.saveDocument(store.projectId, store.document, 'Export annotation XML');
    store.markSaved(result.document);
    showValidation(result.validation);
    let blob;
    try { blob = await api.downloadXml(store.projectId); }
    catch (error) { showError('导出标注 XML 失败（下载阶段）', error.message, error.issues); return; }
    download(URL.createObjectURL(blob), `${store.document.image.fileName.replace(/\.[^.]+$/, '')}.xml`);
    toast(`标注 XML 已导出 revision ${result.document.revision}`);
  } catch (error) { saveError(error); }
};
$('#exportButton').onclick = async () => {
  try {
    hideError();
    syncLayers(store.document);
    const result = await api.exportPng(store.projectId, store.document);
    const blob = await api.downloadFile(result.url);
    download(URL.createObjectURL(blob), result.fileName);
    toast('可见层 PNG 已导出');
  } catch (error) {
    if (error.issues?.length) { showError('导出可见层 PNG 失败', error.message, error.issues); switchTab('validation'); showValidation({valid: false, issues: error.issues}); }
    else showError('导出可见层 PNG 失败', error.message);
  }
};
$('#undoButton').onclick = () => store.undo();
$('#redoButton').onclick = () => {
  const summary = store.redoStack.at(-1)?.summary || '上一步操作';
  if (store.redoStack.length && confirm(`确认重做“${summary}”？`)) store.redo();
};
$('#errorClose').onclick = hideError;
$('#fitButton').onclick = () => canvas.fit();
$('#oneToOneButton').onclick = () => canvas.oneToOne();
$$('[data-tool]').forEach(button => button.onclick = () => {
  $$('[data-tool]').forEach(candidate => candidate.classList.remove('active'));
  button.classList.add('active');
  store.tool = button.dataset.tool;
});
canvas.canvas.addEventListener('bboxcreate', event => {
  edit('创建 bbox', document => {
    const item = newObject(event.detail);
    document.objects.push(item);
    queueMicrotask(() => store.select([item.id]));
  });
});
canvas.canvas.addEventListener('proposalpick', event => {
  store.proposalPick = event.detail.index;
  renderProposal();
  canvas.render();
});
canvas.canvas.addEventListener('keydown', event => {
  if (!store.selected.length || !['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown', 'Delete'].includes(event.key)) return;
  event.preventDefault();
  if (event.key === 'Delete') return deleteSelected();
  const amount = event.shiftKey ? 10 : 1;
  const dx = event.key === 'ArrowLeft' ? -amount : event.key === 'ArrowRight' ? amount : 0;
  const dy = event.key === 'ArrowUp' ? -amount : event.key === 'ArrowDown' ? amount : 0;
  edit('像素微调', document => {
    for (const id of store.selected) {
      const item = document.objects.find(candidate => candidate.id === id);
      const layer = document.layers.find(candidate => candidate.id === item?.layerRef);
      if (!item || item.locked || layer?.locked) continue;
      const width = item.bbox.x2 - item.bbox.x1;
      const height = item.bbox.y2 - item.bbox.y1;
      const x1 = Math.max(0, Math.min(document.image.width - width, item.bbox.x1 + dx));
      const y1 = Math.max(0, Math.min(document.image.height - height, item.bbox.y1 + dy));
      Object.assign(item.bbox, {x1, y1, x2: x1 + width, y2: y1 + height});
    }
  });
});

function applyInspector() {
  const id = store.selected[0];
  if (!id) return;
  try {
    const parsed = parseLabel($('#objectLabel').value.trim());
    const parentRef = $('#objectParent').value || null;
    edit('修改对象属性', document => {
      const item = document.objects.find(candidate => candidate.id === id);
      Object.assign(item, {
        label: $('#objectLabel').value.trim(), category: $('#objectCategory').value,
        index: parsed.index, subIndex: parsed.subIndex, objectType: parsed.objectType,
        parentRef, note: $('#objectNote').value,
        locked: $('#objectLocked').checked, updatedAt: new Date().toISOString(),
        bbox: {...item.bbox, x1: +$('#bboxX1').value, y1: +$('#bboxY1').value, x2: +$('#bboxX2').value, y2: +$('#bboxY2').value},
      });
    });
    toast('属性已更新，可撤销');
  } catch (error) { showError('属性无效', error.message); }
}
$('#objectForm').onsubmit = event => { event.preventDefault(); applyInspector(); };
for (const key of ['X1', 'Y1', 'X2', 'Y2']) {
  $('#bbox' + key).addEventListener('change', () => applyInspector());
}
$('#objectLocked').addEventListener('change', () => applyInspector());
$('#objectNote').addEventListener('change', () => applyInspector());

function deleteSelected() {
  if (!store.selected.length) return;
  edit('删除对象', document => document.objects.forEach(item => { if (store.selected.includes(item.id)) item.active = false; }));
  store.select([]);
}
$('#deleteButton').onclick = deleteSelected;
$('#duplicateButton').onclick = () => {
  const source = store.selectedObject();
  if (!source) return;
  edit('复制对象', document => {
    const copy = structuredClone(source);
    copy.id = uid();
    copy.label = nextLabel(document, copy.category, copy.parentRef, copy.objectType);
    copy.index = parseLabel(copy.label).index;
    copy.bbox = {...copy.bbox, x1: copy.bbox.x1 + 1, y1: copy.bbox.y1 + 1, x2: copy.bbox.x2 + 1, y2: copy.bbox.y2 + 1};
    document.objects.push(copy);
    queueMicrotask(() => store.select([copy.id]));
  });
};
$('#hideAllLayersButton').onclick = () => {
  if (!store.document || store.document.layers.every(layer => !layer.visible)) return;
  store.selectedLayer = null;
  edit('隐藏全部图层', document => document.layers.forEach(layer => { layer.visible = false; }));
};
$('#showAllLayersButton').onclick = () => {
  if (!store.document || store.document.layers.every(layer => layer.visible)) return;
  edit('显示全部图层', document => document.layers.forEach(layer => { layer.visible = true; }));
};
$('#addLayerButton').onclick = () => {
  if (!store.document) return;
  const name = prompt('新图层名称', 'custom');
  if (!name) return;
  edit('新建图层', document => document.layers.push({id: uid('layer-custom'), name, order: document.layers.length + 1, visible: true, locked: false, color: '#64748b', opacity: 1}));
};
$('#categoryFilter').onchange = renderObjects;
$$('[data-tab]').forEach(button => button.onclick = () => switchTab(button.dataset.tab));

async function runValidation() {
  if (!store.document) return;
  try {
    syncLayers(store.document);
    showValidation(await api.validateDocument(store.document));
    switchTab('validation');
  } catch (error) { showError('校验失败', error.message); }
}
function showValidation(result) {
  const root = $('#validationList');
  root.innerHTML = '';
  const errors = result.issues.filter(item => item.severity === 'error');
  $('#validationState').textContent = result.valid ? '校验通过' : `${errors.length} 个错误`;
  for (const item of result.issues) {
    const div = document.createElement('div');
    div.className = `issues ${item.severity}`;
    div.innerHTML = `<strong>${escapeHtml(item.code)}</strong><br>${escapeHtml(item.message)}<br><small>${escapeHtml(item.path)}</small>`;
    root.append(div);
  }
  if (!result.issues.length) root.innerHTML = '<div class="issues info">未发现问题。</div>';
}
$('#validateButton').onclick = runValidation;

async function callModel(mode) {
  if (!store.document) return;
  try {
    hideError();
    toast('模型请求中…');
    const proposal = await api.requestProposal(store.projectId, store.document, mode, $('#chatInstruction').value, true);
    store.setProposal(proposal);
    switchTab('model');
    store.emit();
    toast(`收到 ${proposal.operations.length} 项待确认建议，可显示全部建议框或逐项查看`);
  } catch (error) { showError('模型请求失败', error.message); toast('模型请求失败', true); }
}
$('#initialModelButton').onclick = () => callModel('initial');
$('#chatModelButton').onclick = () => callModel('chat');

for (const category of CATEGORIES) {
  $('#objectCategory').insertAdjacentHTML('beforeend', `<option value="${category}">${category}</option>`);
  $('#categoryFilter').insertAdjacentHTML('beforeend', `<option value="${category}">${category}</option>`);
}

function settingsMessage(text, error = false) {
  const box = $('#settingsMessage');
  box.textContent = text;
  box.classList.remove('hidden');
  box.style.borderColor = error ? '#fda29b' : '#abefc6';
  box.style.background = error ? '#fff4f2' : '#ecfdf3';
  box.style.color = error ? '#7a271a' : '#05603a';
}

const SETTINGS_CACHE_KEY = 'imagelabeling.modelSettings.v1';

function readSettingsCache() {
  try {
    const value = JSON.parse(localStorage.getItem(SETTINGS_CACHE_KEY) || 'null');
    if (!value || typeof value !== 'object') return null;
    // Migrate old versions that stored the API key in localStorage.
    if ('apiKey' in value) {
      delete value.apiKey;
      localStorage.setItem(SETTINGS_CACHE_KEY, JSON.stringify(value));
    }
    return value;
  } catch { return null; }
}

function writeSettingsCache(state) {
  const payload = {
    endpoint: state.endpoint,
    model: state.model,
    timeoutSeconds: state.timeoutSeconds,
    remoteEnabled: !!state.remoteEnabled,
  };
  try { localStorage.setItem(SETTINGS_CACHE_KEY, JSON.stringify(payload)); } catch { /* private mode */ }
}

function fillSettings(state) {
  $('#settingEndpoint').value = state.endpoint;
  $('#settingModel').value = state.model;
  $('#settingTimeout').value = state.timeoutSeconds;
  $('#settingRemote').checked = !!state.remoteEnabled;
  $('#settingApiKey').value = '';
  $('#settingKeyState').textContent = state.apiKeySet ? `当前已保存密钥：${state.apiKeyMask}` : '当前未保存密钥';
}

async function refreshModelStatus() {
  try {
    const info = await api.modelStatus();
    $('#modelStatus').textContent = info.configured
      ? `模型：${info.model} · ${info.endpointHost} · 远端调用${info.remoteEnabled ? '已启用' : '已禁用'}`
      : '模型未配置；请点击顶部“模型设置”填写 endpoint 和 API Key。';
  } catch (error) { $('#modelStatus').textContent = error.message; }
}

async function openSettings() {
  try {
    $('#settingsMessage').classList.add('hidden');
    const state = await api.modelSettings();
    const cache = readSettingsCache();
    fillSettings(cache ? {
      ...state,
      endpoint: cache.endpoint || state.endpoint,
      model: cache.model || state.model,
      timeoutSeconds: cache.timeoutSeconds || state.timeoutSeconds,
      remoteEnabled: cache.remoteEnabled ?? state.remoteEnabled,
    } : state);
    $('#settingsDialog').showModal();
  } catch (error) { showError('读取模型设置失败', error.message); }
}

async function persistSettings(extra = {}) {
  const payload = {
    endpoint: $('#settingEndpoint').value.trim(),
    model: $('#settingModel').value.trim(),
    timeoutSeconds: Number($('#settingTimeout').value || 180),
    remoteEnabled: $('#settingRemote').checked,
    ...extra,
  };
  if (!extra.clearApiKey && $('#settingApiKey').value.trim()) payload.apiKey = $('#settingApiKey').value.trim();
  const state = await api.saveModelSettings(payload);
  fillSettings(state);
  writeSettingsCache(state);
  await refreshModelStatus();
  return state;
}

async function hydrateSettingsFromCache() {
  const cache = readSettingsCache();
  if (!cache || !cache.endpoint) return;
  try {
    const state = await api.modelSettings();
    const saved = await api.saveModelSettings({
      endpoint: cache.endpoint,
      model: cache.model || state.model,
      timeoutSeconds: cache.timeoutSeconds || state.timeoutSeconds,
      remoteEnabled: cache.remoteEnabled ?? state.remoteEnabled,
    });
    writeSettingsCache(saved);
  } catch { /* server settings remain authoritative */ }
}

$('#modelSettingsButton').onclick = openSettings;
$('#settingsCloseButton').onclick = () => $('#settingsDialog').close();
$('#settingsForm').onsubmit = async event => {
  event.preventDefault();
  try { await persistSettings(); settingsMessage('已保存。新的 endpoint / 密钥将在下一次模型请求生效。'); }
  catch (error) { settingsMessage(error.message, true); }
};
$('#settingsTestButton').onclick = async () => {
  try {
    settingsMessage('正在保存并测试连接…');
    await persistSettings();
    const result = await api.testModel();
    settingsMessage(`连接成功：${result.model} 返回“${result.reply || 'OK'}”`);
  } catch (error) { settingsMessage(`连接失败：${error.message}`, true); }
};
$('#settingsClearKeyButton').onclick = async () => {
  if (!confirm('确定清除已保存的 API Key？')) return;
  try { await persistSettings({clearApiKey: true}); settingsMessage('API Key 已清除。'); }
  catch (error) { settingsMessage(error.message, true); }
};

hydrateSettingsFromCache().finally(refreshModelStatus);

window.addEventListener('beforeunload', event => {
  if (store.dirty) { event.preventDefault(); event.returnValue = ''; }
});

if (new URLSearchParams(location.search).has('debug')) window.imageLabeling = {store, canvas};
