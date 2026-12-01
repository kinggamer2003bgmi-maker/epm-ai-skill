import { getServer } from './config.js';
import { hostConnection, executeHostRequest, connectionError } from './host-connections.js';
import { validateExportDataRequest } from './export-data.js';
import { copyResponseToFile } from './output-files.js';
import { responseText } from './response-limits.js';
import { requestOptions } from './request-context.js';
import { artifactDiagnostics } from './public-errors.js';
import { currentRuntime } from './runtime.js';
import { measureStage } from './timings.js';

const json = async (response) => {
  if (!response.ok) {
    Promise.resolve(response.body?.cancel()).catch(() => {});
    throw Object.assign(connectionError('EPM_PLANNING_HTTP_ERROR',
      `EPM HTTP ${response.status}: Planning rejected the request.`), { httpStatus: response.status });
  }
  const body = await responseText(response);
  let parsed; try { parsed = body ? JSON.parse(body) : {}; }
  catch { throw Object.assign(connectionError('EPM_RESPONSE_INVALID', 'Planning returned a non-JSON response for a JSON operation.'), { httpStatus: response.status }); }
  return parsed;
};
const validatePublicEndpoint = (endpoint, method = 'GET', body) => {
  let route = endpoint.split('?')[0];
  for (let n = 0; n < 3; n++) route = decodeURIComponent(route.replace(/%(?![0-9a-f]{2})/gi, '%25'));
  if (!/^\/applications(?:\/|$)/.test(route) || /(?:^|\/)\.\.?($|\/)|\\|\/internal\//i.test(route)) throw new Error('Use a public application REST path without traversal.');
  if (/\/(?:forms|dashboards)\/.+\/(?:exportdata|importdata)\/?$/i.test(route) && method !== 'POST') throw new Error('Artifact data export/import requires POST.');
  if (/\/(?:forms|dashboards)\/.+\/data\/?$/i.test(route)) throw new Error('Use POST exportdata for artifact data retrieval; GET data is not supported by this client.');
  return route;
};
export class EpmClient {
  constructor(serverName) { this.server = getServer(serverName); }
  async planningFetch(endpoint, { method = 'GET', body, headers = {} } = {}) {
    const started = performance.now();
    validatePublicEndpoint(endpoint, method);
    if (/^\/applications\/($|\/|\?)/.test(endpoint)) throw new Error('Select an application for this Planning request.');
    const current = getServer(this.server.name);
    this.server = current;
    const host = hostConnection(current.name);
    if (!host) throw connectionError('EPM_CONNECTION_UNKNOWN', 'The host binding is no longer available.');
    if (endpoint.includes('{app}') && !current.defaultApp) throw new Error('Supply an application for this host connection.');
    const response = await executeHostRequest(host, endpoint.replaceAll('{app}', encodeURIComponent(current.defaultApp)), { method, body, headers });
    this.lastRequestMetrics = { authMode: 'SHARED_AUTH', httpStatus: response.status, headersMs: performance.now() - started };
    requestOptions().trace?.push(this.lastRequestMetrics);
    return response;
  }
  async request(family, endpoint, { method = 'GET', body, exportBounds } = {}) {
    if (family !== 'rest') throw new Error(`Unsupported Planning REST family '${family}'. epm-client uses only rest.`);
    const route = validatePublicEndpoint(endpoint, method, body);
    if (/\/plantypes\/[^/]+\/exportdata\/?$/i.test(route)) {
      if (method !== 'POST') throw new Error('Ad hoc exportdata requires POST.');
      validateExportDataRequest(body, exportBounds);
    }
    const response = await this.planningFetch(endpoint, { method, headers: { Accept: 'application/json', ...(body !== undefined ? { 'Content-Type': 'application/json' } : {}) }, body: body !== undefined ? JSON.stringify(body) : undefined });
    let result;
    try { result = await measureStage('responseDecodeMs', () => json(response)); }
    catch (error) {
      if (/\/forms\/.+\/exportdata\/?$/i.test(route)) error.requestKind = 'FORM_EXPORT';
      else if (/\/dashboards\/.+\/exportdata\/?$/i.test(route)) error.requestKind = 'DASHBOARD_EXPORT';
      throw error;
    }
    return /\/(?:forms|dashboards)\/.+\/(?:exportdata|importdata)\/?$/i.test(route)
      ? artifactDiagnostics(result) : result;
  }
  async requestForm(endpoint, form, { method = 'POST' } = {}) {
    const response = await this.planningFetch(endpoint, {
      method,
      headers: {
        Accept: 'application/json',
        'Content-Type': 'application/x-www-form-urlencoded'
      },
      body: new URLSearchParams(form).toString()
    });
    return json(response);
  }
  async requestText(family, endpoint) {
    if (family !== 'rest') throw new Error(`Unsupported Planning REST family '${family}'. epm-client uses only rest.`);
    validatePublicEndpoint(endpoint);
    const response = await this.planningFetch(endpoint, { headers: { Accept: 'text/markdown, text/plain' } });
    if (!response.ok) {
      Promise.resolve(response.body?.cancel()).catch(() => {});
      throw Object.assign(connectionError('EPM_PLANNING_HTTP_ERROR', `EPM HTTP ${response.status}: Planning rejected the request.`), { httpStatus: response.status });
    }
    const body = await responseText(response);
    return body;
  }
  async requestToFile(family, endpoint, outputFile, { overwrite = false } = {}) {
    if (family !== 'rest') throw new Error(`Unsupported Planning REST family '${family}'. epm-client uses only rest.`);
    validatePublicEndpoint(endpoint);
    const response = await this.planningFetch(endpoint, { headers: { Accept: 'application/json' } });
    if (!response.ok) {
      Promise.resolve(response.body?.cancel()).catch(() => {});
      throw Object.assign(connectionError('EPM_PLANNING_HTTP_ERROR', `EPM HTTP ${response.status}: Planning rejected the request.`), { httpStatus: response.status });
    }
    return copyResponseToFile(response, outputFile, { overwrite });
  }
  applications() { return this.request('rest', '/applications'); }
  async metadataRequest(endpoint) {
    const read = currentRuntime().readMetadata;
    if (!read || !requestOptions().sharedMetadata) return this.request('rest', endpoint);
    const { data, metrics } = await read(this.server.name, endpoint, () => this.request('rest', endpoint));
    this.lastRequestMetrics = { ...(metrics.cache === 'MISS' || metrics.cache === 'BYPASSED' ? this.lastRequestMetrics : {}), ...metrics };
    return data;
  }
  planTypes(app = this.server.defaultApp) { return this.metadataRequest(`/applications/${encodeURIComponent(app)}/plantypes/`); }
  dimensions(planType, fields = ['name', 'dimType', 'density', 'usedIn'], app = this.server.defaultApp) { return this.metadataRequest(`/applications/${encodeURIComponent(app)}/plantypes/${encodeURIComponent(planType)}/dimensions?fields=${encodeURIComponent((fields || ['name', 'dimType', 'density', 'usedIn']).join(','))}`); }
  async applicationDimensions(fields = ['name', 'dimType', 'density', 'usedIn'], app = this.server.defaultApp) {
    const dimensions = new Map();
    for (const cube of items(await this.planTypes(app))) {
      const name = cube.planTypeName || cube.cubeName;
      if (!name) throw new Error('Plan type metadata omitted planTypeName/cubeName.');
      for (const dimension of items(await this.dimensions(name, [...new Set([...fields, 'id', 'name'])], app))) {
        const key = dimension.id || dimension.name;
        if (!key) throw new Error('Dimension metadata omitted identity.');
        const previous = dimensions.get(key);
        dimensions.set(key, { ...dimension, availablePlanTypes: [...(previous?.availablePlanTypes || []), name] });
      }
    }
    return { items: [...dimensions.values()], totalResults: dimensions.size, hasMore: false };
  }
  member(dimension, member, depth = 2, fields = ['name', 'alias', 'children'], app = this.server.defaultApp) {
    const base = `/applications/${encodeURIComponent(app)}/dimensions/${encodeURIComponent(dimension)}/members/${encodeURIComponent(member)}?maxDepth=${depth}`;
    return this.request('rest', fields === null ? base : `${base}&fields=${encodeURIComponent(fields.join(','))}`);
  }
  memberToFile(dimension, member, depth = 2, fields = null, app = this.server.defaultApp, outputFile, options) {
    const base = `/applications/${encodeURIComponent(app)}/dimensions/${encodeURIComponent(dimension)}/members/${encodeURIComponent(member)}?maxDepth=${depth}`;
    const endpoint = fields === null ? base : `${base}&fields=${encodeURIComponent(fields.join(','))}`;
    return this.requestToFile('rest', endpoint, outputFile, options);
  }
  objects({ app = this.server.defaultApp, query, offset = 0, limit = 25, fields = ['id', 'name', 'objectType', 'path'], orderBy = 'name:asc' }) {
    const params = new URLSearchParams({ q: JSON.stringify(query), offset: String(offset), limit: String(limit), fields: fields.join(','), orderBy });
    return this.request('rest', `/applications/${encodeURIComponent(app)}/objects?${params}`);
  }
  formData(form, { app = this.server.defaultApp, pageMembers, displayMemberAs, memberAliasDelimiter, forceStartExpanded = false, filterMembers, overrideMembers, fields, rulePrompts } = {}) {
    const body = { page: pageMembers || [], forceStartExpanded,
      ...(displayMemberAs !== undefined ? { displayMemberAs } : {}),
      ...(memberAliasDelimiter !== undefined ? { memberAliasDelimiter } : {}),
      ...(filterMembers !== undefined ? { filterMembers } : {}),
      ...(overrideMembers !== undefined ? { overrideMembers } : {}),
      ...(fields?.length ? { fields: fields.join(',') } : {}),
      ...(rulePrompts !== undefined ? { rulePrompts } : {}) };
    return this.request('rest', `/applications/${encodeURIComponent(app)}/forms/${encodeURIComponent(form)}/exportdata`, { method: 'POST', body });
  }
  dashboardData(dashboard, { app = this.server.defaultApp, components, globalPov, componentPov, componentRulePrompts, svOptions } = {}) {
    return this.request('rest', `/applications/${encodeURIComponent(app)}/dashboards/${encodeURIComponent(dashboard)}/exportdata`, {
      method: 'POST', body: { data: true, svOptions: { includeData: true, includeFormats: true, includeSuppressions: true, includeCellMetadata: true, ...svOptions },
        ...(components !== undefined ? { components } : {}), ...(globalPov !== undefined ? { globalPov } : {}),
        ...(componentPov !== undefined ? { componentPov } : {}), ...(componentRulePrompts !== undefined ? { componentRulePrompts } : {}) }
    });
  }
  importFormData(form, importRequest, app = this.server.defaultApp) { return this.request('rest', `/applications/${encodeURIComponent(app)}/forms/${encodeURIComponent(form)}/importdata`, { method: 'POST', body: importRequest }); }
  importDashboardData(dashboard, importRequest, app = this.server.defaultApp) { return this.request('rest', `/applications/${encodeURIComponent(app)}/dashboards/${encodeURIComponent(dashboard)}/importdata`, { method: 'POST', body: importRequest }); }
  dashboardDefinition(dashboard, app = this.server.defaultApp) { return this.request('rest', `/applications/${encodeURIComponent(app)}/dashboarddefinitions/${encodeURIComponent(dashboard)}`); }
  exportData(planType, gridRequest, { app = this.server.defaultApp, maxRows, maxColumns } = {}) {
    return this.request('rest', `/applications/${encodeURIComponent(app)}/plantypes/${encodeURIComponent(planType)}/exportdata`, { method: 'POST', body: gridRequest, exportBounds: { maxRows, maxColumns } });
  }
  appSummary({ app = this.server.defaultApp, fullHierarchyThreshold, aliasTable, dimensionsToInclude } = {}) {
    const params = new URLSearchParams();
    if (fullHierarchyThreshold !== undefined) params.set('fullHierarchyThreshold', String(fullHierarchyThreshold));
    if (aliasTable) params.set('aliasTable', aliasTable);
    for (const dimension of dimensionsToInclude || []) params.append('dimensionsToInclude', dimension);
    return this.requestText('rest', `/applications/${encodeURIComponent(app)}/summary${params.size ? `?${params}` : ''}`);
  }
  substitutionVariables({ app = this.server.defaultApp, name } = {}) { return this.metadataRequest(`/applications/${encodeURIComponent(app)}/substitutionvariables${name ? `/${encodeURIComponent(name)}` : ''}`); }
  userPov({ app = this.server.defaultApp } = {}) { return this.metadataRequest(`/applications/${encodeURIComponent(app)}/me/pov`); }
  userPreferences(app = this.server.defaultApp) { return this.metadataRequest(`/applications/${encodeURIComponent(app)}/me/preferences`); }
  planningUnits({ app = this.server.defaultApp, q = {}, offset = 0, limit = 25, filters = [] } = {}) {
    const params = new URLSearchParams({ q: JSON.stringify(q), offset: String(offset), limit: String(limit) });
    return this.requestForm(`/applications/${encodeURIComponent(app)}/planningunits?${params}`, filters.map((filter) => ['filter', JSON.stringify(filter)]));
  }
  planningUnit(identifier, app = this.server.defaultApp) { return this.request('rest', `/applications/${encodeURIComponent(app)}/planningunit/${encodeURIComponent(identifier)}`); }
  planningUnitHistory(identifier, { app = this.server.defaultApp, logSeq, annotSeq, offset = 0, limit = 25 } = {}) {
    const q = Object.fromEntries([['logSeq', logSeq], ['annotSeq', annotSeq]].filter(([, value]) => value !== undefined));
    const params = new URLSearchParams({ offset: String(offset), limit: String(limit) });
    if (Object.keys(q).length) params.set('q', JSON.stringify(q));
    return this.request('rest', `/applications/${encodeURIComponent(app)}/planningunits/${encodeURIComponent(identifier)}/historyandannotations?${params}`);
  }
  planningUnitPromotionPath(identifier, app = this.server.defaultApp) { return this.request('rest', `/applications/${encodeURIComponent(app)}/planningunits/${encodeURIComponent(identifier)}/promotionpath`); }
  planningUnitFilters({ app = this.server.defaultApp, options = 1 } = {}) { return this.request('rest', `/applications/${encodeURIComponent(app)}/pufilters?q=${encodeURIComponent(JSON.stringify({ options }))}`); }
  planningUnitAvailableActions(identifier, pmMembers, { app = this.server.defaultApp, options = 1 } = {}) {
    return this.requestForm(`/applications/${encodeURIComponent(app)}/planningunits/${encodeURIComponent(identifier)}/availableactions?q=${encodeURIComponent(JSON.stringify({ options }))}`, [['pmMembers', pmMembers]]);
  }
  changePlanningUnitStatus(identifier, { actionId, pmMembers, comments }, app = this.server.defaultApp) {
    const form = [['actionId', String(actionId)], ['pmMembers', pmMembers]];
    if (comments !== undefined) form.push(['comments', comments]);
    return this.requestForm(`/applications/${encodeURIComponent(app)}/planningunits/${encodeURIComponent(identifier)}/actions`, form);
  }
  importDataSlice(planType, importRequest, { app = this.server.defaultApp } = {}) { return this.request('rest', `/applications/${encodeURIComponent(app)}/plantypes/${encodeURIComponent(planType)}/importdataslice`, { method: 'POST', body: importRequest }); }
  semanticFoundationContext(app = this.server.defaultApp) { return this.request('rest', `/applications/${encodeURIComponent(app)}/semanticfoundation/context`); }
  exportSemanticFoundationWorkbook({ fileName } = {}, app = this.server.defaultApp) {
    const request = fileName === undefined ? {} : { fileName };
    return this.request('rest', `/applications/${encodeURIComponent(app)}/semanticfoundation/workbooks/action/export`, { method: 'POST', body: request });
  }
  importSemanticFoundationWorkbook({ fileName, mode = 'VALIDATE', confirmReplace } = {}, app = this.server.defaultApp) {
    const request = { fileName, mode, ...(mode === 'REPLACE' ? { confirmReplace } : {}) };
    return this.request('rest', `/applications/${encodeURIComponent(app)}/semanticfoundation/workbooks/action/import`, { method: 'POST', body: request });
  }
  resolveSemanticPov(request, app = this.server.defaultApp) { return this.request('rest', `/applications/${encodeURIComponent(app)}/semanticfoundation/pov`, { method: 'POST', body: request }); }
  semanticContextIntersections({ app = this.server.defaultApp, offset = 0, limit = 25 } = {}) { return this.request('rest', `/applications/${encodeURIComponent(app)}/semanticcontextintersections?offset=${encodeURIComponent(offset)}&limit=${encodeURIComponent(limit)}`); }
  semanticContextIntersection(id, app = this.server.defaultApp) { return this.request('rest', `/applications/${encodeURIComponent(app)}/semanticcontextintersections/${encodeURIComponent(id)}`); }
  createSemanticContextIntersection(payload, app = this.server.defaultApp) { return this.request('rest', `/applications/${encodeURIComponent(app)}/semanticcontextintersections`, { method: 'POST', body: payload }); }
  replaceSemanticContextIntersection(id, payload, app = this.server.defaultApp) { return this.request('rest', `/applications/${encodeURIComponent(app)}/semanticcontextintersections/${encodeURIComponent(id)}`, { method: 'PUT', body: payload }); }
  deleteSemanticContextIntersection(id, app = this.server.defaultApp) { return this.request('rest', `/applications/${encodeURIComponent(app)}/semanticcontextintersections/${encodeURIComponent(id)}`, { method: 'DELETE' }); }
  findFormsBySlices(request, app = this.server.defaultApp) { return this.request('rest', `/applications/${encodeURIComponent(app)}/semanticfoundation/forms/action/findbyslices`, { method: 'POST', body: request }); }
  formDefinition(idOrName, { app = this.server.defaultApp, includeDimensionProperties, includeSegmentProperties, includeAllProperties } = {}) {
    const params = new URLSearchParams();
    if (includeDimensionProperties !== undefined) params.set('includeDimensionProperties', String(includeDimensionProperties));
    if (includeSegmentProperties !== undefined) params.set('includeSegmentProperties', String(includeSegmentProperties));
    if (includeAllProperties !== undefined) params.set('includeAllProperties', String(includeAllProperties));
    return this.request('rest', `/applications/${encodeURIComponent(app)}/formdefinitions/${encodeURIComponent(idOrName)}${params.size ? `?${params}` : ''}`);
  }
  createFormDefinition(definition, app = this.server.defaultApp) { return this.request('rest', `/applications/${encodeURIComponent(app)}/formdefinitions`, { method: 'POST', body: definition }); }
  patchFormDefinition(idOrName, patch, app = this.server.defaultApp) { return this.request('rest', `/applications/${encodeURIComponent(app)}/formdefinitions/${encodeURIComponent(idOrName)}`, { method: 'PATCH', body: patch }); }
  businessConcepts(app = this.server.defaultApp) { return this.request('rest', `/applications/${encodeURIComponent(app)}/businessconcepts`); }
  businessConcept(codeOrId, app = this.server.defaultApp) { return this.request('rest', `/applications/${encodeURIComponent(app)}/businessconcepts/${encodeURIComponent(codeOrId)}`); }
  createBusinessConcept(concept, app = this.server.defaultApp) { return this.request('rest', `/applications/${encodeURIComponent(app)}/businessconcepts`, { method: 'POST', body: concept }); }
  updateBusinessConcept(codeOrId, patch, app = this.server.defaultApp) { return this.request('rest', `/applications/${encodeURIComponent(app)}/businessconcepts/${encodeURIComponent(codeOrId)}`, { method: 'POST', body: patch }); }
  businessConceptAssociations({ app = this.server.defaultApp, query, offset = 0, limit = 25 } = {}) {
    const params = new URLSearchParams({ offset: String(offset), limit: String(limit) });
    if (query && Object.keys(query).length) params.set('q', JSON.stringify(query));
    return this.request('rest', `/applications/${encodeURIComponent(app)}/businessconceptassociations?${params}`);
  }
  objectBusinessConceptAssociations(id, app = this.server.defaultApp) { return this.request('rest', `/applications/${encodeURIComponent(app)}/objects/${encodeURIComponent(id)}/businessconceptassociations`); }
  addObjectBusinessConceptAssociations(id, associations, app = this.server.defaultApp) { return this.request('rest', `/applications/${encodeURIComponent(app)}/objects/${encodeURIComponent(id)}/businessconceptassociations`, { method: 'POST', body: { items: associations } }); }
  deleteObjectBusinessConceptAssociations(id, associations, app = this.server.defaultApp) { return this.request('rest', `/applications/${encodeURIComponent(app)}/objects/${encodeURIComponent(id)}/businessconceptassociations/action/delete`, { method: 'POST', body: { items: associations } }); }
  memberSelection(planType, dimension, request, app = this.server.defaultApp) { return this.request('rest', `/applications/${encodeURIComponent(app)}/plantypes/${encodeURIComponent(planType)}/dimensions/${encodeURIComponent(dimension)}/memberselectionmembers`, { method: 'POST', body: request }); }
  searchMembers(request, app = this.server.defaultApp) { return this.request('rest', `/applications/${encodeURIComponent(app)}/members/action/search`, { method: 'POST', body: request }); }
  saveMembersBatch(planType, dimension, request, app = this.server.defaultApp) { return this.request('rest', `/applications/${encodeURIComponent(app)}/plantypes/${encodeURIComponent(planType)}/dimensions/${encodeURIComponent(dimension)}/members/batch`, { method: 'POST', body: request }); }
  resolveBusinessConcepts(text, { app = this.server.defaultApp, locale = 'en', limit = 5 } = {}) { return this.request('rest', `/applications/${encodeURIComponent(app)}/businessconcepts/action/resolve`, { method: 'POST', body: { text, locale, limit } }); }
  searchBusinessConcepts(request, app = this.server.defaultApp) { return this.request('rest', `/applications/${encodeURIComponent(app)}/businessconcepts/action/search`, { method: 'POST', body: request }); }
  businessConceptCoverage(request, app = this.server.defaultApp) { return this.request('rest', `/applications/${encodeURIComponent(app)}/businessconcepts/action/coverage`, { method: 'POST', body: request }); }
  discoverBusinessConcepts(text, { app = this.server.defaultApp, locale = 'en', planType, conceptLimit = 5, limitPerType = 10, objectTypes, dimensions } = {}) {
    return this.request('rest', `/applications/${encodeURIComponent(app)}/businessconcepts/action/discover`, { method: 'POST', body: { text, locale, planType, conceptLimit, limitPerType, processExcludes: true, objectTypes, dimensions, objectFields: ['id', 'name', 'objectType', 'path', 'businessConcepts', 'businessConceptAssociations'], memberFields: ['name', 'path', 'businessConcepts', 'businessConceptAssociations'] } });
  }
}
export function items(value) { return Array.isArray(value) ? value : value.items || []; }
