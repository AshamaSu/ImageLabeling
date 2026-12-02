const ORDER = ['scene', 'character', 'head', 'hand', 'clothing', 'shoe', 'other'];
const COLORS = {scene: '#4F7CAC', character: '#D1495B', head: '#F18F01', hand: '#FFB000', clothing: '#7A5195', shoe: '#2CA58D'};
const OTHER_COLORS = ['#00A6A6', '#8E6C88', '#C47E3A', '#5B8E7D', '#9A7B4F', '#6A7BA2', '#B5546E', '#4C8C9E'];

export function normalizeType(value) {
  return String(value || '').toUpperCase().replace(/[^A-Z0-9-]/g, '-').replace(/-{2,}/g, '-').replace(/^-|-$/g, '').slice(0, 32);
}
export function layerKey(object) {
  if ((object.category || 'other') === 'other') return 'other:' + (normalizeType(object.objectType) || 'OBJECT');
  return object.category;
}
export function layerId(key) { return 'layer-' + key.replace(':', '-').toLowerCase(); }
export function layerLabel(key) { return key.replace(':', ' · '); }
function colorFor(key) {
  if (key.startsWith('other:')) {
    let digest = 0;
    for (const char of key) digest += char.codePointAt(0);
    return OTHER_COLORS[digest % OTHER_COLORS.length];
  }
  return COLORS[key] || '#64748b';
}
function orderOf(key) {
  const name = key.split(':')[0];
  return [ORDER.indexOf(name) === -1 ? ORDER.length : ORDER.indexOf(name), key];
}
function isCustom(id) { return String(id || '').startsWith('layer-custom-'); }

export function syncLayers(document) {
  const existing = new Map((document.layers || []).filter(layer => layer && layer.id).map(layer => [layer.id, layer]));
  const keys = new Map();
  for (const item of document.objects || []) {
    if (item.active === false) continue;
    const derived = layerKey(item);
    const current = item.layerRef;
    const pinned = current && existing.has(current) && isCustom(current);
    const target = pinned ? current : layerId(derived);
    item.layerRef = target;
    keys.set(target, derived);
  }
  for (const [id, layer] of existing) if (isCustom(id)) keys.set(id, layer.key || layer.name || 'custom');
  if (!keys.size) keys.set('layer-unassigned', 'unassigned');
  const ordered = [...keys.entries()].sort((a, b) => {
    const [oa, ka] = orderOf(a[1]);
    const [ob, kb] = orderOf(b[1]);
    return oa - ob || ka.localeCompare(kb);
  });
  document.layers = ordered.map(([id, key], index) => {
    const old = existing.get(id) || {};
    return {
      id,
      name: old.name || layerLabel(key),
      order: index + 1,
      visible: old.visible !== false,
      locked: !!old.locked,
      color: old.color || colorFor(key),
      opacity: old.opacity ?? 1,
    };
  });
  return document;
}

export function firstEditableLayer(document) {
  const layers = [...(document.layers || [])].sort((a, b) => a.order - b.order);
  return layers.find(layer => layer.visible && !layer.locked) || layers[0] || null;
}
