import { s } from "./input-schema.js";
import { EpmClient, items } from './epm.js';
import { throwIfCancelled, requestOptions, remainingMs } from './request-context.js';

export function discoveryEnvelope(discovery, contextUsed, guidance, responseMode = 'COMPACT') {
  const { explorationPlan, semanticPov, ...evidence } = discovery;
  const scope = Object.fromEntries(['server', 'app', 'planType', 'cube'].filter(key => contextUsed[key] !== undefined)
    .map(key => [key, contextUsed[key]]));
  return {
    contextUsed: scope, explorationPlan, explorationGuidance: { ...guidance(explorationPlan),
      semanticPovUse: 'Server semantic proposals and policy defaults are not applied or export-verified coordinates. Preserve explicit selections and validate against the chosen source; prior-Form tuples do not establish a new source slice.',
      sourceSelection: { serverRankingIsAuthoritativeForAnswer: false,
        evidencePriority: ['EXACT_REQUESTED_METRIC', 'SOURCE_PURPOSE', 'PERIOD_AND_SCENARIO', 'GENERIC_KEYWORDS'],
        exclusions: 'Negative relevance evidence, not a positive metric match.',
        scope: 'Use only already returned evidence; do not infer suitability from names or add routine metadata calls.' } },
    ...(semanticPov ? { semanticPov, semanticPovAssessment: { applied: false, exportVerified: false,
      reuseScope: 'EXACT_QUESTION_AND_CHOSEN_SOURCE', status: 'PROPOSAL_ONLY' } } : {}),
    discovery: responseMode === 'FULL' ? discovery : evidence,
    responseMode
  };
}

export async function explorationContext(client, { app, planType, parts = ['planTypes'], maxItems = 100 },
  createPartClient = () => new EpmClient(client.server.name)) {
  const allowedParts = ['planTypes', 'dimensions', 'userPov', 'userPreferences', 'substitutionVariables'];
  if (!Array.isArray(parts) || !parts.length || parts.some(part => !allowedParts.includes(part))) throw new Error('Specify supported metadata parts.');
  if (!Number.isInteger(maxItems) || maxItems < 1 || maxItems > 1000) throw new Error('maxItems must be 1-1000.');
  if (parts.includes('dimensions') && !planType) throw new Error('dimensions requires an explicit or active planType; no application-wide fan-out is performed.');
  const operations = {
    planTypes: partClient => partClient.planTypes(app),
    dimensions: partClient => partClient.dimensions(planType, undefined, app),
    userPov: partClient => partClient.userPov({ app }),
    userPreferences: partClient => partClient.userPreferences(app),
    substitutionVariables: partClient => partClient.substitutionVariables({ app })
  };
  const results = {}, stages = [], started = performance.now();
  const selected = [...new Set(parts)];
  let next = 0, authenticationFailed = false, terminalError;
  const execute = async part => {
    // Separate request metrics per read; authentication/session state still belongs to the shared Auth executor.
    const partClient = createPartClient();
    const start = performance.now();
    try {
      const result = await operations[part](partClient);
      if (['planTypes', 'dimensions', 'substitutionVariables'].includes(part)) {
        const all = items(result), returned = all.slice(0, maxItems);
        const totalResults = result.totalResults ?? (result.hasMore === true ? null : all.length);
        results[part] = { items: returned, totalResults, hasMore: result.hasMore === true || returned.length < all.length || returned.length < totalResults,
          window: { returned: returned.length, limit: maxItems, truncated: returned.length < all.length },
          ...(result.links ? { links: result.links } : {}) };
      } else results[part] = result;
      stages.push({ part, status: 'SUCCESS', ...(partClient.lastRequestMetrics || {}), elapsedMs: performance.now() - start });
    } catch (error) {
      if (['EPM_REQUEST_CANCELLED', 'EPM_REQUEST_TIMEOUT'].includes(error.code)) { terminalError = error; return; }
      const status = error.httpStatus ?? (Number(/EPM HTTP (\d+)/.exec(error.message)?.[1]) || undefined);
      results[part] = { unavailable: true, ...(status ? { httpStatus: status } : {}) };
      stages.push({ part, status: 'FAILED', elapsedMs: performance.now() - start });
      // In-flight reads finish, but an expired identity must not fan out into queued reads.
      if (status === 401 || status === 403) authenticationFailed = true;
    }
  };
  const worker = async () => {
    while (!authenticationFailed && !terminalError && next < selected.length) {
      throwIfCancelled(requestOptions().signal); remainingMs();
      await execute(selected[next++]);
    }
  };
  await Promise.all(Array.from({ length: Math.min(2, selected.length) }, worker));
  if (terminalError) throw terminalError;
  const orderedStages = selected.flatMap(part => stages.filter(stage => stage.part === part));
  const orderedResults = Object.fromEntries(selected.filter(part => Object.hasOwn(results, part)).map(part => [part, results[part]]));
  const failed = stages.filter(s => s.status === 'FAILED').length;
  return { results: orderedResults, status: failed === 0 ? 'SUCCESS' : failed === stages.length ? 'FAILED' : 'PARTIAL_SUCCESS',
    metrics: { elapsedMs: performance.now() - started, requestedParts: parts, completedParts: stages.length,
      unattemptedParts: selected.filter(part => !stages.some(stage => stage.part === part)),
      stages: orderedStages, maxConcurrentReads: 2, resultCache: 'SEE_INVOCATION_METRICS' } };
}

