import { s } from "./input-schema.js";
import { EpmClient, items } from './epm.js';
import { formDataWindow } from './form-data.js';
import { memberSearchPayload, assessMemberSearch } from './member-search.js';
import { assessFormContext, validateFormSelections } from './form-context.js';

export function registerExplorationTools(server, context, helpers) {
  const { text, withError, requireActive, selectedAnswerContractSchema, usableSelectedAnswerContract, gridSliceEvidence } = helpers;
  const scope = { server: s.string().optional(), app: s.string().optional() };
  const activeFor = args => requireActive(context.resolve(args), 'server');
  const resultSelection = s.object({
    rowHeaders: s.array(s.array(s.string()).min(1).max(32)).min(1).max(500).optional(),
    columnHeaders: s.array(s.array(s.string()).min(1).max(32)).min(1).max(500).optional()
  }).strict().refine(selection => selection.rowHeaders || selection.columnHeaders,
    'Supply exact returned row or column header tuples.').optional()
    .describe('Optional local projection of exact returned header tuples, before display windowing. No fuzzy/alias resolution or REST filters. Keeps all duplicate occurrences and match indices; missing tuples are not evidence of zero. Select columns using complete correlated tuples in gridInfo column dimension order. Omit when axes are unknown. Incomplete tuple lengths return applied:false and the ordinary bounded grid in the same response; inspect it locally without another export. No effect on server evaluation, load rules, or numeric freshness.');
  server.registerOperation('get_form_data', { title: 'Export Planning form data', description: 'POST Form exportdata with configured before/after-load rules and optional callback prompts. Use a returned Form ID or supported exact name, not a library path. Await the matching terminal result or error; a running host command or partial output is not an unavailable data result. Resume the existing execution without resubmitting the export. No GET data fallback and no automatic retry after an indeterminate failure. Reuse verified grounding; discover only if the source is unknown. Prefer the Form matching metric, period and scenario evidence; export directly and inspect extra metadata only for a concrete gap. Validate returned POV/pages/axes and correlated time tuples. filterMembers narrows authored selections; overrideMembers transiently replaces selections and must not overlap filters in the same dimension. Use bounded export_data when structurally incompatible. Structural compatibility does not by itself establish the intended reporting interpretation. Form options precede effective user preferences. Returned grid defaults to a 50-by-50 window. Standalone rule execution and save callbacks are not part of export.', inputSchema: s.object({
    ...scope, form: s.string().optional(), pageMembers: s.array(s.string().min(1)).optional(),
    displayMemberAs: s.enum(['User Preference', 'Member Name', 'Member Name Then Alias', 'Alias Then Member Name', 'Alias', 'AI Friendly']).optional().describe('Omit by default to use the server default. Explicit modes pass through. User Preference returns HTTP 400 on the tested deployment; do not supply it automatically.'),
    memberAliasDelimiter: s.string().optional(), forceStartExpanded: s.boolean().optional(), filterMembers: s.array(s.string().min(1)).optional(), overrideMembers: s.array(s.string().min(1)).optional(), fields: s.array(s.string()).optional(), rulePrompts: s.record(s.string(), s.unknown()).optional(),
    expectedContext: s.record(s.string().min(1), s.string().min(1)).refine(value => Object.keys(value).length > 0 && Object.keys(value).length <= 32).optional()
      .describe('Optional local check of explicit canonical POV/page selections against the full export before projection. Never sent to Planning, never applies overrides or triggers another read. Supply supported overrides separately before exporting. Aliased or absent canonical evidence returns UNVERIFIED; row/column selections still require correlated header validation.'),
    selectedAnswerContract: selectedAnswerContractSchema.optional(), resultSelection,
    maxRows: s.number().int().min(0).max(5000).optional(), maxColumns: s.number().int().min(0).max(5000).optional()
  }).strict() }, withError(async args => {
    const active = activeFor(args), form = args.form || active.form;
    if (!form) throw new Error('Missing form. Supply form or set it with use_context.');
    const selectedAnswerContract = usableSelectedAnswerContract(args.selectedAnswerContract);
    validateFormSelections(args);
    const request = Object.fromEntries(['pageMembers', 'displayMemberAs', 'memberAliasDelimiter', 'forceStartExpanded', 'filterMembers', 'overrideMembers', 'fields', 'rulePrompts'].filter(key => args[key] !== undefined).map(key => [key, args[key]]));
    request.app = active.app;
    const result = await new EpmClient(active.server).formData(form, request);
    const contextValidation = assessFormContext(result, args.expectedContext, args.displayMemberAs);
    const contextUsed = context.use({ ...active, form, ...(result.gridInfo?.cubeName ? { cube: result.gridInfo.cubeName } : {}) });
    return text({ contextUsed, source: { kind: 'FORM', name: form, retrievalMode: 'FORM_EXPORT' }, requestMode: 'POST /forms/{idorname}/exportdata', request, lifecycle: { configuredLoadRules: true, automaticRetry: false },
      ...(selectedAnswerContract ? { selectedAnswerContract } : {}), ...(contextValidation ? { contextValidation } : {}), sliceEvidence: gridSliceEvidence(result, request), ...formDataWindow(result, args) });
  }));
  server.registerOperation('get_dashboard_definition', { title: 'Get Dashboard definition', description: 'Read the presentation-friendly saved Dashboard definition by ID or exact name. Match components to runtime data by component key (paneId_position), never array position. Resolve formOptions ahead of effective user preferences.', inputSchema: s.object({ ...scope, dashboard: s.string().min(1).optional() }).strict() }, withError(async args => {
    const active = activeFor(args), dashboard = args.dashboard || active.dashboard;
    if (!dashboard) throw new Error('Missing dashboard.');
    return text({ contextUsed: active, definition: await new EpmClient(active.server).dashboardDefinition(dashboard, active.app) });
  }));
  server.registerOperation('get_dashboard_data', { title: 'Export Dashboard data', description: 'POST Dashboard exportdata returns all/selected components with applied POV, data protocols, partial status, component failures and rule failures. Use this for verified Dashboards instead of get_form_data. Numeric export runs configured Dashboard/form load rules; never automatically retry an indeterminate failure. Use fresh saved definition evidence, reused when available, and match component key paneId_position, not index. svOptions.includeData:false explicitly requests structure only and bypasses load actions. No GET data or style mode.', inputSchema: s.object({ ...scope, dashboard: s.string().min(1).optional(), components: s.array(s.string().min(1)).optional(), globalPov: s.record(s.string(), s.string()).optional(), componentPov: s.record(s.string(), s.record(s.string(), s.string())).optional(), componentRulePrompts: s.record(s.string(), s.unknown()).optional(), svOptions: s.object({ includeData: s.boolean().optional(), includeFormats: s.literal(true).optional(), includeSuppressions: s.literal(true).optional(), includeCellMetadata: s.boolean().optional() }).strict().optional(), selectedAnswerContract: selectedAnswerContractSchema.optional(), maxRows: s.number().int().min(1).max(5000).optional(), maxColumns: s.number().int().min(1).max(5000).optional() }).strict() }, withError(async args => {
    if (args.style !== undefined) throw new Error('Dashboard data has no style mode. Use get_dashboard_definition.');
    const active = activeFor(args), dashboard = args.dashboard || active.dashboard;
    if (!dashboard) throw new Error('Missing dashboard.');
    const selectedAnswerContract = usableSelectedAnswerContract(args.selectedAnswerContract);
    const options = Object.fromEntries(['components', 'globalPov', 'componentPov', 'componentRulePrompts', 'svOptions'].filter(key => args[key] !== undefined).map(key => [key, args[key]]));
    const result = await new EpmClient(active.server).dashboardData(dashboard, { app: active.app, ...options });
    const includeData = args.svOptions?.includeData !== false;
    const components = (result.components || []).map(component => {
      if (!Array.isArray(component.data?.rows)) return component;
      const window = formDataWindow(component.data, args);
      return { ...component, data: window.grid, window: { ...window, grid: undefined } };
    });
    return text({ ...result, components, contextUsed: context.use({ ...active, dashboard }), requestMode: 'POST /dashboards/{idorname}/exportdata', retrievalMode: includeData ? 'DASHBOARD_EXPORT' : 'STRUCTURE_ONLY', ...(includeData ? {} : { valuesAvailable: false }), lifecycle: { configuredLoadRules: includeData, automaticRetry: false }, ...(selectedAnswerContract ? { selectedAnswerContract } : {}) });
  }));
  server.registerOperation('get_user_preferences', { title: 'Get effective user preferences', description: 'Read current-user effective display preferences. Resolve each field with Form/component options first, then these preferences. Planning already applies application defaults; no application-settings call is needed. Preserve server-formatted values and raw numeric data.', inputSchema: s.object(scope).strict() }, withError(async args => {
    const active = activeFor(args);
    return text({ contextUsed: active, preferences: await new EpmClient(active.server).userPreferences(active.app) });
  }));
  server.registerOperation('search_members', { title: 'Search members', description: 'Public deterministic literal EXACT/CONTAINS search over NAME/ALIAS in 1-10 dimensions in one call. Use for unresolved identities, not every coordinate when fresh scoped canonical evidence already suffices. Optional planTypes scopes one or multiple cubes; omission searches application-wide regardless of active cube. Uses the preferred alias table unless specified. Preserve matchEvidence, totalResults and hasMore. Exact-first ordering does not prove uniqueness; never resolve from an incomplete page. No q or fuzzy matching. Use evaluate_member_selection for expressions and get_member for hierarchy expansion.', inputSchema: s.object({
    ...scope, text: s.string().trim().min(1).max(80), dimensions: s.array(s.string().min(1).max(80)).min(1).max(10),
    planTypes: s.array(s.string().min(1).max(80)).min(1).max(10).optional(), matchModes: s.array(s.enum(['EXACT', 'CONTAINS'])).min(1).max(2).optional(), searchFields: s.array(s.enum(['NAME', 'ALIAS'])).min(1).max(2).optional(),
    aliasTableNames: s.array(s.string().min(1).max(80)).min(1).max(10).optional(), fields: s.array(s.string().min(1)).min(1).max(100).optional(), excludeExpensivePropertiesByDefault: s.boolean().optional(), offset: s.number().int().min(0).max(2147483647).optional(), limit: s.number().int().min(1).max(1000).optional()
  }).strict() }, withError(async args => {
    const active = activeFor(args), request = memberSearchPayload(args);
    const result = await new EpmClient(active.server).searchMembers(request, active.app);
    return text({ contextUsed: { server: active.server, app: active.app, planTypes: request.planTypes || null }, request, members: result.items, totalResults: result.totalResults, hasMore: result.hasMore, resolution: assessMemberSearch(result, request) });
  }));
  server.registerOperation('evaluate_member_selection', { title: 'Evaluate member selection', description: 'Evaluate an exact name or known expression such as IDescendants(Total Entity) in one cube/dimension. Use search_members for free-text name/alias discovery. The public request has no offset/limit fields; window locally and disclose incomplete selection evidence.', inputSchema: s.object({ ...scope, planType: s.string().optional(), dimension: s.string().min(1), memberSelectionString: s.string().min(1), aliasTableName: s.string().optional(), fields: s.array(s.string()).optional(), offset: s.number().int().min(0).optional(), limit: s.number().int().min(1).max(5000).optional() }).strict() }, withError(async args => {
    const active = activeFor(args), planType = args.planType || active.planType || active.cube;
    if (!planType) throw new Error('Missing planType.');
    const request = { memberSelectionString: args.memberSelectionString, fields: args.fields || ['id', 'name', 'path', 'parentName', 'businessConceptAssociations'], ...(args.aliasTableName !== undefined ? { aliasTableName: args.aliasTableName } : {}) };
    const result = await new EpmClient(active.server).memberSelection(planType, args.dimension, request, active.app);
    const all = items(result), offset = args.offset ?? 0, limit = args.limit ?? 25, totalResults = result.totalResults ?? all.length;
    const members = all.slice(offset, offset + limit), hasMore = result.hasMore === true || offset + members.length < totalResults;
    return text({ contextUsed: { ...active, planType }, request, members, totalResults, hasMore, window: { mode: 'CLIENT', offset, limit }, completeness: result.hasMore !== true && totalResults === all.length && offset === 0 && !hasMore });
  }));
  server.registerOperation('search_business_concepts', { title: 'Search Business Concepts', description: 'Public keyword/phrase search over governed concept text; does not retrieve values or change metadata.', inputSchema: s.object({ ...scope, text: s.string().min(1), locale: s.string().optional(), limit: s.number().int().min(1).max(20).optional() }).strict() }, withError(async args => {
    const active = activeFor(args), request = Object.fromEntries(['text', 'locale', 'limit'].filter(key => args[key] !== undefined).map(key => [key, args[key]]));
    return text({ contextUsed: active, result: await new EpmClient(active.server).searchBusinessConcepts(request, active.app) });
  }));
  server.registerOperation('get_business_concept_coverage', { title: 'Audit Business Concept coverage', description: 'Read-only direct/derived coverage for readable Forms and Dashboards; does not persist inference.', inputSchema: s.object({ ...scope, objectTypes: s.array(s.enum(['Form', 'Dashboard'])).optional(), limit: s.number().int().min(0).max(1000).optional(), includeUnassociatedReferences: s.boolean().optional(), referenceLimitPerArtifact: s.number().int().min(0).max(1000).optional() }).strict() }, withError(async args => {
    const active = activeFor(args), request = Object.fromEntries(['objectTypes', 'limit', 'includeUnassociatedReferences', 'referenceLimitPerArtifact'].filter(key => args[key] !== undefined).map(key => [key, args[key]]));
    return text({ contextUsed: active, result: await new EpmClient(active.server).businessConceptCoverage(request, active.app) });
  }));
}
