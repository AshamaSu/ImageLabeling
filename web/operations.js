import {layerId, layerKey} from './layers.js';

export function applyOperations(document, operations) {
  const result = structuredClone(document);
  const byId = new Map(result.objects.map(item => [item.id, item]));
  for (const operation of operations) {
    if (operation.op === 'add') {
      const item = structuredClone(operation.object);
      if (!item.layerRef) item.layerRef = layerId(layerKey(item));
      result.objects.push(item);
      byId.set(item.id, result.objects.at(-1));
      continue;
    }
    const item = byId.get(operation.objectId);
    if (!item) throw new Error(`对象 ${operation.objectId} 不存在`);
    if (operation.op === 'update') Object.assign(item, structuredClone(operation.patch));
    else if (operation.op === 'delete') item.active = false;
    else if (operation.op === 'relabel') {
      Object.assign(item, structuredClone(operation.identity));
      item.layerRef = layerId(layerKey(item));
    } else if (operation.op === 'move_layer') item.layerRef = operation.layerId;
    else throw new Error(`不支持操作 ${operation.op}`);
  }
  return result;
}
