import {syncLayers} from './layers.js';

const clone = value => structuredClone(value);
const semantic = document => {
  if (!document) return '';
  const value = clone(document);
  delete value.revision;
  delete value.history;
  return JSON.stringify(value);
};
const rebaseMetadata = (document, saved) => {
  document.revision = saved.revision;
  document.history = clone(saved.history || []);
};

export class Store {
  constructor(onChange) {
    this.projectId = null;
    this.document = null;
    this.selected = [];
    this.selectedLayer = null;
    this.tool = 'select';
    this.undoStack = [];
    this.redoStack = [];
    this.dirty = false;
    this.savedSemantic = '';
    this.proposal = null;
    this.proposalPick = -1;
    this.proposalVisible = false;
    this.proposalItemVisibility = new WeakMap();
    this.onChange = onChange;
  }
  load(projectId, document) {
    this.projectId = projectId;
    this.document = syncLayers(clone(document));
    this.selected = [];
    this.selectedLayer = null;
    this.undoStack = [];
    this.redoStack = [];
    this.savedSemantic = semantic(this.document);
    this.dirty = false;
    this.proposal = null;
    this.proposalPick = -1;
    this.proposalVisible = false;
    this.proposalItemVisibility = new WeakMap();
    this.emit();
  }
  setProposal(proposal) {
    this.proposal = proposal;
    this.proposalPick = -1;
    this.proposalVisible = false;
    this.proposalItemVisibility = new WeakMap();
  }
  isProposalVisible(operation) {
    return this.proposalItemVisibility.has(operation) ? this.proposalItemVisibility.get(operation) : this.proposalVisible;
  }
  setProposalVisible(operation, visible) { this.proposalItemVisibility.set(operation, !!visible); }
  setAllProposalsVisible(visible) {
    this.proposalVisible = !!visible;
    this.proposalItemVisibility = new WeakMap();
  }
  transact(summary, mutator) {
    if (!this.document) return;
    const before = clone(this.document);
    mutator(this.document);
    this.undoStack.push({summary, before, after: clone(this.document)});
    if (this.undoStack.length > 100) this.undoStack.shift();
    this.redoStack = [];
    this.updateDirty();
    this.emit();
  }
  updateDirty() { this.dirty = semantic(this.document) !== this.savedSemantic; }
  markImported() { this.savedSemantic = ''; this.updateDirty(); this.emit(); }
  undo() {
    const tx = this.undoStack.pop();
    if (!tx) return false;
    this.redoStack.push(tx);
    this.document = clone(tx.before);
    this.selected = this.selected.filter(id => this.document.objects.some(o => o.id === id));
    this.updateDirty();
    this.emit();
    return true;
  }
  redo() {
    const tx = this.redoStack.pop();
    if (!tx) return false;
    this.undoStack.push(tx);
    this.document = clone(tx.after);
    this.updateDirty();
    this.emit();
    return true;
  }
  markSaved(document) {
    const saved = clone(document);
    for (const stack of [this.undoStack, this.redoStack]) {
      for (const transaction of stack) {
        rebaseMetadata(transaction.before, saved);
        rebaseMetadata(transaction.after, saved);
      }
    }
    this.document = saved;
    this.savedSemantic = semantic(saved);
    this.updateDirty();
    this.proposal = null;
    this.emit();
  }
  selectedObject() { return this.document?.objects.find(item => item.id === this.selected[0]) || null; }
  layer(id) { return this.document?.layers.find(item => item.id === id) || null; }
  select(ids) { this.selected = Array.isArray(ids) ? ids : [ids]; this.emit(); }
  selectLayer(id) { this.selectedLayer = id; this.selected = []; this.emit(); }
  emit() { this.onChange?.(this); }
}

export function nextLabel(document, category, parentRef = null, objectType = '') {
  const prefix = {scene: 'S', character: 'C', head: 'H', hand: 'K', clothing: 'L', shoe: 'O', other: 'O'}[category];
  const labels = new Set(document.objects.filter(o => o.active !== false).map(o => o.label));
  const parent = document.objects.find(o => o.id === parentRef)?.label;
  for (let index = 1; index < 10000; index += 1) {
    let label;
    if (category === 'clothing') label = `L${index}.1@${parent || 'C1'}`;
    else if (category === 'shoe') label = `O${index}-SHOE@${parent || 'C1'}`;
    else if (category === 'other') label = `O${index}-${(objectType || 'OBJECT').toUpperCase()}${parent ? '@' + parent : ''}`;
    else label = `${prefix}${index}${['head', 'hand'].includes(category) ? '@' + (parent || 'C1') : ''}`;
    if (!labels.has(label)) return label;
  }
  throw new Error('无法分配新标签');
}
