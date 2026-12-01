import { OperationRegistry } from "./registry.js";
import { explorationGuidance as workflowInstructions } from "./guidance.js";
import { outputPath } from './output-files.js';
import { s } from "./input-schema.js";
import { listServers } from './config.js';
import { ContextStore } from './context.js';
import { EpmClient, items } from './epm.js';
import { validateExportDataRequest } from './export-data.js';
import { formDataWindow } from './form-data.js';
import { registerExplorationTools } from './exploration-tools.js';
import { discoveryEnvelope, registerPerformanceTools } from './exploration-performance.js';
import { hostConnection, resolveHostConnection, refreshHostConnections } from './host-connections.js';
import { publicFailure } from './public-errors.js';
import { completeFormGrid, formGrid, formGridReadBack } from './form-patch.js';

const text = value => ({ data: value });
const fail = error => ({ error: publicFailure(error) });
const withError = (handler) => async (args, ...rest) => { try { return await handler(args, ...rest); } catch (error) { return fail(error); } };
const requireActive = (active, ...keys) => {
  const missing = keys.filter((key) => !active[key]);
  if (missing.length) throw new Error(`Missing context: ${missing.join(', ')}. Call use_context or supply it explicitly.`);
  return active;
};
const associationSchema = s.object({ concept: s.string().min(1), relationship: s.string().min(1) });
const formSliceSchema = s.object({ dimensions: s.record(s.string().min(1), s.array(s.string().min(1)).min(1)).refine((dimensions) => Object.keys(dimensions).length > 0, 'dimensions must contain at least one dimension-member selection.') });
const answerContractFields = {
  operation: s.string().min(1),
  exampleId: s.string().min(1).optional(),
  rationale: s.string().min(1).optional()
};
// Required fields must also be visible in the schema supplied to a host.
const selectedAnswerContractSchema = s.discriminatedUnion('selectionBasis', [
  s.object({ ...answerContractFields, selectionBasis: s.literal('EXAMPLE_USED'), exampleId: s.string().min(1) }).passthrough(),
  s.object({ ...answerContractFields, selectionBasis: s.literal('EXAMPLE_ADAPTED'), exampleId: s.string().min(1), rationale: s.string().min(1) }).passthrough(),
  s.object({ ...answerContractFields, selectionBasis: s.literal('NEW_SHAPE'), rationale: s.string().min(1) }).passthrough(),
  s.object({ ...answerContractFields, selectionBasis: s.literal('NEEDS_CLARIFICATION'), rationale: s.string().min(1) }).passthrough()
]);
const usableSelectedAnswerContract = (contract) => {
  if (!contract) return undefined;
  const selected = selectedAnswerContractSchema.parse(contract);
  if (selected.selectionBasis === 'NEEDS_CLARIFICATION') throw new Error('selectedAnswerContract is NEEDS_CLARIFICATION. Resolve the business definition with the caller before retrieving data for an analytical answer.');
  return selected;
};
const conceptFields = ['displayName', 'description', 'synonyms', 'examplePhrases', 'searchKeywords', 'textLocale', 'searchPriority', 'source', 'status', 'parentId'];
const associationKey = ({ concept, relationship }) => `${concept}\u0000${relationship}`;
const uniqueAssociations = (values = []) => [...new Map(values.map((value) => [associationKey(value), value])).values()];
const associationTargetId = (association = {}) => association.objectId || association.id;
const listAllConceptAssociations = async (client, concept, app) => {
  const limit = 5000;
  const result = [];
  for (let offset = 0;; offset += limit) {
    const page = await client.businessConceptAssociations({ app, query: { concept }, offset, limit });
    const pageItems = items(page);
    result.push(...pageItems);
    if (pageItems.length === 0 || result.length >= Number(page.totalResults ?? 0) || pageItems.length < limit) return result;
  }
};
const uniqueAssociationTargets = (targets = []) => {
  const byId = new Map();
  for (const target of targets) {
    const previous = byId.get(target.object.id);
    if (previous && previous.relationship !== target.relationship) throw new Error(`Target '${target.object.id}' was supplied with more than one relationship.`);
    byId.set(target.object.id, target);
  }
  return [...byId.values()];
};
const sampledAssociationChanges = (values = [], sampleLimit = 25) => ({ count: values.length, sample: values.slice(0, sampleLimit), sampleLimit, truncated: values.length > sampleLimit });
const axisMembers = (axis = {}) => Object.fromEntries((axis.dimensions || []).map((dimension, index) => [dimension, axis.members?.[index]]).filter(([, member]) => member !== undefined));
const axisSummary = (axis = {}) => ({ dimensions: axis.dimensions || [], ...(axis.members ? { members: axisMembers(axis) } : {}), ...(axis.segments ? { segments: axis.segments } : {}) });
const gridSliceEvidence = (grid = {}, request = {}) => {
  const gridInfo = grid.gridInfo || {};
  const returnedDimensions = [...(gridInfo.povDimNames || []), ...(gridInfo.pageDimNames || [])];
  const returnedPov = Object.fromEntries(returnedDimensions.map((dimension, index) => [dimension, grid.pov?.[index]]).filter(([, member]) => member !== undefined));
  return {
    requested: {
      ...(request.pageMembers ? { pageMembers: request.pageMembers } : {}),
      ...(request.filterMembers ? { filterMembers: request.filterMembers } : {}),
      ...(request.overrideMembers ? { overrideMembers: request.overrideMembers } : {}),
      ...(request.gridDefinition ? {
        pov: axisSummary(request.gridDefinition.povAxisDefinition),
        rows: axisSummary(request.gridDefinition.rowAxisDefinition),
        columns: axisSummary(request.gridDefinition.columnAxisDefinition)
      } : {})
    },
    returned: {
      ...(gridInfo.cubeName ? { cube: gridInfo.cubeName } : {}),
      ...(Object.keys(returnedPov).length ? { pov: returnedPov } : {}),
      axes: {
        rows: gridInfo.rowDimNames || request.gridDefinition?.rowAxisDefinition?.dimensions || [],
        columns: gridInfo.columnDimNames || request.gridDefinition?.columnAxisDefinition?.dimensions || []
      }
    }
  };
};
const explorationGuidance = (plan = {}) => {
  const recommendation = plan.recommendations?.[0];
  const strategyLabels = { CURATED_ARTIFACT: 'curated artifact', GOVERNED_AD_HOC: 'governed ad hoc export', DIRECT_DISCOVERY: 'direct discovery' };
  const guidance = {
    sourceStrategy: plan.sourceStrategy,
    recommendedSource: strategyLabels[plan.sourceStrategy] || undefined,
    recommendedAction: plan.recommendedAction,
    primaryRecommendation: recommendation ? { rank: recommendation.rank, role: recommendation.role, objectType: recommendation.objectType, objectName: recommendation.objectName, ...(recommendation.formLoadRuleBehavior ? { formLoadRuleBehavior: recommendation.formLoadRuleBehavior } : {}) } : undefined
  };
  if (plan.sourceStrategy === 'CURATED_ARTIFACT' && plan.recommendedAction === 'GET_FORM_DATA' && recommendation?.objectType === 'Form') guidance.nextStep = 'Select the relevant Form using metric, period and scenario evidence, not recommendation position alone. Export it directly with get_form_data and verify the returned slice before answering.';
  if (plan.sourceStrategy === 'GOVERNED_AD_HOC' && plan.recommendedAction === 'EXPORT_DATA') guidance.nextStep = 'Use export_data as a governed ad hoc export; do not describe its result as form-backed.';
  if (plan.sourceStrategy === 'DIRECT_DISCOVERY') guidance.nextStep = 'Continue artifact/member discovery; do not treat export_data as the default next step.';
  if (recommendation?.formLoadRuleBehavior === 'LOAD_RULES_CONFIGURED') guidance.caveat = 'The Form export runs configured before/after-load rules. Preserve callback failures and do not automatically retry an indeterminate export.';
  guidance.validationSequence = [
    'Preserve all resolved member candidates and hierarchy paths.',
    'Use the returned Form export metadata and cells to verify the requested slice, including supported explicit selections. Inspect additional metadata or use find_forms_by_slices only for a specific unresolved identity or compatibility gap, not every override.',
    'Validate structure from returned evidence: confirm the candidate is representable by the selected artifact’s cube, POV/page, row, column, and correlated time selections; no separate preflight read is required when export evidence establishes this.',
    'Validate reporting meaning using already returned governed artifact associations, an explicitly selected confirmed Context Intersection, or other canonical evidence. Do not fetch Context Intersections as a routine prerequisite.',
    'If multiple candidates remain structurally valid but canonical evidence is absent, report the ambiguity and alternatives rather than selecting one by name or matching value alone.'
  ];
  guidance.contextIntersectionCheck = 'Inspect confirmed Semantic Context Intersections only when explicitly requested or needed to close a specific unresolved evidence gap; this is not a retrieval prerequisite. Preserve an already returned exact tuple only when selected by the caller or identified as applicable by governance evidence; never infer, create, or merge one.';
  return Object.fromEntries(Object.entries(guidance).filter(([, value]) => value !== undefined));
};
const uuidPattern = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const requireUuid = (value, parameter) => { if (typeof value !== 'string' || !uuidPattern.test(value)) throw new Error(`${parameter} must be a UUID.`); return value; };
const semanticContextWriteRequired = (confirmWrite) => { if (confirmWrite !== true) throw new Error('Semantic Context Intersection mutations require confirmWrite=true because they change administrator-authored governance metadata.'); };
const contextIntersectionMemberSchema = s.object({ dimension: s.string().min(1), memberId: s.string().regex(uuidPattern, 'memberId must be a UUID.').optional(), memberName: s.string().min(1).optional() }).refine((member) => member.memberId || member.memberName, 'members[].memberId or members[].memberName is required.');
const contextIntersectionPayload = (args) => {
  if (typeof args.name !== 'string' || !args.name.trim()) throw new Error('name is required.');
  if (args.parentId !== undefined && args.parentId !== null) requireUuid(args.parentId, 'parentId');
  const payload = Object.fromEntries(['name', 'description', 'parentId', 'source', 'status', 'provenance', 'members'].filter((key) => args[key] !== undefined).map((key) => [key, args[key]]));
  if (payload.members !== undefined && payload.members !== null) {
    if (!Array.isArray(payload.members)) throw new Error('members must be an array when supplied.');
    payload.members = payload.members.map((member, index) => {
      if (!member || typeof member !== 'object' || typeof member.dimension !== 'string' || !member.dimension.trim()) throw new Error(`members[${index}].dimension is required.`);
      if (!member.memberId && !member.memberName) throw new Error(`members[${index}].memberId or members[${index}].memberName is required.`);
      if (member.memberId) requireUuid(member.memberId, `members[${index}].memberId`);
      return Object.fromEntries(['dimension', 'memberId', 'memberName'].filter((key) => member[key] !== undefined).map((key) => [key, member[key]]));
    });
  }
  return payload;
};
const contextIntersectionSummary = (intersection = {}) => ({ id: intersection.id, name: intersection.name, description: intersection.description, parentId: intersection.parentId, parentName: intersection.parentName, source: intersection.source, status: intersection.status, provenance: intersection.provenance, members: (intersection.members || []).map(({ dimension, memberId, memberName }) => ({ dimension, memberId, memberName })) });
const fieldDiff = (before, after, fields = conceptFields) => Object.fromEntries(fields.filter((field) => JSON.stringify(before?.[field]) !== JSON.stringify(after?.[field])).map((field) => [field, { before: before?.[field], after: after?.[field] }]));
const findConcept = async (client, code, app) => items(await client.businessConcepts(app)).find((concept) => concept.code === code);
const memberOutputFile = outputPath;
const resolveObject = async (client, selector, app) => {
  if (selector.objectId) return { id: selector.objectId };
  const result = items(await client.objects({ app, query: { objectType: selector.objectType, name: selector.name }, limit: 25, fields: ['id', 'name', 'objectType', 'path', 'businessConceptAssociations'] }));
  const matches = result.filter((item) => !selector.path || item.path === selector.path);
  if (matches.length !== 1) throw new Error(`Object selector must resolve to exactly one object; found ${matches.length}. Supply objectId or an exact objectType, name, and path.`);
  return matches[0];
};
const resolveMember = async (client, { name, path }, active, dimension) => {
  const response = await client.memberSelection(active.planType, dimension, { memberSelectionString: name, fields: ['id', 'name', 'path', 'parentName', 'businessConceptAssociations'] }, active.app);
  if (response.hasMore === true || (Number.isInteger(response.totalResults) && response.totalResults > items(response).length)) throw new Error('Member selection is incomplete; uniqueness cannot be established.');
  const matches = items(response).filter((member) => member.name === name && (!path || member.path === path));
  if (matches.length !== 1) throw new Error(`Member '${name}' in ${dimension} must resolve to exactly one member; found ${matches.length}. Supply its exact path when needed.`);
  return matches[0];
};
const mergeMemberAssociations = async (client, active, dimension, members) => {
  const resolved = [];
  for (const requested of members) {
    const member = await resolveMember(client, requested, active, dimension);
    const originalAssociations = member.businessConceptAssociations || [];
    const finalAssociations = uniqueAssociations([...originalAssociations, ...requested.associations]);
    resolved.push({ requested, member, originalAssociations, finalAssociations, changed: finalAssociations.length !== originalAssociations.length });
  }
  const changed = resolved.filter((entry) => entry.changed);
  let batch = { recordsRead: 0, recordsProcessed: 0, recordsRejected: 0 };
  if (changed.length) batch = await client.saveMembersBatch(active.planType, dimension, { returnUpdatedMemberDetails: true, items: changed.map(({ member, finalAssociations }) => ({ id: member.id, name: member.name, businessConceptAssociations: finalAssociations })) }, active.app);
  const verification = [];
  for (const entry of resolved) {
    const reread = await resolveMember(client, entry.requested, active, dimension);
    const actual = reread.businessConceptAssociations || [];
    const missing = entry.requested.associations.filter((association) => !actual.some((value) => associationKey(value) === associationKey(association)));
    verification.push({ name: entry.member.name, path: entry.member.path, verified: missing.length === 0, missing, finalAssociations: actual, originalAssociations: entry.originalAssociations });
  }
  return { batch, verification, processed: resolved.length, rejected: Number(batch.recordsRejected || 0) };
};
export function createOperations() {
  const context = new ContextStore();
  const server = new OperationRegistry({ instructions: workflowInstructions, context });
  server.registerOperation('list_servers', { title: 'List EPM servers', description: 'List current Auth-backed Planning session connections. Refreshes host metadata without probing Planning. Absence is not a reason to require duplicate setup; try the requested server directly or use_rest_connection.', inputSchema: {} }, withError(async () => { await refreshHostConnections(); return text({ servers: listServers(), context: context.get() }); }));
  server.registerOperation('use_rest_connection', { title: 'Use existing EPM REST connection', description: 'Select an existing Auth-backed Planning REST connection by name. Resolves an external connection through the trusted host provider on demand; no credential arguments, registry writes, provisioning, or network validation. Normally pass server directly to the requested exploration tool instead.', inputSchema: { server: s.string().min(1), app: s.string().optional() } }, withError(async args => {
    await resolveHostConnection(args.server);
    return text({ context: context.use(args), connectionReused: true });
  }));
  server.registerOperation('test_server_connection', { title: 'Test EPM server connection', description: 'Perform a read-only authenticated Planning request and report connection status without returning credentials.', inputSchema: { server: s.string().optional(), app: s.string().optional() } }, withError(async (args) => { const active = requireActive(context.resolve(args), 'server'); const result = await new EpmClient(active.server).planTypes(active.app); return text({ contextUsed: active, reachable: true, message: 'Authenticated Planning request completed successfully.', planTypeCount: items(result).length }); }));
  server.registerOperation('use_context', { title: 'Set EPM context', description: 'Set the session server, application, plan type, cube, form, or dashboard used by later tools.', inputSchema: { server: s.string().optional(), app: s.string().optional(), planType: s.string().optional(), cube: s.string().optional(), form: s.string().optional(), dashboard: s.string().optional() } }, withError(async (args) => text({ context: context.use(args) })));
  server.registerOperation('get_context', { title: 'Get EPM context', description: 'Show the active operation-session EPM context.', inputSchema: {} }, withError(async () => text({ context: context.get() })));
  server.registerOperation('list_applications', { title: 'List Planning applications', description: 'List applications on a selected server. Selecting a server establishes its configured default application as the conversational context.', inputSchema: { server: s.string().optional() } }, withError(async ({ server: serverName }) => { const active = context.use({ server: serverName }); const result = await new EpmClient(active.server).applications(); return text({ contextUsed: active, applications: items(result) }); }));
  server.registerOperation('get_app_summary', { title: 'Get compact application summary', description: 'Return the server-generated Markdown overview of the selected Planning application: plan types, dimensions, and either full or sampled member hierarchies. Use this for technical orientation or direct-exploration fallback. For a natural-language business-data question, first use discover_by_business_concept and follow its explorationPlan when appropriate. fullHierarchyThreshold controls when a dimension is shown in full; dimensionsToInclude narrows the overview; aliasTable controls member labels. Read-only.', inputSchema: { server: s.string().optional(), app: s.string().optional(), fullHierarchyThreshold: s.number().int().min(1).max(10000).optional(), aliasTable: s.string().optional(), dimensionsToInclude: s.array(s.string()).optional() } }, withError(async (args) => { const active = requireActive(context.resolve(args), 'server'); const summary = await new EpmClient(active.server).appSummary({ app: active.app, fullHierarchyThreshold: args.fullHierarchyThreshold, aliasTable: args.aliasTable, dimensionsToInclude: args.dimensionsToInclude }); return text({ contextUsed: active, summary }); }));
  server.registerOperation('list_plan_types', { title: 'List plan types', description: 'List plan types/cubes for the selected or current EPM application.', inputSchema: { server: s.string().optional(), app: s.string().optional() } }, withError(async (args) => { const active = requireActive(context.resolve(args), 'server'); const result = await new EpmClient(active.server).planTypes(active.app); return text({ contextUsed: active, planTypes: items(result) }); }));
  server.registerOperation('list_dimensions', { title: 'List dimensions', description: 'List dimensions for the selected Planning application. With planType, returns that plan type’s dimensions; otherwise returns application-level dimensions. Application-wide listing unions public cube dimensions and retains availablePlanTypes. fields narrows returned metadata.', inputSchema: { server: s.string().optional(), app: s.string().optional(), planType: s.string().optional(), fields: s.array(s.string()).optional() } }, withError(async (args) => { const active = requireActive(context.resolve(args), 'server'); const client = new EpmClient(active.server); const result = active.planType ? await client.dimensions(active.planType, args.fields, active.app) : await client.applicationDimensions(args.fields, active.app); return text({ contextUsed: active, dimensions: items(result) }); }));
  server.registerOperation('get_objects', { title: 'Query Planning objects', description: 'Read-only query for Planning artifacts. Use objectType="Form" to find individual forms and objectType="Composite Form" to find dashboard artifacts. Retrieve individual-form grids with get_form_data; retrieve supported Dashboard runtime data with get_dashboard_data. Other supported object types include Rule, Ruleset, Folder, and Template. Supply objectType, id, or a Mongo-style query. nameContains adds a case-insensitive name match. The response is capped at 250 objects; use offset for more.', inputSchema: { server: s.string().optional(), app: s.string().optional(), objectType: s.string().optional(), id: s.string().optional(), query: s.record(s.string(), s.unknown()).optional(), nameContains: s.string().optional(), offset: s.number().int().min(0).optional(), limit: s.number().int().min(1).max(250).optional(), fields: s.array(s.string()).optional(), orderBy: s.string().optional() } }, withError(async (args) => {
    const active = requireActive(context.resolve(args), 'server');
    const query = { ...(args.query || {}) };
    if (args.objectType) query.objectType = args.objectType;
    if (args.id) query.id = args.id;
    if (args.nameContains) query.name = { $regex: `.*${args.nameContains.replace(/[.*+?^${}()|[\\]\\]/g, '\\$&')}.*`, $options: 'i' };
    if (!query.objectType && !query.id) throw new Error('get_objects requires objectType, id, or a query containing objectType or id.');
    const result = await new EpmClient(active.server).objects({ app: active.app, query, offset: args.offset, limit: args.limit, fields: args.fields, orderBy: args.orderBy });
    return text({ contextUsed: active, query, ...result, items: items(result) });
  }));
  server.registerOperation('get_semantic_foundation_context', { title: 'Get Semantic Foundation context', description: 'Retrieve read-only live semantic context for the application, including fiscal-calendar, plan-type, and substitution-variable information with source and semantic-status metadata.', inputSchema: { server: s.string().optional(), app: s.string().optional() } }, withError(async (args) => {
    const active = requireActive(context.resolve(args), 'server');
    return text({ contextUsed: active, semanticFoundationContext: await new EpmClient(active.server).semanticFoundationContext(active.app) });
  }));
  server.registerOperation('export_semantic_foundation_workbook', { title: 'Export Semantic Foundation workbook', description: 'Default for exporting, downloading or saving Business Concepts and associations to a file unless another format or scope is explicitly requested; use this server-generated workbook instead of assembling metadata JSON locally. Administrator-only: export governed semantic metadata—Business Concepts, associations, Semantic Context Intersections, and ordered tuple members—to a workbook in the Planning Outbox. The returned fileName is an Outbox filename, not a local download; retrieve it through the authenticated file-download workflow when a download is requested. For edited local workbooks, upload to the repository root without extDirPath before calling import_semantic_foundation_workbook with the basename. Both workbook endpoints operate only on Planning Outbox/Inbox filenames. Member-association portability is server-managed: it resolves existing members UUID-first, then by dimension-qualified member name; this tool does not construct or transform references, create outline members, or perform an OLU import.', inputSchema: { server: s.string().optional(), app: s.string().optional(), fileName: s.string().min(1).optional() } }, withError(async (args) => {
    const active = requireActive(context.resolve(args), 'server');
    const result = await new EpmClient(active.server).exportSemanticFoundationWorkbook({ fileName: args.fileName }, active.app);
    return text({ contextUsed: active, outbox: true, workbook: result, diagnostics: result.diagnostics || [], guidance: 'The server-generated workbook is in the Planning Outbox, not downloaded locally. For a download, retrieve the returned fileName through the authenticated file-download workflow; do not rebuild the workbook from JSON.' });
  }));
  server.registerOperation('import_semantic_foundation_workbook', { title: 'Import Semantic Foundation workbook', description: 'Administrator-only: validate or import a governed semantic-metadata workbook already present in the Planning Inbox. VALIDATE is the default and changes no metadata. MERGE imports valid independent rows, uses server authorization. REPLACE is destructive, requires the server-defined confirmReplace=true, and rejects validation errors. Row diagnostics include sheet, row, code and message. Member portability is server-managed through UUID or dimension-qualified names. Upload local workbooks to the repository root, omitting extDirPath; pass only the basename. Keep Existing sheets as the baseline and edit Proposed sheets.', inputSchema: { server: s.string().optional(), app: s.string().optional(), fileName: s.string().min(1), mode: s.enum(['VALIDATE', 'MERGE', 'REPLACE']).default('VALIDATE'), confirmReplace: s.boolean().optional(), confirmWrite: s.boolean().optional() } }, withError(async (args) => {
    const mode = args.mode || 'VALIDATE';
    if (mode === 'REPLACE' && args.confirmReplace !== true) throw new Error('REPLACE deletes the current governed semantic catalog. Set confirmReplace=true only after reviewing the Planning Inbox workbook and its scope.');
    const active = requireActive(context.resolve(args), 'server');
    const result = await new EpmClient(active.server).importSemanticFoundationWorkbook({ fileName: args.fileName, mode, confirmReplace: args.confirmReplace }, active.app);
    return text({ contextUsed: active, inbox: true, request: { fileName: args.fileName, mode, ...(mode === 'REPLACE' ? { confirmReplace: true } : {}) }, workbook: result, diagnostics: result.diagnostics || [], guidance: mode === 'VALIDATE' ? 'VALIDATE performs no metadata mutation and reports all row issues.' : mode === 'MERGE' ? 'MERGE imported valid independent rows and reported/skipped invalid rows.' : 'REPLACE applied the Planning Inbox workbook after explicit destructive confirmation and only when validation reported no errors.' });
  }));
  server.registerOperation('resolve_semantic_pov', { title: 'Resolve semantic POV', description: 'Resolve a conservative, evidence-backed Planning point of view from natural-language text, optional explicit dimension selections, and optional time intent. Read-only: this proposes selections and does not retrieve Planning data. Keep returned timeTuples correlated; do not expand them into a Cartesian product.', inputSchema: { server: s.string().optional(), app: s.string().optional(), text: s.string().min(1), locale: s.string().min(1).optional(), planType: s.string().min(1).optional(), formName: s.string().min(1).optional(), timeIntent: s.object({ mode: s.enum(['AUTO', 'EXPLICIT']).optional(), years: s.array(s.string().min(1)).optional() }).optional(), pov: s.record(s.string().min(1), s.string().min(1)).optional() } }, withError(async (args) => {
    const active = requireActive(context.resolve(args), 'server');
    const request = Object.fromEntries(['text', 'locale', 'planType', 'formName', 'timeIntent', 'pov'].filter((key) => args[key] !== undefined).map((key) => [key, args[key]]));
    return text({ contextUsed: active, request, semanticPov: await new EpmClient(active.server).resolveSemanticPov(request, active.app) });
  }));
  server.registerOperation('list_semantic_context_intersections', { title: 'List Semantic Context Intersections', description: 'List shared, named administrator-authored Semantic Context Intersections. Each optional tuple is a correlated exact set of dimension/member selections; parentage is organizational only and does not cause tuple inheritance. Read-only.', inputSchema: { server: s.string().optional(), app: s.string().optional(), offset: s.number().int().min(0).optional(), limit: s.number().int().min(1).max(100).optional() } }, withError(async (args) => {
    const active = requireActive(context.resolve(args), 'server');
    const offset = args.offset ?? 0;
    const limit = args.limit ?? 25;
    if (!Number.isInteger(offset) || offset < 0) throw new Error('offset must be a non-negative integer.');
    if (!Number.isInteger(limit) || limit < 1 || limit > 100) throw new Error('limit must be an integer from 1 through 100.');
    const result = await new EpmClient(active.server).semanticContextIntersections({ app: active.app, offset, limit });
    const intersections = items(result);
    const summary = { returned: intersections.length, totalResults: result.totalResults ?? intersections.length, hasMore: Boolean(result.hasMore) };
    if (intersections.length === 0) summary.message = 'The application has no saved Context Intersections.';
    return text({ contextUsed: active, request: { offset, limit }, summary, intersections: intersections.map(contextIntersectionSummary), raw: result });
  }));
  server.registerOperation('get_semantic_context_intersection', { title: 'Get Semantic Context Intersection', description: 'Retrieve one shared Semantic Context Intersection by UUID. The returned tuple is an exact correlated selection and does not inherit selections from its organizational parent. Read-only.', inputSchema: { server: s.string().optional(), app: s.string().optional(), id: s.string().regex(uuidPattern, 'id must be a UUID.') } }, withError(async (args) => {
    const active = requireActive(context.resolve(args), 'server');
    requireUuid(args.id, 'id');
    const result = await new EpmClient(active.server).semanticContextIntersection(args.id, active.app);
    return text({ contextUsed: active, intersection: contextIntersectionSummary(result), raw: result });
  }));
  server.registerOperation('create_semantic_context_intersection', { title: 'Create Semantic Context Intersection', description: 'Create administrator-authored shared semantic metadata with an optional correlated exact tuple. Never use this to persist AI inference. Requires confirmWrite=true and administrator authorization. Output-only identifiers and member ordinals are not accepted.', inputSchema: { server: s.string().optional(), app: s.string().optional(), name: s.string().min(1), description: s.string().nullable().optional(), parentId: s.string().regex(uuidPattern, 'parentId must be a UUID.').nullable().optional(), source: s.enum(['CUSTOMER', 'ORACLE', 'INFERRED']).nullable().optional(), status: s.enum(['DRAFT', 'CONFIRMED', 'RETIRED']).nullable().optional(), provenance: s.string().nullable().optional(), members: s.array(contextIntersectionMemberSchema).nullable().optional(), confirmWrite: s.boolean().optional() } }, withError(async (args) => {
    semanticContextWriteRequired(args.confirmWrite);
    const active = requireActive(context.resolve(args), 'server');
    const request = contextIntersectionPayload(args);
    const result = await new EpmClient(active.server).createSemanticContextIntersection(request, active.app);
    return text({ contextUsed: active, request, intersection: contextIntersectionSummary(result), raw: result });
  }));
  server.registerOperation('replace_semantic_context_intersection', { title: 'Replace Semantic Context Intersection', description: 'Replace administrator-authored Semantic Context Intersection metadata and its exact tuple by UUID. Omitting members clears the tuple; omitting parentId makes it a root. Requires confirmWrite=true and administrator authorization. Output-only identifiers and member ordinals are not accepted.', inputSchema: { server: s.string().optional(), app: s.string().optional(), id: s.string().regex(uuidPattern, 'id must be a UUID.'), name: s.string().min(1), description: s.string().nullable().optional(), parentId: s.string().regex(uuidPattern, 'parentId must be a UUID.').nullable().optional(), source: s.enum(['CUSTOMER', 'ORACLE', 'INFERRED']).nullable().optional(), status: s.enum(['DRAFT', 'CONFIRMED', 'RETIRED']).nullable().optional(), provenance: s.string().nullable().optional(), members: s.array(contextIntersectionMemberSchema).nullable().optional(), confirmWrite: s.boolean().optional() } }, withError(async (args) => {
    semanticContextWriteRequired(args.confirmWrite);
    const active = requireActive(context.resolve(args), 'server');
    requireUuid(args.id, 'id');
    const request = contextIntersectionPayload(args);
    const result = await new EpmClient(active.server).replaceSemanticContextIntersection(args.id, request, active.app);
    return text({ contextUsed: active, request, intersection: contextIntersectionSummary(result), raw: result });
  }));
  server.registerOperation('delete_semantic_context_intersection', { title: 'Delete Semantic Context Intersection', description: 'Delete one administrator-authored Semantic Context Intersection by UUID. Deletion is rejected when it has children. Requires confirmWrite=true and administrator authorization.', inputSchema: { server: s.string().optional(), app: s.string().optional(), id: s.string().regex(uuidPattern, 'id must be a UUID.'), confirmWrite: s.boolean().optional() } }, withError(async (args) => {
    semanticContextWriteRequired(args.confirmWrite);
    const active = requireActive(context.resolve(args), 'server');
    requireUuid(args.id, 'id');
    await new EpmClient(active.server).deleteSemanticContextIntersection(args.id, active.app);
    return text({ contextUsed: active, status: 'APPLIED', id: args.id });
  }));
  server.registerOperation('find_forms_by_slices', { title: 'Find forms by member slices', description: 'Find caller-readable forms that can represent one or more required correlated member intersections. Optional gap-resolution tool when returned Form export evidence or existing metadata cannot establish structural support, including new unverified page/filter overrides. Do not make this a prerequisite for an ordinary relevant Form export. A match proves representability, not that a candidate is the canonical reporting interpretation; require governed artifact/context evidence for that claim. Each requiredSlices item is an alternative; all dimension/member selections within that item must be represented together. preferredSlices influence ranking only and never exclude a hard match. By default returns confirmed matches plus summary counts; set includeDiagnostics=true to include readable no-match and indeterminate diagnostics. headerPreviewLimit and headerPreviewFormLimit opt into bounded runtime header evidence. This POST operation is read-only and does not load form data cells or expose cached form selections.', inputSchema: { server: s.string().optional(), app: s.string().optional(), requiredSlices: s.array(formSliceSchema).min(1), preferredSlices: s.array(formSliceSchema).optional(), candidateFormNames: s.array(s.string().min(1)).optional(), includeDiagnostics: s.boolean().optional(), headerPreviewLimit: s.number().int().min(0).max(100).optional(), headerPreviewFormLimit: s.number().int().min(0).max(50).optional() } }, withError(async (args) => {
    const active = requireActive(context.resolve(args), 'server');
    const request = Object.fromEntries(['requiredSlices', 'preferredSlices', 'candidateFormNames', 'includeDiagnostics', 'headerPreviewLimit', 'headerPreviewFormLimit'].filter((key) => args[key] !== undefined).map((key) => [key, args[key]]));
    const result = await new EpmClient(active.server).findFormsBySlices(request, active.app);
    return text({ contextUsed: active, request, matches: result.matches || [], summary: result.summary || {}, ...(result.diagnostics !== undefined ? { diagnostics: result.diagnostics } : {}) });
  }));
  server.registerOperation('get_form_definition', { title: 'Get form definition', description: 'Retrieve a Planning form definition by UUID or exact name. Use includeAllProperties for complete saved dimension and segment property groups, or request either group independently. Read-only.', inputSchema: { server: s.string().optional(), app: s.string().optional(), idOrName: s.string().min(1), includeDimensionProperties: s.boolean().optional(), includeSegmentProperties: s.boolean().optional(), includeAllProperties: s.boolean().optional() } }, withError(async (args) => {
    const active = requireActive(context.resolve(args), 'server');
    const options = Object.fromEntries(['includeDimensionProperties', 'includeSegmentProperties', 'includeAllProperties'].filter((key) => args[key] !== undefined).map((key) => [key, args[key]]));
    return text({ contextUsed: active, idOrName: args.idOrName, options, formDefinition: await new EpmClient(active.server).formDefinition(args.idOrName, { app: active.app, ...options }) });
  }));
  server.registerOperation('create_form_definition', { title: 'Create form definition', description: 'Create a Planning form definition from the documented form-definition payload. This can create a form and requires confirmWrite=true. Use get_form_definition first when modifying an existing form.', inputSchema: { server: s.string().optional(), app: s.string().optional(), confirmWrite: s.boolean().optional(), definition: s.record(s.string(), s.unknown()) } }, withError(async (args) => {
    if (args.confirmWrite !== true) throw new Error('Creating a form definition can change EPM artifacts. Set confirmWrite=true only after reviewing the complete definition payload.');
    const active = requireActive(context.resolve(args), 'server');
    return text({ contextUsed: active, requestMode: 'POST /formdefinitions', formDefinition: await new EpmClient(active.server).createFormDefinition(args.definition, active.app) });
  }));
  server.registerOperation('patch_form_definition', { title: 'Patch form definition', description: 'Update a Planning form definition identified by UUID or exact name. Read the saved form and include its complete gridDefinition, including POV, page, row and column axes, even when changing only rules or metadata. The operation checks the saved axes before and after PATCH and requires confirmWrite=true.', inputSchema: { server: s.string().optional(), app: s.string().optional(), idOrName: s.string().min(1), confirmWrite: s.boolean().optional(), patch: s.record(s.string(), s.unknown()) } }, withError(async (args) => {
    if (args.confirmWrite !== true) throw new Error('Patching a form definition can change EPM artifacts. Set confirmWrite=true only after reviewing the complete patch payload.');
    const active = requireActive(context.resolve(args), 'server');
    const client = new EpmClient(active.server);
    const before = await client.formDefinition(args.idOrName, { app: active.app });
    if (!completeFormGrid(formGrid(before), args.patch.gridDefinition)) {
      throw Object.assign(new Error('Form PATCH requires complete saved grid axes.'), { code: 'EPM_ARGUMENT_INVALID' });
    }
    const updated = await client.patchFormDefinition(args.idOrName, args.patch, active.app);
    let readBack;
    try { readBack = await client.formDefinition(args.idOrName, { app: active.app }); }
    catch { /* A completed write without read-back is unverified. */ }
    if (!formGridReadBack(args.patch.gridDefinition, formGrid(readBack))) {
      throw Object.assign(new Error('Form PATCH may have completed but grid axes did not verify. Do not retry automatically.'), { code: 'EPM_WRITE_UNVERIFIED' });
    }
    return text({ contextUsed: active, requestMode: 'PATCH /formdefinitions/{idOrName}', idOrName: args.idOrName, formDefinition: updated, formAxesVerified: true });
  }));
  registerExplorationTools(server, context, { text, withError, requireActive, selectedAnswerContractSchema, usableSelectedAnswerContract, gridSliceEvidence });
  registerPerformanceTools(server, context, { text, withError, requireActive, explorationGuidance });
  server.registerOperation('export_data', { title: 'Export ad hoc Planning data', description: 'Read-only data retrieval without a saved form. For an unknown natural-language business-data source, use discover_by_business_concept once and follow compatible explorationPlan evidence; reuse fresh grounding instead of repeating discovery. Optionally attach selectedAnswerContract when useful for analysis; omit it for straightforward lookups. Use export_data for a bounded, structurally incompatible form request or when no accessible form/dashboard can return the required slice; label the evidence as an ad hoc export, never as form-backed. A successful export confirms the supplied slice was retrieved; matching values do not establish that an alternate member is the canonical reporting interpretation. Direct technical requests and the NO_RELEVANT_CONCEPTS or INSUFFICIENT_GROUNDING direct-exploration fallback may proceed directly. Use only the exact dimensions and members needed, and validate the returned POV, row/column selections, and correlated time tuple before answering. gridRequest requires gridDefinition. POV members are one flat string array aligned to dimensions, for example: {"povAxisDefinition":{"dimensions":["Scenario","Version"],"members":["Budget","Final"]}}. Row/column segments are three-level member-list matrices, for example: {"rowAxisDefinition":{"dimensions":["Cost_Center"],"segments":[[["ENT001","ENT002"]]]}}. Each segment contains one member list per axis dimension, and those lists are cross-joined within that segment. Use member names, not aliases. Optional gridDefinition flags are suppressMissingBlocks, suppressMissingRows, suppressMissingColumns, suppressMissingRowsNative, suppressMissingSuppressesZero, suppressInvalidScenarioTps, suppressInvalidColumns, suppressInvalidRows, and predictionSupportForDynCalcMbrs. The backend automatic-segment option is not supported by this bounded adapter. Optional top-level flags are exportPlanningData and formatPercetageAsPercent. For a user-designed asymmetric slice, prefer get_form_data. Explicit literal row/column axes are required and counted before execution. Defaults are 50 rows and 50 columns; overrides are 1-5000 per axis with a 250000-cell request ceiling. Resolve expanding selections first; autoCorrectSegments:true is rejected. Display windowing is separate from server evaluation bounds.', inputSchema: { server: s.string().optional(), app: s.string().optional(), planType: s.string().optional(), gridRequest: s.record(s.string(), s.unknown()), selectedAnswerContract: selectedAnswerContractSchema.optional(), maxRows: s.number().int().min(1).max(5000).optional(), maxColumns: s.number().int().min(1).max(5000).optional() } }, withError(async (args) => {
    const active = requireActive(context.resolve(args), 'server'); const planType = args.planType || active.planType || active.cube;
    const selectedAnswerContract = usableSelectedAnswerContract(args.selectedAnswerContract);
    if (!planType) throw new Error('Missing planType. Supply it or set it with use_context.');
    const requestBounds = validateExportDataRequest(args.gridRequest, { maxRows: args.maxRows, maxColumns: args.maxColumns });
    const result = await new EpmClient(active.server).exportData(planType, args.gridRequest, { app: active.app, maxRows: args.maxRows, maxColumns: args.maxColumns });
    return text({ contextUsed: { ...active, planType }, source: { kind: 'AD_HOC_EXPORT', planType }, requestMode: 'POST /plantypes/{plantype}/exportdata', planType, requestBounds, ...(selectedAnswerContract ? { selectedAnswerContract } : {}), sliceEvidence: gridSliceEvidence(result, args.gridRequest), ...formDataWindow(result, { maxRows: args.maxRows, maxColumns: args.maxColumns }) });
  }));
  server.registerOperation('get_substitution_variables', { title: 'Get substitution variables', description: 'List all substitution-variable definitions visible in the application, including application-scope values (planType "ALL") and plan-type-specific values. A cube-specific definition with the same name overrides the ALL value in that cube. Supplying name retrieves that named application-level variable; use the full list to inspect cube-specific overrides. Read-only.', inputSchema: { server: s.string().optional(), app: s.string().optional(), name: s.string().optional() } }, withError(async (args) => { const active = requireActive(context.resolve(args), 'server'); const result = await new EpmClient(active.server).substitutionVariables({ app: active.app, name: args.name }); return text({ contextUsed: active, substitutionVariables: args.name ? result : items(result) }); }));
  server.registerOperation('get_user_pov', { title: 'Get current EPM user POV', description: 'Return the authenticated EPM user’s saved Planning POV preferences: the most-recently-used (MRU) member selections that EPM uses as that user’s working context. Use these as hints when building a grid or choosing a form page, not as proof of the user’s current business question. This is EPM server state, distinct from get_context, which is the operation conversation context. Read-only.', inputSchema: { server: s.string().optional(), app: s.string().optional() } }, withError(async (args) => { const active = requireActive(context.resolve(args), 'server'); return text({ contextUsed: active, userPov: await new EpmClient(active.server).userPov({ app: active.app }) }); }));
  server.registerOperation('call_planning_rest', { title: 'Call Planning REST fallback', description: 'Disabled by default. A trusted host can allow exact reviewed public GET routes within /applications/{app}. This is not a write bypass: POST, PUT, PATCH and DELETE are denied by policy. Authentication belongs to shared Auth.', inputSchema: { server: s.string().optional(), app: s.string().optional(), path: s.string().min(1), method: s.enum(['GET', 'POST', 'PUT', 'PATCH', 'DELETE']).default('GET'), body: s.record(s.string(), s.unknown()).optional(), confirmWrite: s.boolean().optional() } }, withError(async (args) => {
    const active = requireActive(context.resolve(args), 'server', 'app');
    if (!args.path.startsWith('/applications/{app}')) throw new Error('path must begin with /applications/{app} so the active application context is used. Example: /applications/{app}/substitutionvariables');
    if (args.method !== 'GET' && args.confirmWrite !== true) throw new Error(`${args.method} can change EPM state. Set confirmWrite=true only after reviewing the exact path and body.`);
    const result = await new EpmClient(active.server).request('rest', args.path.replaceAll('{app}', encodeURIComponent(active.app)), { method: args.method, body: args.body });
    return text({ contextUsed: active, request: { family: 'rest', method: args.method, path: args.path, hasBody: args.body !== undefined }, result });
  }));
  server.registerOperation('import_data_slice', { title: 'Import Planning data slice', description: 'Write a grid of values to a Planning plan type using the current importDataSlice request contract. Use dryRun:true first: dry-run validates the grid and does not persist data. A non-dry-run request can change cells, cell notes, supporting details, and aggregation state, so it requires confirmWrite:true. The full importRequest is passed through for current controls such as dataGrid, aggregateEssbaseData, cellNotesOption, dateFormat, strictDateValidation, dryRun, and customParams.', inputSchema: { server: s.string().optional(), app: s.string().optional(), planType: s.string().optional(), importRequest: s.record(s.string(), s.unknown()), confirmWrite: s.boolean().optional() } }, withError(async (args) => {
    const active = requireActive(context.resolve(args), 'server'); const planType = args.planType || active.planType || active.cube;
    if (!planType) throw new Error('Missing planType. Supply it or set it with use_context.');
    if (args.importRequest.dryRun !== true && args.confirmWrite !== true) throw new Error('This import can write EPM data. First use importRequest.dryRun=true, or set confirmWrite=true only after reviewing the exact request.');
    const result = await new EpmClient(active.server).importDataSlice(planType, args.importRequest, { app: active.app });
    return text({ contextUsed: active, requestMode: 'POST /plantypes/{plantype}/importdataslice', dryRun: args.importRequest.dryRun === true, status: result });
  }));
  server.registerOperation('get_member', { title: 'Get member hierarchy', description: 'Retrieve application-level member metadata and hierarchy; plan type is not used because Planning resolves members from the application dimension. Without outputFile, depth is limited to 0–5 and omitted fields use the compact default. To export a potentially large hierarchy, provide outputFile (a relative path under .epm-output/): depth=-1 is then allowed, and omitting fields requests all Planning fields. The file is written atomically and an existing file requires overwrite=true. Read-only.', inputSchema: { server: s.string().optional(), app: s.string().optional(), dimension: s.string(), member: s.string(), depth: s.number().int().min(-1).max(5).default(2), fields: s.array(s.string()).optional(), outputFile: s.string().min(1).optional(), overwrite: s.boolean().optional() } }, withError(async (args) => {
    const active = requireActive(context.resolve(args), 'server');
    const contextUsed = { server: active.server, app: active.app };
    if (args.depth === -1 && !args.outputFile) throw new Error('depth=-1 requires outputFile so the full hierarchy is not returned in the tool response.');
    const client = new EpmClient(active.server);
    if (!args.outputFile) return text({ contextUsed, mode: 'inline', request: { dimension: args.dimension, member: args.member, depth: args.depth, fields: args.fields || ['name', 'alias', 'children'] }, member: await client.member(args.dimension, args.member, args.depth, args.fields || ['name', 'alias', 'children'], active.app) });
    const outputFile = memberOutputFile(args.outputFile);
    const metadata = await client.memberToFile(args.dimension, args.member, args.depth, args.fields === undefined ? null : args.fields, active.app, outputFile, { overwrite: args.overwrite === true });
    return text({ contextUsed, mode: 'file', request: { dimension: args.dimension, member: args.member, depth: args.depth, fields: args.fields === undefined ? 'all' : args.fields }, file: { path: outputFile, bytes: metadata.bytes, sha256: metadata.sha256, mediaType: 'application/json', overwritten: args.overwrite === true }, summary: { name: args.member, path: `/${args.dimension}/${args.member}` }, warnings: ['The hierarchy was written to a file and was not included in the tool response.'] });
  }));
  server.registerOperation('list_business_concepts', {
    title: 'List Business Concepts',
    description: 'List governed Business Concepts with one fresh REST read. For summaries, prefer responseMode=COMPACT; optional nameContains applies case-insensitive literal OR matching over code and displayName locally. Omit nameContains for a complete inventory or semantic interpretation. Reuse the returned result within the question; do not list again merely to filter, format or obtain association IDs. FULL is the backward-compatible default. No completed-result cache is added.',
    inputSchema: {
      server: s.string().optional(), app: s.string().optional(),
      responseMode: s.enum(['COMPACT', 'FULL']).optional(),
      nameContains: s.union([s.string().trim().min(1).max(200),
        s.array(s.string().trim().min(1).max(200)).min(1).max(20)]).optional()
    }
  }, withError(async args => {
    const active = requireActive(context.resolve(args), 'server');
    const result = await new EpmClient(active.server).businessConcepts(active.app);
    const mode = args.responseMode || 'FULL';
    const terms = args.nameContains === undefined ? [] : Array.isArray(args.nameContains) ? args.nameContains : [args.nameContains];
    const hasView = args.responseMode !== undefined || terms.length > 0;
    const all = hasView ? Array.isArray(result) ? result : result?.items : items(result);
    if (hasView && (!Array.isArray(all) || all.some(concept => !concept || typeof concept !== 'object' || Array.isArray(concept)))) {
      throw Object.assign(new Error('Planning returned an unsupported Business Concept collection.'), { code: 'EPM_RESPONSE_INVALID' });
    }
    const lowered = terms.map(term => term.toLowerCase());
    const matched = lowered.length ? all.filter(concept => lowered.some(term => [concept.code, concept.displayName]
      .some(value => typeof value === 'string' && value.toLowerCase().includes(term)))) : all;
    const fields = ['id', 'code', 'displayName', 'description', 'source', 'status', 'parentId'];
    const concepts = mode === 'COMPACT' ? matched.map(concept => Object.fromEntries(fields
      .filter(key => Object.hasOwn(concept, key)).map(key => [key, concept[key]]))) : matched;
    return text({ contextUsed: active, businessConcepts: concepts,
      ...(hasView ? { responseMode: mode, selection: { nameContains: terms,
        matching: 'CASE_INSENSITIVE_LITERAL_OR_CODE_OR_DISPLAY_NAME', scope: 'RETURNED_CONCEPTS_ONLY',
        availableCount: all.length, returnedCount: concepts.length,
        ...(mode === 'COMPACT' ? { projectedFields: fields } : {}) },
        ...(!Array.isArray(result) && (result.hasMore !== undefined || result.totalResults !== undefined)
          ? { sourcePaging: { ...(result.hasMore !== undefined ? { hasMore: result.hasMore } : {}),
            ...(result.totalResults !== undefined ? { totalResults: result.totalResults } : {}) } } : {}) } : {}) });
  }));
  server.registerOperation('resolve_business_concepts', { title: 'Resolve Business Concepts', description: 'Map natural-language intent to governed Business Concepts before searching forms, dashboards, members, or data. Read-only.', inputSchema: { server: s.string().optional(), app: s.string().optional(), text: s.string().min(1), locale: s.string().optional(), limit: s.number().int().min(1).max(20).optional() } }, withError(async (args) => { const active = requireActive(context.resolve(args), 'server'); return text({ contextUsed: active, resolution: await new EpmClient(active.server).resolveBusinessConcepts(args.text, { app: active.app, locale: args.locale, limit: args.limit }) }); }));
  server.registerOperation('discover_by_business_concept', {
    title: 'Prepare Business Concept data exploration',
    description: 'Ground one distinct business question; do not batch unrelated questions. Preserve multiple member candidates and all paths; never merge them or choose by name alone. Follow explorationPlan: CURATED_ARTIFACT/GET_FORM_DATA prefers the compatible Form supported by metric, period and scenario evidence; GOVERNED_AD_HOC/EXPORT_DATA permits governed ad hoc; DIRECT_DISCOVERY continues discovery. Full Form evidence stays in discovery.objects.Form.items. The server does not infer an answer contract: the caller selects the answer shape. Does not retrieve values or choose ambiguous members. LOAD_RULES_CONFIGURED means POST exports run configured callbacks, never automatically retried. COMPACT removes duplicate plan/semantic fields already at top level; FULL preserves the original envelope. prepare_exploration can combine this with an optional resolved Form-slice check.',
    inputSchema: s.object({ server: s.string().optional(), app: s.string().optional(), planType: s.string().optional(), text: s.string().min(1), locale: s.string().optional(), conceptLimit: s.number().int().min(1).max(20).optional(), limitPerType: s.number().int().min(1).max(100).optional(), objectTypes: s.array(s.string()).optional(), dimensions: s.array(s.string()).optional(), responseMode: s.enum(['COMPACT', 'FULL']).optional() }).strict()
  }, withError(async args => {
    const active = requireActive(context.resolve(args), 'server');
    const discovery = await new EpmClient(active.server).discoverBusinessConcepts(args.text, { app: active.app, planType: active.planType || active.cube, locale: args.locale, conceptLimit: args.conceptLimit, limitPerType: args.limitPerType, objectTypes: args.objectTypes, dimensions: args.dimensions });
    return text(discoveryEnvelope(discovery, active, explorationGuidance, args.responseMode));
  }));
  server.registerOperation('get_business_concept', { title: 'Get Business Concept', description: 'Return one complete governed Business Concept definition. Use only for required fields missing from available evidence, an explicit full-definition request or a write-preservation read; do not routinely follow an inventory with this call. Read-only.', inputSchema: { server: s.string().optional(), app: s.string().optional(), codeOrId: s.string().min(1) } }, withError(async (args) => { const active = requireActive(context.resolve(args), 'server'); return text({ contextUsed: active, businessConcept: await new EpmClient(active.server).businessConcept(args.codeOrId, active.app) }); }));
  server.registerOperation('create_business_concept', { title: 'Create Business Concept', description: 'Create a governed Business Concept. Idempotent by code unless strict=true.', inputSchema: { server: s.string().optional(), app: s.string().optional(), strict: s.boolean().optional(), code: s.string().min(1), displayName: s.string().min(1), description: s.string().optional(), synonyms: s.union([s.array(s.string()), s.string()]).optional(), examplePhrases: s.union([s.array(s.string()), s.string()]).optional(), searchKeywords: s.union([s.array(s.string()), s.string()]).optional(), textLocale: s.string().optional(), searchPriority: s.number().int().optional(), source: s.string().optional(), status: s.string().optional() } }, withError(async (args) => { const active = requireActive(context.resolve(args), 'server'); const client = new EpmClient(active.server); const existing = await findConcept(client, args.code, active.app); if (existing) { if (args.strict) throw new Error(`Business Concept '${args.code}' already exists.`); return text({ contextUsed: active, status: 'ALREADY_PRESENT', alreadyExists: true, businessConcept: existing }); } const payload = Object.fromEntries(['code', 'displayName', ...conceptFields].filter((key) => args[key] !== undefined).map((key) => [key, args[key]])); const created = await client.createBusinessConcept(payload, active.app); return text({ contextUsed: active, status: 'APPLIED', alreadyExists: false, businessConcept: created }); }));
  server.registerOperation('update_business_concept', { title: 'Update Business Concept', description: 'Partially update mutable Business Concept metadata and return an audit-friendly field diff.', inputSchema: { server: s.string().optional(), app: s.string().optional(), codeOrId: s.string().min(1), displayName: s.string().optional(), description: s.string().optional(), synonyms: s.union([s.array(s.string()), s.string()]).optional(), examplePhrases: s.union([s.array(s.string()), s.string()]).optional(), searchKeywords: s.union([s.array(s.string()), s.string()]).optional(), searchPriority: s.number().int().optional(), status: s.string().optional(), parentId: s.string().nullable().optional() } }, withError(async (args) => { const active = requireActive(context.resolve(args), 'server'); const client = new EpmClient(active.server); const before = await client.businessConcept(args.codeOrId, active.app); const patch = Object.fromEntries(['displayName', 'description', 'synonyms', 'examplePhrases', 'searchKeywords', 'searchPriority', 'status', 'parentId'].filter((key) => args[key] !== undefined).map((key) => [key, args[key]])); if (!Object.keys(patch).length) throw new Error('Supply at least one mutable field to update.'); const after = await client.updateBusinessConcept(args.codeOrId, patch, active.app); return text({ contextUsed: active, status: 'APPLIED', before, after, diff: fieldDiff(before, after) }); }));
  server.registerOperation('list_business_concept_associations', { title: 'List Business Concept Associations', description: 'Return a flat, pageable association inventory. Filters are converted to a safely URL-encoded Mongo-style query. Read-only.', inputSchema: { server: s.string().optional(), app: s.string().optional(), concept: s.string().optional(), relationship: s.string().optional(), objectType: s.string().optional(), objectName: s.string().optional(), objectPath: s.string().optional(), offset: s.number().int().min(0).optional(), limit: s.number().int().min(1).max(5000).optional() } }, withError(async (args) => { const active = requireActive(context.resolve(args), 'server'); const query = Object.fromEntries(['concept', 'relationship', 'objectType', 'objectName', 'objectPath'].filter((key) => args[key] !== undefined).map((key) => [key, args[key]])); const result = await new EpmClient(active.server).businessConceptAssociations({ app: active.app, query, offset: args.offset, limit: args.limit }); return text({ contextUsed: active, query, offset: args.offset || 0, associations: items(result), totalResults: result.totalResults }); }));
  server.registerOperation('update_business_concept_associations', { title: 'Update Business Concept Associations', description: 'Administrator-only update of one Business Concept’s associations. MERGE adds or changes only the supplied targets. REPLACE makes this concept’s association set exactly match targets: omitted targets lose only this concept, never their unrelated concepts; targets may be [] to remove this concept from every target. The response returns a removal count and bounded sample (removalSampleLimit defaults to 25), with truncated=true when more exist. dryRun defaults to true; an apply requires dryRun=false and for REPLACE the reviewed expectedExistingCount. Targets may be artifact or member object UUIDs, including a Period member such as YearTotal.', inputSchema: { server: s.string().optional(), app: s.string().optional(), concept: s.string().min(1), mode: s.enum(['MERGE', 'REPLACE']).optional(), targets: s.array(s.object({ objectId: s.string().optional(), object: s.object({ objectType: s.string().min(1), name: s.string().min(1), path: s.string().optional() }).optional(), relationship: s.string().min(1) }).refine((target) => target.objectId || target.object, 'targets[].objectId or targets[].object is required.')), removalSampleLimit: s.number().int().min(0).max(100).optional(), dryRun: s.boolean().optional(), expectedExistingCount: s.number().int().min(0).optional() } }, withError(async (args) => {
    const active = requireActive(context.resolve(args), 'server');
    const client = new EpmClient(active.server);
    const mode = args.mode || 'MERGE';
    const dryRun = args.dryRun !== false;
    if (mode === 'MERGE' && !(args.targets || []).length) throw new Error('MERGE requires at least one target. Use REPLACE with targets=[] to remove this concept from every target.');
    const targets = uniqueAssociationTargets(await Promise.all((args.targets || []).map(async (target) => ({ object: await resolveObject(client, { objectId: target.objectId, ...(target.object || {}) }, active.app), relationship: target.relationship }))));
    const existing = await listAllConceptAssociations(client, args.concept, active.app);
    const existingById = new Map(existing.map((association) => [associationTargetId(association), association]).filter(([id]) => id));
    const desiredById = new Map(targets.map((target) => [target.object.id, target]));
    const addOrUpdate = targets.filter((target) => existingById.get(target.object.id)?.relationship !== target.relationship);
    const unchanged = targets.filter((target) => existingById.get(target.object.id)?.relationship === target.relationship);
    const remove = mode === 'REPLACE' ? existing.filter((association) => !desiredById.has(associationTargetId(association))) : [];
    const removalSampleLimit = args.removalSampleLimit ?? 25;
    const plan = { concept: args.concept, mode, existingCount: existing.length, desiredCount: targets.length, addOrUpdate: addOrUpdate.map(({ object, relationship }) => ({ object, relationship })), unchanged: unchanged.map(({ object, relationship }) => ({ object, relationship })), remove };
    const planSummary = { ...plan, remove: sampledAssociationChanges(remove, removalSampleLimit) };
    if (dryRun) return text({ contextUsed: active, dryRun: true, status: 'PREFLIGHT', ...planSummary });
    if (mode === 'REPLACE' && args.expectedExistingCount === undefined) throw new Error('REPLACE requires expectedExistingCount from the reviewed dry-run result.');
    if (mode === 'REPLACE' && args.expectedExistingCount !== existing.length) throw new Error(`REPLACE expectedExistingCount=${args.expectedExistingCount}, but the current association count is ${existing.length}. Run dryRun again and review the changed set.`);
    for (const target of addOrUpdate) await client.addObjectBusinessConceptAssociations(target.object.id, [{ concept: args.concept, relationship: target.relationship }], active.app);
    for (const association of remove) {
      const id = associationTargetId(association);
      if (!id) throw new Error('Cannot remove an association without an objectId. Run list_business_concept_associations and resolve the target before retrying.');
      await client.deleteObjectBusinessConceptAssociations(id, [{ concept: args.concept }], active.app);
    }
    const verified = await listAllConceptAssociations(client, args.concept, active.app);
    const verifiedById = new Map(verified.map((association) => [associationTargetId(association), association]).filter(([id]) => id));
    const missingOrDifferent = targets.filter((target) => verifiedById.get(target.object.id)?.relationship !== target.relationship);
    const unexpected = mode === 'REPLACE' ? verified.filter((association) => !desiredById.has(associationTargetId(association))) : [];
    return text({ contextUsed: active, dryRun: false, status: missingOrDifferent.length || unexpected.length ? 'FAILED' : 'VERIFIED', ...planSummary, verification: { associationCount: verified.length, missingOrDifferent, unexpected: sampledAssociationChanges(unexpected, removalSampleLimit) } });
  }));
  server.registerOperation('add_object_business_concept_associations', { title: 'Add Object Business Concept Associations', description: 'Add only missing Business Concept associations to one exact object, then read back and verify.', inputSchema: { server: s.string().optional(), app: s.string().optional(), objectId: s.string().optional(), object: s.object({ objectType: s.string().min(1), name: s.string().min(1), path: s.string().optional() }).optional(), associations: s.array(associationSchema).min(1) } }, withError(async (args) => { const active = requireActive(context.resolve(args), 'server'); if (!args.objectId && !args.object) throw new Error('Supply objectId or an exact object selector.'); const client = new EpmClient(active.server); const object = await resolveObject(client, { objectId: args.objectId, ...(args.object || {}) }, active.app); const existing = items(await client.objectBusinessConceptAssociations(object.id, active.app)); const requested = uniqueAssociations(args.associations); const alreadyPresent = requested.filter((association) => existing.some((value) => associationKey(value) === associationKey(association))); const applied = requested.filter((association) => !alreadyPresent.some((value) => associationKey(value) === associationKey(association))); if (applied.length) await client.addObjectBusinessConceptAssociations(object.id, applied, active.app); const verified = items(await client.objectBusinessConceptAssociations(object.id, active.app)); const failed = requested.filter((association) => !verified.some((value) => associationKey(value) === associationKey(association))); return text({ contextUsed: active, object, applied, alreadyPresent, failed, verified: failed.length === 0 }); }));
  server.registerOperation('merge_member_business_concept_associations', { title: 'Merge Member Business Concept Associations', description: 'Safely merge requested associations with every member’s existing associations before a replacement-semantics batch update, then verify.', inputSchema: { server: s.string().optional(), app: s.string().optional(), planType: s.string().optional(), dimension: s.string().min(1), members: s.array(s.object({ name: s.string().min(1), path: s.string().optional(), associations: s.array(associationSchema).min(1) })).min(1) } }, withError(async (args) => { const active = requireActive(context.resolve({ ...args, planType: args.planType || undefined }), 'server'); const planType = args.planType || active.planType || active.cube; if (!planType) throw new Error('Missing planType. Supply it or set it with use_context.'); const result = await mergeMemberAssociations(new EpmClient(active.server), { ...active, planType }, args.dimension, args.members); return text({ contextUsed: { ...active, planType }, status: result.verification.every((entry) => entry.verified) ? 'VERIFIED' : 'FAILED', ...result }); }));
  server.registerOperation('apply_business_concept_governance', { title: 'Apply Business Concept Governance', description: 'Preflight or safely apply governed concept creation, metadata updates, object associations, and merged member associations. dryRun=true previews without writing.', inputSchema: { server: s.string().optional(), app: s.string().optional(), dryRun: s.boolean().optional(), conceptsToCreate: s.array(s.object({ code: s.string().min(1), displayName: s.string().min(1), description: s.string().optional(), synonyms: s.union([s.array(s.string()), s.string()]).optional(), examplePhrases: s.union([s.array(s.string()), s.string()]).optional(), searchKeywords: s.union([s.array(s.string()), s.string()]).optional(), textLocale: s.string().optional(), searchPriority: s.number().int().optional(), source: s.string().optional(), status: s.string().optional() })).optional(), conceptsToUpdate: s.array(s.object({ codeOrId: s.string().min(1), displayName: s.string().optional(), description: s.string().optional(), synonyms: s.union([s.array(s.string()), s.string()]).optional(), examplePhrases: s.union([s.array(s.string()), s.string()]).optional(), searchKeywords: s.union([s.array(s.string()), s.string()]).optional(), searchPriority: s.number().int().optional(), status: s.string().optional(), parentId: s.string().nullable().optional() })).optional(), objectAssociations: s.array(s.object({ objectId: s.string().optional(), object: s.object({ objectType: s.string().min(1), name: s.string().min(1), path: s.string().optional() }).optional(), associations: s.array(associationSchema).min(1) })).optional(), memberAssociations: s.array(s.object({ planType: s.string().min(1), dimension: s.string().min(1), members: s.array(s.object({ name: s.string().min(1), path: s.string().optional(), associations: s.array(associationSchema).min(1) })).min(1) })).optional() } }, withError(async (args) => { const active = requireActive(context.resolve(args), 'server'); const client = new EpmClient(active.server); const ledger = []; const create = args.conceptsToCreate || []; const update = args.conceptsToUpdate || []; const objectAssociations = args.objectAssociations || []; const memberAssociations = args.memberAssociations || [];
    for (const concept of create) { const existing = await findConcept(client, concept.code, active.app); ledger.push({ kind: 'CONCEPT_CREATE', key: concept.code, status: existing ? 'ALREADY_PRESENT' : 'PREFLIGHT_OK', planned: !existing }); }
    for (const patch of update) { const before = await client.businessConcept(patch.codeOrId, active.app); ledger.push({ kind: 'CONCEPT_UPDATE', key: patch.codeOrId, status: Object.keys(fieldDiff(before, { ...before, ...patch })).length ? 'PREFLIGHT_OK' : 'ALREADY_PRESENT', diff: fieldDiff(before, { ...before, ...patch }) }); }
    for (const entry of objectAssociations) { const object = await resolveObject(client, { objectId: entry.objectId, ...(entry.object || {}) }, active.app); const existing = items(await client.objectBusinessConceptAssociations(object.id, active.app)); const missing = uniqueAssociations(entry.associations).filter((value) => !existing.some((current) => associationKey(current) === associationKey(value))); ledger.push({ kind: 'OBJECT_ASSOCIATION', key: object.id, status: missing.length ? 'PREFLIGHT_OK' : 'ALREADY_PRESENT', missing }); }
    for (const entry of memberAssociations) { for (const member of entry.members) { const resolved = await resolveMember(client, member, { ...active, planType: entry.planType }, entry.dimension); const missing = member.associations.filter((value) => !(resolved.businessConceptAssociations || []).some((current) => associationKey(current) === associationKey(value))); ledger.push({ kind: 'MEMBER_ASSOCIATION', key: `${entry.planType}/${entry.dimension}/${member.path || member.name}`, status: missing.length ? 'PREFLIGHT_OK' : 'ALREADY_PRESENT', missing }); } }
    if (args.dryRun) return text({ contextUsed: active, dryRun: true, ledger });
    for (const concept of create) { const row = ledger.find((item) => item.kind === 'CONCEPT_CREATE' && item.key === concept.code); if (row.status === 'PREFLIGHT_OK') { await client.createBusinessConcept(concept, active.app); row.status = 'APPLIED'; } }
    for (const patch of update) { const row = ledger.find((item) => item.kind === 'CONCEPT_UPDATE' && item.key === patch.codeOrId); if (row.status === 'PREFLIGHT_OK') { const body = Object.fromEntries(['displayName', 'description', 'synonyms', 'examplePhrases', 'searchKeywords', 'searchPriority', 'status', 'parentId'].filter((key) => patch[key] !== undefined).map((key) => [key, patch[key]])); await client.updateBusinessConcept(patch.codeOrId, body, active.app); row.status = 'APPLIED'; } }
    for (const entry of objectAssociations) { const object = await resolveObject(client, { objectId: entry.objectId, ...(entry.object || {}) }, active.app); const row = ledger.find((item) => item.kind === 'OBJECT_ASSOCIATION' && item.key === object.id); if (row.status === 'PREFLIGHT_OK') { await client.addObjectBusinessConceptAssociations(object.id, row.missing, active.app); row.status = 'APPLIED'; } }
    for (const entry of memberAssociations) { const result = await mergeMemberAssociations(client, { ...active, planType: entry.planType }, entry.dimension, entry.members); for (const verification of result.verification) { const row = ledger.find((item) => item.kind === 'MEMBER_ASSOCIATION' && item.key === `${entry.planType}/${entry.dimension}/${verification.path || verification.name}`); if (row) row.status = verification.verified ? 'VERIFIED' : 'FAILED'; } }
    return text({ contextUsed: active, dryRun: false, ledger }); }));
  // Adopt newly exposed host bindings on the requested operation, without a list/probe gate.
  for (const tool of Object.values(server.operations)) {
    const handler = tool.handler;
    tool.handler = withError(async (args, ...rest) => {
      if (args?.server && !hostConnection(args.server)) await resolveHostConnection(args.server);
      return handler(args, ...rest);
    });
  }
  return server;
}
