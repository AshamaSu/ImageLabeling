async function responseValue(response) {
  const value = await response.json().catch(() => ({error: `HTTP ${response.status}`}));
  if (!response.ok) {
    const error = new Error(value.error || value.message || `HTTP ${response.status}`);
    error.status = response.status;
    error.issues = value.issues || [];
    throw error;
  }
  return value;
}

async function responseBlob(response) {
  if (!response.ok) {
    const value = await response.json().catch(() => ({error: `HTTP ${response.status}`}));
    const error = new Error(value.error || value.message || `HTTP ${response.status}`);
    error.status = response.status;
    error.issues = value.issues || [];
    throw error;
  }
  return response.blob();
}

export async function createProject(image, catalog) {
  const body = new FormData();
  body.append('image', image);
  if (catalog) body.append('catalog', JSON.stringify(catalog));
  return responseValue(await fetch('/api/v1/projects', {method: 'POST', body}));
}
export async function getProject(id) { return responseValue(await fetch(`/api/v1/projects/${id}`)); }
export async function validateDocument(document) {
  return responseValue(await fetch('/api/v1/validation', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({document})}));
}
export async function saveDocument(projectId, document, summary = 'Manual save') {
  return responseValue(await fetch(`/api/v1/projects/${projectId}/document`, {
    method: 'PUT',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({expectedRevision: document.revision, document, source: 'manual', summary}),
  }));
}
export async function importXml(projectId, xml) {
  return responseValue(await fetch(`/api/v1/projects/${projectId}/xml/import`, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({xml})}));
}
export async function downloadXml(projectId) { return responseBlob(await fetch(`/api/v1/projects/${projectId}/xml`)); }
export async function downloadFile(url) { return responseBlob(await fetch(url)); }
export async function exportPng(projectId, document, mode = 'visible', layerIds = [], includeLabels = true) {
  return responseValue(await fetch(`/api/v1/projects/${projectId}/exports/png`, {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({expectedRevision: document.revision, document, mode, layerIds, includeLabels}),
  }));
}
export async function modelStatus() { return responseValue(await fetch('/api/v1/model/status')); }
export async function defaultCatalog() { return responseValue(await fetch('/api/v1/catalog/default')); }
export async function parseCatalog(xml) {
  return responseValue(await fetch('/api/v1/catalog/parse', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({xml}),
  }));
}
export async function modelSettings() { return responseValue(await fetch('/api/v1/model/settings')); }
export async function saveModelSettings(settings) {
  return responseValue(await fetch('/api/v1/model/settings', {
    method: 'PUT',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(settings),
  }));
}
export async function testModel() {
  return responseValue(await fetch('/api/v1/model/test', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: '{}'}));
}
export async function requestProposal(projectId, document, mode, instruction, remoteConsent) {
  return responseValue(await fetch(`/api/v1/projects/${projectId}/model/proposals`, {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({baseRevision: document.revision, document, mode, instruction, remoteConsent}),
  }));
}
