const COLORS = {scene: '#4F7CAC', character: '#D1495B', head: '#F18F01', hand: '#FFB000', clothing: '#7A5195', shoe: '#2CA58D', other: '#00A6A6'};
const PREVIEW = '#0ea5e9';

export class AnnotationCanvas {
  constructor(canvas, host, store) {
    this.canvas = canvas;
    this.host = host;
    this.ctx = canvas.getContext('2d');
    this.store = store;
    this.image = null;
    this.zoom = 1;
    this.pan = {x: 0, y: 0};
    this.drag = null;
    this.handle = 8;
    this.bind();
    new ResizeObserver(() => this.resize()).observe(host);
  }

  async loadImage(url) {
    const image = new Image();
    image.src = url;
    await image.decode();
    this.image = image;
    this.fit();
    this.render();
  }

  resize() {
    const rect = this.host.getBoundingClientRect();
    this.canvas.width = Math.max(1, Math.round(rect.width));
    this.canvas.height = Math.max(1, Math.round(rect.height));
    this.render();
  }

  fit() {
    if (!this.image) return;
    this.resize();
    this.zoom = Math.min(this.canvas.width / this.image.width, this.canvas.height / this.image.height) * 0.94;
    this.pan = {x: (this.canvas.width - this.image.width * this.zoom) / 2, y: (this.canvas.height - this.image.height * this.zoom) / 2};
    this.render();
  }

  oneToOne() {
    if (!this.image) return;
    this.zoom = 1;
    this.pan = {x: (this.canvas.width - this.image.width) / 2, y: (this.canvas.height - this.image.height) / 2};
    this.render();
  }

  imagePoint(event) {
    const rect = this.canvas.getBoundingClientRect();
    return {x: (event.clientX - rect.left - this.pan.x) / this.zoom, y: (event.clientY - rect.top - this.pan.y) / this.zoom};
  }

  screenRect(bbox) {
    return {x: this.pan.x + bbox.x1 * this.zoom, y: this.pan.y + bbox.y1 * this.zoom, w: (bbox.x2 - bbox.x1) * this.zoom, h: (bbox.y2 - bbox.y1) * this.zoom};
  }

  visibleObjects() {
    if (!this.store.document) return [];
    const layers = new Map(this.store.document.layers.map(layer => [layer.id, layer]));
    return this.store.document.objects.filter(item => item.active !== false && layers.get(item.layerRef)?.visible !== false);
  }

  focusObject(id) {
    const item = this.store.document?.objects.find(candidate => candidate.id === id);
    if (!item || !this.image) return;
    this.pan = {x: this.canvas.width / 2 - (item.bbox.x1 + item.bbox.x2) / 2 * this.zoom, y: this.canvas.height / 2 - (item.bbox.y1 + item.bbox.y2) / 2 * this.zoom};
    this.render();
  }

  proposalItems() {
    const proposal = this.store.proposal;
    if (!proposal || proposal.baseRevision !== this.store.document?.revision) return [];
    const byId = new Map(this.store.document.objects.map(item => [item.id, item]));
    return proposal.operations.map((operation, index) => {
      if (operation.op === 'add') {
        const bbox = operation.object.bbox;
        return {index, operation, kind: 'add', bbox, label: operation.object.label};
      }
      const target = byId.get(operation.objectId);
      if (!target) return null;
      if (operation.op === 'update') return {index, operation, kind: 'update', bbox: operation.patch.bbox, label: target.label};
      return {index, operation, kind: operation.op, bbox: target.bbox, label: target.label};
    }).filter(item => item && this.store.isProposalVisible(item.operation));
  }

  render() {
    const ctx = this.ctx;
    ctx.clearRect(0, 0, this.canvas.width, this.canvas.height);
    if (!this.image) return;
    ctx.imageSmoothingEnabled = true;
    ctx.drawImage(this.image, this.pan.x, this.pan.y, this.image.width * this.zoom, this.image.height * this.zoom);
    for (const item of this.visibleObjects()) {
      const layer = this.store.layer(item.layerRef);
      const rect = this.screenRect(item.bbox);
      const selected = this.store.selected.includes(item.id);
      ctx.save();
      ctx.globalAlpha = layer?.opacity ?? 1;
      ctx.strokeStyle = COLORS[item.category] || layer?.color || '#fff';
      ctx.lineWidth = selected ? 3 : 2;
      ctx.strokeRect(rect.x + 0.5, rect.y + 0.5, rect.w - 1, rect.h - 1);
      ctx.globalAlpha = 1;
      ctx.font = '12px Segoe UI';
      const textWidth = ctx.measureText(item.label).width + 8;
      ctx.fillStyle = COLORS[item.category] || '#333';
      ctx.fillRect(rect.x, Math.max(0, rect.y - 19), textWidth, 18);
      ctx.fillStyle = '#fff';
      ctx.fillText(item.label, rect.x + 4, Math.max(12, rect.y - 6));
      if (selected && !item.locked && !layer?.locked) this.drawHandles(rect);
      ctx.restore();
    }
    this.renderProposal(ctx);
    if (this.drag?.type === 'draw') {
      const rect = this.rectFromPoints(this.drag.start, this.drag.current);
      ctx.save();
      ctx.strokeStyle = '#3157d5';
      ctx.setLineDash([6, 4]);
      ctx.lineWidth = 2;
      ctx.strokeRect(rect.x, rect.y, rect.w, rect.h);
      ctx.restore();
    }
    document.getElementById('zoomLabel').textContent = `${Math.round(this.zoom * 100)}%`;
  }