export function registerPerformanceTools(server, context, helpers) {
  const { text, withError, requireActive, explorationGuidance } = helpers;
  const scope = { server: s.string().optional(), app: s.string().optional(), planType: s.string().optional() };
  server.registerOperation('get_exploration_context', {
    title: 'Get requested exploration metadata together',
    description: 'One operation call for only requested metadata parts. Reuses fresh parts shared with individual reads and overlapping bundles without extending expiry. At most five missing public REST reads run with concurrency limited to two. An authentication failure stops queued reads and invalidates metadata. Failed parts are not cached; successful independent parts remain reusable after other failures. Use outer invocation metrics and current per-part stages for cache evidence. No probe or numeric export. Prefer individual operations for a single request. Preserve paging and partial failures.',
    inputSchema: s.object({ ...scope, parts: s.array(s.enum(['planTypes', 'dimensions', 'userPov', 'userPreferences', 'substitutionVariables'])).min(1).max(5).optional(), maxItems: s.number().int().min(1).max(1000).optional() }).strict()
  }, withError(async args => {
    const active = requireActive(context.resolve(args), 'server');
    return text({ contextUsed: active, ...await explorationContext(new EpmClient(active.server), { ...args, app: active.app, planType: active.planType || active.cube }) });
  }));
  const slice = s.object({ dimensions: s.record(s.string().min(1), s.array(s.string().min(1)).min(1).max(100))
    .refine(value => Object.keys(value).length > 0 && Object.keys(value).length <= 32, 'Supply 1-32 dimensions.') }).strict();
  server.registerOperation('prepare_exploration', {
    title: 'Prepare one question and optionally validate Form slices',
    description: 'Business Concept discovery for one distinct question, followed by an optional Form-slice check for a concrete evidence gap using resolved selections. Exact requests are eligible for the metadata cache; at most two REST calls on a miss. Export a relevant Form directly and validate its returned slice. Never picks an ambiguous member, broadens the POV, exports numeric data or writes. Replaces discovery plus an optional slice check; not an additional prerequisite. Form matches prove representability, not reporting meaning.',
    inputSchema: s.object({ ...scope, text: s.string().min(1).max(4000), locale: s.string().optional(), conceptLimit: s.number().int().min(1).max(20).optional(), limitPerType: s.number().int().min(1).max(100).optional(), objectTypes: s.array(s.string()).max(20).optional(), dimensions: s.array(s.string()).max(32).optional(),
      requiredSlices: s.array(slice).min(1).max(20).optional(), candidateFormNames: s.array(s.string().min(1)).min(1).max(100).optional(), includeDiagnostics: s.boolean().optional(), responseMode: s.enum(['COMPACT', 'FULL']).optional()
    }).strict()
  }, withError(async args => {
    const active = requireActive(context.resolve(args), 'server'), client = new EpmClient(active.server);
    const start = performance.now();
    const discovery = await client.discoverBusinessConcepts(args.text, { ...args, app: active.app, planType: active.planType || active.cube });
    const output = discoveryEnvelope(discovery, active, explorationGuidance, args.responseMode);
    if (args.requiredSlices) {
      const request = { requiredSlices: args.requiredSlices, ...(args.candidateFormNames ? { candidateFormNames: args.candidateFormNames } : {}), ...(args.includeDiagnostics !== undefined ? { includeDiagnostics: args.includeDiagnostics } : {}) };
      output.formSlices = { request, result: await client.findFormsBySlices(request, active.app) };
    }
    output.metrics = { elapsedMs: performance.now() - start, restOperations: args.requiredSlices ? 2 : 1, resultCache: 'SEE_INVOCATION_METRICS' };
    return text(output);
  }));
}
