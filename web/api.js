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
export async function defaultCatalog() { return responseValue(await fetch('/api/v1/catalog/default')); }
export async function parseCatalog(xml) {
  return responseValue(await fetch('/api/v1/catalog/parse', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({xml}),
  }));
}
function modelHeaders(config = {}) {
  const headers = {'Content-Type': 'application/json'};
  if (config.endpoint) headers['X-Model-Endpoint'] = config.endpoint;
  if (config.model) headers['X-Model-Model'] = config.model;
  if (config.apiKey) headers['X-Model-Key'] = config.apiKey;
  if (config.timeoutSeconds) headers['X-Model-Timeout-Seconds'] = String(config.timeoutSeconds);
  if (config.maxOutputTokens) headers['X-Model-Max-Output-Tokens'] = String(config.maxOutputTokens);
  return headers;
}
export async function testModel(config) {
  return responseValue(await fetch('/api/v1/model/test', {method: 'POST', headers: modelHeaders(config), body: '{}'}));
}
export async function requestProposal(projectId, document, mode, instruction, remoteConsent, config) {
  return responseValue(await fetch(`/api/v1/projects/${projectId}/model/proposals`, {
    method: 'POST',
    headers: modelHeaders(config),
    body: JSON.stringify({baseRevision: document.revision, document, mode, instruction, remoteConsent}),
  }));
}