  renderProposal(ctx) {
    const items = this.proposalItems();
    if (!items.length) return;
    for (const item of items) {
      const rect = this.screenRect(item.bbox);
      const active = this.store.proposalPick === item.index;
      ctx.save();
      ctx.setLineDash([7, 5]);
      ctx.lineWidth = active ? 4 : 2;
      ctx.strokeStyle = item.kind === 'delete' ? '#dc2626' : PREVIEW;
      ctx.fillStyle = item.kind === 'delete' ? 'rgba(220,38,38,.12)' : 'rgba(14,165,233,.12)';
      ctx.fillRect(rect.x, rect.y, rect.w, rect.h);
      ctx.strokeRect(rect.x + 0.5, rect.y + 0.5, rect.w - 1, rect.h - 1);
      if (item.kind === 'delete') {
        ctx.beginPath();
        ctx.moveTo(rect.x, rect.y);
        ctx.lineTo(rect.x + rect.w, rect.y + rect.h);
        ctx.moveTo(rect.x + rect.w, rect.y);
        ctx.lineTo(rect.x, rect.y + rect.h);
        ctx.stroke();
      }
      const text = `${indexLabel(item)} ${item.label}`;
      ctx.setLineDash([]);
      ctx.font = 'bold 12px Segoe UI';
      const width = ctx.measureText(text).width + 10;
      ctx.fillStyle = item.kind === 'delete' ? '#dc2626' : PREVIEW;
      ctx.fillRect(rect.x, Math.max(0, rect.y - 20), width, 19);
      ctx.fillStyle = '#fff';
      ctx.fillText(text, rect.x + 5, Math.max(13, rect.y - 7));
      ctx.restore();
    }
  }

  drawHandles(rect) {
    const ctx = this.ctx;
    ctx.fillStyle = '#fff';
    ctx.strokeStyle = '#3157d5';
    for (const [x, y] of this.handles(rect)) {
      ctx.fillRect(x - this.handle / 2, y - this.handle / 2, this.handle, this.handle);
      ctx.strokeRect(x - this.handle / 2, y - this.handle / 2, this.handle, this.handle);
    }
  }

  handles(rect) {
    return [
      [rect.x, rect.y], [rect.x + rect.w / 2, rect.y], [rect.x + rect.w, rect.y],
      [rect.x + rect.w, rect.y + rect.h / 2], [rect.x + rect.w, rect.y + rect.h],
      [rect.x + rect.w / 2, rect.y + rect.h], [rect.x, rect.y + rect.h], [rect.x, rect.y + rect.h / 2],
    ];
  }

  hit(point) {
    const sx = this.pan.x + point.x * this.zoom;
    const sy = this.pan.y + point.y * this.zoom;
    const selected = this.store.selectedObject();
    if (selected) {
      const rect = this.screenRect(selected.bbox);
      const handle = this.handles(rect).findIndex(([x, y]) => Math.abs(x - sx) <= 7 && Math.abs(y - sy) <= 7);
      if (handle >= 0) return {item: selected, handle};
    }
    const objects = this.visibleObjects().slice().reverse();
    const item = objects.find(candidate => point.x >= candidate.bbox.x1 && point.x <= candidate.bbox.x2 && point.y >= candidate.bbox.y1 && point.y <= candidate.bbox.y2);
    return item ? {item, handle: -1} : null;
  }

  hitProposal(point) {
    const items = this.proposalItems().slice().reverse();
    const found = items.find(item => point.x >= item.bbox.x1 && point.x <= item.bbox.x2 && point.y >= item.bbox.y1 && point.y <= item.bbox.y2);
    return found ? found.index : null;
  }

  bind() {
    this.canvas.addEventListener('pointerdown', event => {
      if (!this.image) return;
      this.canvas.setPointerCapture(event.pointerId);
      const point = this.imagePoint(event);
      const proposalIndex = this.hitProposal(point);
      if (proposalIndex !== null && this.store.tool === 'select') {
        this.canvas.dispatchEvent(new CustomEvent('proposalpick', {detail: {index: proposalIndex}}));
        return;
      }
      const hit = this.hit(point);
      if (this.store.tool === 'draw') {
        this.drag = {type: 'draw', start: point, current: point};
        return;
      }
      if (this.store.tool === 'pan') {
        this.drag = {type: 'pan', screen: {x: event.clientX, y: event.clientY}, origin: {...this.pan}};
        return;
      }
      if (hit) {
        if (!event.shiftKey && !this.store.selected.includes(hit.item.id)) this.store.select([hit.item.id]);
        else if (event.shiftKey) this.store.select([...new Set([...this.store.selected, hit.item.id])]);
        const layer = this.store.layer(hit.item.layerRef);
        if (!hit.item.locked && !layer?.locked) {
          this.drag = {type: hit.handle >= 0 ? 'resize' : 'move', start: point, handle: hit.handle, ids: [...this.store.selected], before: structuredClone(this.store.document)};
        }
      } else {
        this.store.select([]);
      }
    });

    this.canvas.addEventListener('pointermove', event => {
      const point = this.imagePoint(event);
      document.getElementById('cursorInfo').textContent = `x: ${Math.round(point.x)} y: ${Math.round(point.y)}`;
      if (!this.drag) return;
      if (this.drag.type === 'draw') {
        this.drag.current = point;
      } else if (this.drag.type === 'pan') {
        this.pan = {x: this.drag.origin.x + event.clientX - this.drag.screen.x, y: this.drag.origin.y + event.clientY - this.drag.screen.y};
      } else if (this.drag.type === 'move') {
        const dx = Math.round(point.x - this.drag.start.x);
        const dy = Math.round(point.y - this.drag.start.y);
        for (const id of this.drag.ids) {
          const current = this.store.document.objects.find(item => item.id === id);
          const original = this.drag.before.objects.find(item => item.id === id);
          if (!current || !original) continue;
          const width = original.bbox.x2 - original.bbox.x1;
          const height = original.bbox.y2 - original.bbox.y1;
          const x1 = Math.max(0, Math.min(this.store.document.image.width - width, original.bbox.x1 + dx));
          const y1 = Math.max(0, Math.min(this.store.document.image.height - height, original.bbox.y1 + dy));
          current.bbox = {...current.bbox, x1, y1, x2: x1 + width, y2: y1 + height};
        }
      } else if (this.drag.type === 'resize') {
        const origin = this.drag.before.objects.find(item => item.id === this.store.selected[0]);
        if (origin) this.resizeObject(this.store.selectedObject(), origin.bbox, point, this.drag.handle);
      }
      this.render();
    });

    this.canvas.addEventListener('pointerup', () => {
      if (!this.drag) return;
      const drag = this.drag;
      this.drag = null;
      if (drag.type === 'draw') {
        const rect = this.rectFromPoints(drag.start, drag.current);
        if (rect.w / this.zoom > 2 && rect.h / this.zoom > 2) {
          this.canvas.dispatchEvent(new CustomEvent('bboxcreate', {detail: {
            x1: Math.round((rect.x - this.pan.x) / this.zoom),
            y1: Math.round((rect.y - this.pan.y) / this.zoom),
            x2: Math.round((rect.x + rect.w - this.pan.x) / this.zoom),
            y2: Math.round((rect.y + rect.h - this.pan.y) / this.zoom),
          }}));
        }
      } else if (['move', 'resize'].includes(drag.type)) {
        const after = structuredClone(this.store.document);
        this.store.document = drag.before;
        this.store.transact(drag.type === 'move' ? '移动 bbox' : '缩放 bbox', document => Object.assign(document, after));
      }
      this.render();
    });

    this.canvas.addEventListener('wheel', event => {
      event.preventDefault();
      if (!this.image) return;
      const old = this.imagePoint(event);
      this.zoom = Math.max(0.05, Math.min(12, this.zoom * (event.deltaY < 0 ? 1.1 : 0.9)));
      const rect = this.canvas.getBoundingClientRect();
      this.pan = {x: event.clientX - rect.left - old.x * this.zoom, y: event.clientY - rect.top - old.y * this.zoom};
      this.render();
    }, {passive: false});
  }

  resizeObject(item, origin, point, handle) {
    if (!item) return;
    let {x1, y1, x2, y2} = origin;
    const x = Math.round(Math.max(0, Math.min(this.store.document.image.width, point.x)));
    const y = Math.round(Math.max(0, Math.min(this.store.document.image.height, point.y)));
    if ([0, 6, 7].includes(handle)) x1 = Math.min(x, x2 - 1);
    if ([2, 3, 4].includes(handle)) x2 = Math.max(x, x1 + 1);
    if ([0, 1, 2].includes(handle)) y1 = Math.min(y, y2 - 1);
    if ([4, 5, 6].includes(handle)) y2 = Math.max(y, y1 + 1);
    item.bbox = {...item.bbox, x1, y1, x2, y2};
  }

  rectFromPoints(a, b) {
    const x1 = Math.min(a.x, b.x) * this.zoom + this.pan.x;
    const y1 = Math.min(a.y, b.y) * this.zoom + this.pan.y;
    const x2 = Math.max(a.x, b.x) * this.zoom + this.pan.x;
    const y2 = Math.max(a.y, b.y) * this.zoom + this.pan.y;
    return {x: x1, y: y1, w: x2 - x1, h: y2 - y1};
  }
}

function indexLabel(item) {
  const kind = {add: '新增', update: '调整', delete: '删除', relabel: '改名', move_layer: '换层'}[item.kind] || item.kind;
  return `${item.index + 1}. ${kind}`;
}
