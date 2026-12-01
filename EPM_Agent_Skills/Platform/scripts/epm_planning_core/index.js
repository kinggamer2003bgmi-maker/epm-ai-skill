import { createOperations } from './operations.js';
import { createRuntime, inRuntime } from './runtime.js';
import { registerHostConnection, loadHostConnections, setHostProvider, refreshHostConnections, resolveHostConnection, hostConnection } from './host-connections.js';
import { withRequestOptions, requestOptions, throwIfCancelled, waitWithSignal, remainingMs } from './request-context.js';
import { createOperationPolicy, canonical } from './operation-policy.js';
import { publicException, publicFailure } from './public-errors.js';
import { randomUUID } from 'node:crypto';
import { assertRuntimeCapabilities } from './runtime-capabilities.js';
import { measureStage, invocationTimings } from './timings.js';
export { createAuthConnection } from './auth_bridge.js';
export { createRestConnection } from './rest-connection.js';
export { runtimeCapabilities } from './runtime-capabilities.js';

const metadataOperations = new Set(['list_applications', 'list_plan_types', 'list_dimensions',
  'get_user_preferences', 'get_user_pov', 'get_substitution_variables', 'get_dashboard_definition',
  'get_form_definition', 'search_members', 'evaluate_member_selection', 'get_exploration_context',
  'discover_by_business_concept', 'prepare_exploration']);
const sharedMetadataOperations = new Set(['list_plan_types', 'list_dimensions', 'get_user_preferences',
  'get_user_pov', 'get_substitution_variables', 'get_exploration_context']);
const stable = value => JSON.stringify(value, (_, item) => item && typeof item === 'object' && !Array.isArray(item)
  ? Object.fromEntries(Object.keys(item).sort().map(key => [key, item[key]])) : item);
const copy = value => structuredClone(value);
const scopedContext = (registry, operation, args) => {
  const context = registry.context.resolve(args);
  const scope = { server: context.server, app: context.app };
  if (['list_dimensions', 'get_exploration_context', 'evaluate_member_selection',
    'discover_by_business_concept', 'prepare_exploration'].includes(operation)) {
    scope.planType = context.planType || context.cube;
  }
  // These handlers do not inherit the current Form/cube; navigation must not invalidate unrelated evidence.
  if (operation === 'search_members') scope.planTypes = args.planTypes || null;
  if (operation === 'get_form_definition') scope.idOrName = args.idOrName;
  if (operation === 'get_dashboard_definition') scope.dashboard = args.dashboard || context.dashboard;
  return scope;
};

export async function createClientLibrary({ provider, providerModule, metadataTtlMs = 30 * 60 * 1000,
  maxCacheEntries = 256, maxCacheBytes = 16 * 1024 * 1024, maxResponseBytes = 32 * 1024 * 1024,
  maxInputBytes = 8 * 1024 * 1024, maxConcurrentOperations = 64, policy, audit } = {}) {
  assertRuntimeCapabilities();
  if (!Number.isFinite(metadataTtlMs) || metadataTtlMs < 0 || !Number.isInteger(maxCacheEntries) || maxCacheEntries < 1) {
    throw new Error('Invalid metadata cache settings.');
  }
  if (provider && providerModule) throw new Error('Supply provider or providerModule, not both.');
  for (const value of [maxCacheBytes, maxResponseBytes, maxInputBytes, maxConcurrentOperations]) {
    if (!Number.isSafeInteger(value) || value < 1) throw new Error('Resource budgets must be positive safe integers.');
  }
  if (audit !== undefined && typeof audit !== 'function') throw new Error('audit must be a host event sink.');
  const operationPolicy = createOperationPolicy(policy);
  const runtime = createRuntime();
  const cache = new Map();
  const pending = new Map();
  let closed = false;
  let epoch = 0;
  let active = 0;
  let refreshing = false;
  let cacheBytes = 0;
  let auditPending = 0;
  const run = callback => {
    if (closed) throw Object.assign(new Error('EPM Client Library is closed.'), { code: 'EPM_CLIENT_CLOSED' });
    return inRuntime(runtime, callback);
  };
  const clear = () => { cache.clear(); cacheBytes = 0; pending.clear(); epoch++; };
  const removeCached = key => { cacheBytes -= cache.get(key)?.bytes || 0; cache.delete(key); };
  const storeCached = (key, data) => {
    const bytes = Buffer.byteLength(JSON.stringify(data));
    if (bytes > maxCacheBytes) return;
    const createdAt = performance.now();
    removeCached(key);
    cache.set(key, { data: copy(data), createdAt, expiresAt: createdAt + metadataTtlMs, bytes }); cacheBytes += bytes;
    while (cache.size > maxCacheEntries || cacheBytes > maxCacheBytes) removeCached(cache.keys().next().value);
  };
  // Cache complete secured metadata, not windowed bundles; each part retains its original expiry.
  const bindingRevision = server => hostConnection(server)?.revision ?? runtime.revision;
  runtime.readMetadata = async (server, endpoint, load) => {
    const options = requestOptions(), mode = options.cacheMode;
    const enabled = metadataTtlMs > 0 && mode !== 'BYPASS';
    const key = enabled ? stable(['METADATA_READ', server, endpoint, bindingRevision(server), epoch]) : undefined;
    const cached = enabled && mode === 'DEFAULT' ? cache.get(key) : undefined;
    const finish = (data, cacheState, ageMs) => {
      const metrics = { cache: cacheState, ...(ageMs !== undefined ? { ageMs } : {}) };
      options.metadataReads.push(metrics);
      return { data, metrics };
    };
    if (cached && cached.expiresAt > performance.now()) return finish(copy(cached.data), 'HIT', performance.now() - cached.createdAt);
    if (enabled) removeCached(key);
    if (enabled && mode === 'DEFAULT' && pending.has(key)) {
      return finish(copy(await waitWithSignal(pending.get(key), options.signal, remainingMs())), 'COALESCED');
    }
    const generation = epoch, revision = bindingRevision(server);
    const request = load();
    if (enabled) pending.set(key, request);
    try {
      const data = await request;
      if (enabled && generation === epoch && revision === bindingRevision(server) && pending.get(key) === request
        && !['PARTIAL_SUCCESS', 'FAILED'].includes(data?.status)) storeCached(key, data);
      return finish(data, metadataTtlMs > 0 && mode !== 'BYPASS' ? 'MISS' : 'BYPASSED');
    } catch (error) {
      options.metadataReads.push({ cache: enabled ? 'MISS' : 'BYPASSED' });
      if ([401, 403].includes(error.httpStatus)) clear();
      throw error;
    } finally { if (enabled && pending.get(key) === request) pending.delete(key); }
  };
  const sendAudit = (event, target) => {
    // Best-effort payload-free events; never await remote diagnostics on the question path.
    if (audit && auditPending < 16) {
      auditPending++;
      try { Promise.resolve(audit(Object.freeze({ ...event, ...hostConnection(target)?.auditReferences }))).catch(() => {}).finally(() => { auditPending--; }); }
      catch { auditPending--; }
    }
  };
  const requireIdle = () => {
    if (active) throw Object.assign(new Error('Wait for active operations before changing connection bindings.'), { code: 'EPM_CLIENT_BUSY' });
  };
  await run(async () => {
    if (provider) setHostProvider(provider);
    if (providerModule) await loadHostConnections(providerModule);
  });
  const registry = run(() => createOperations());
  return {
    name: 'EPM Client Library', version: '0.1.15-shared-auth.3-rc.1', instructions: registry.instructions,
    listOperations: () => run(() => registry.list().filter(op => operationPolicy.visible(op.name))),
    discover({ keyword = '', tag, risk, server } = {}) {
      return run(() => registry.summaries().filter(op => operationPolicy.visible(op.name)
        && (!hostConnection(server)?.supportedOperations || op.risk === 'LOCAL' || hostConnection(server).supportedOperations.has(op.name))
        && (!keyword || `${op.name} ${op.title} ${op.description}`.toLowerCase().includes(keyword.toLowerCase()))
        && (!tag || op.tags.includes(tag)) && (!risk || op.risk === risk))
        .map(({ name, title, tags, risk, sideEffects }) => ({ name, title, tags, risk, sideEffects })));
    },
    describe(operation) {
      return run(() => {
        if (!registry.operations[operation]) throw Object.assign(new Error('Unknown EPM operation.'), { code: 'EPM_OPERATION_UNKNOWN' });
        if (!operationPolicy.visible(operation)) throw Object.assign(new Error('Operation is not allowed by the host policy.'), { code: 'EPM_OPERATION_DENIED' });
        return registry.describe(operation);
      });
    },
    bindConnection(name, connection, options) {
      requireIdle();
      const remove = run(() => registerHostConnection(name, connection, options));
      clear();
      return () => { requireIdle(); run(remove); clear(); };
    },
    async refreshConnections({ signal, timeoutMs = 120000 } = {}) {
      if (!Number.isFinite(timeoutMs) || timeoutMs <= 0 || timeoutMs > 2147483647) throw new Error('Invalid timeoutMs.');
      requireIdle(); refreshing = true; active++; clear();
      try { await withRequestOptions({ signal, deadline: performance.now() + timeoutMs }, () => run(() => refreshHostConnections({ invalidate: true }))); }
      finally { active--; refreshing = false; }
    },
    invalidateMetadata: () => run(clear),
    async invoke(operation, args = {}, { cacheMode = 'DEFAULT', signal, timeoutMs, timings = false } = {}) {
      try {
      if (refreshing) throw Object.assign(new Error('Wait for connection identity refresh to finish.'), { code: 'EPM_CLIENT_BUSY' });
      if (!['DEFAULT', 'REFRESH', 'BYPASS'].includes(cacheMode)) throw Object.assign(new Error('Invalid cacheMode.'), { code: 'EPM_ARGUMENT_INVALID' });
      if (typeof timings !== 'boolean') throw Object.assign(new Error('Invalid timings option.'), { code: 'EPM_ARGUMENT_INVALID' });
      if (timeoutMs !== undefined && (!Number.isFinite(timeoutMs) || timeoutMs <= 0 || timeoutMs > 2147483647)) throw Object.assign(new Error('Invalid timeoutMs.'), { code: 'EPM_ARGUMENT_INVALID' });
      if (signal !== undefined && (typeof signal.aborted !== 'boolean' || typeof signal.addEventListener !== 'function' || typeof signal.removeEventListener !== 'function')) throw Object.assign(new Error('Supply an AbortSignal.'), { code: 'EPM_ARGUMENT_INVALID' });
      const deadline = performance.now() + (timeoutMs ?? 120000);
      const trace = [], metadataReads = [], correlationId = randomUUID();
      return await withRequestOptions({ signal, timeoutMs, deadline, maxResponseBytes, trace, correlationId, cacheMode,
        metadataReads, ...(timings ? { timing: {} } : {}), sharedMetadata: sharedMetadataOperations.has(operation) }, () => run(async () => {
        if (active >= maxConcurrentOperations) throw Object.assign(new Error('Operation concurrency budget exceeded.'), { code: 'EPM_CLIENT_BUSY' });
        active++;
        try {
         const started = performance.now();
         const validationStarted = timings ? performance.now() : undefined;
         throwIfCancelled(signal);
         if (Buffer.byteLength(canonical(args)) > maxInputBytes) throw Object.assign(new Error('Operation arguments exceed the byte budget.'), { code: 'EPM_ARGUMENT_INVALID' });
         const prepared = registry.prepare(operation, args);
         if (timings) requestOptions().timing.argumentValidationMs = performance.now() - validationStarted;
         args = prepared.args;
         const mutating = operationPolicy.assert(operation, args);
         const sharedMetadata = sharedMetadataOperations.has(operation);
         const eligible = metadataTtlMs > 0 && metadataOperations.has(operation) && !sharedMetadata && !args.outputFile;
         if (args?.server) {
           try { await measureStage('providerResolutionMs', () => waitWithSignal(() => resolveHostConnection(args.server), signal, remainingMs())); }
           catch (error) {
             if (['EPM_REQUEST_CANCELLED', 'EPM_REQUEST_TIMEOUT'].includes(error.code)) {
               runtime.providerGeneration++; runtime.resolving.clear(); clear();
             }
             throw error;
           }
         }
         throwIfCancelled(signal);
         const target = args.server || registry.context.get().server;
         const bound = hostConnection(target);
         if (bound && registry.operations[operation].risk !== 'LOCAL') {
           try {
             // Local binding checks never exchange tokens. A cancelled cache
             // waiter must not stop the shared Auth worker or owner request.
             const metadata = await waitWithSignal(() => bound.validateSession(), signal, remainingMs());
             if (metadata.identity !== bound.identity) throw Object.assign(new Error('Auth identity changed.'), { code: 'EPM_IDENTITY_CHANGED' });
           } catch (error) {
             if (['EPM_AUTH_EXCHANGE_UNCERTAIN', 'EPM_IDENTITY_CHANGED', 'EPM_CREDENTIAL_UNAVAILABLE', 'EPM_CONNECTION_INVALID'].includes(error.code)) {
               clear(); registry.context.clear();
               runtime.connections.delete(target); bound.close(); runtime.revision++;
             }
             throw error;
           }
         }
         const supported = bound?.supportedOperations;
         if (supported && registry.operations[operation].risk !== 'LOCAL' && !supported.has(operation)) throw Object.assign(new Error('The host reports that this target does not support the requested operation.'), { code: 'EPM_OPERATION_UNAVAILABLE' });
         // Selection is observable even when the application inventory comes from cache.
         if (operation === 'list_applications') registry.context.use(args);
         const scope = eligible ? scopedContext(registry, operation, args) : undefined;
         const key = eligible ? stable([operation, args, scope, bindingRevision(target), epoch]) : undefined;
         const cached = eligible && cacheMode === 'DEFAULT' ? cache.get(key) : undefined;
         if (cached && cached.expiresAt > performance.now()) {
           const data = copy(cached.data);
           if (operation === 'list_applications') data.contextUsed = registry.context.get();
           sendAudit({ operationId: operation, timestamp: new Date().toISOString(), correlationId, outcome: 'SUCCESS', cache: 'HIT' }, target);
           return { data, metrics: { elapsedMs: performance.now() - started, cache: 'HIT', ageMs: performance.now() - cached.createdAt, correlationId, restRequests: 0, ...invocationTimings() } };
         }
         if (eligible) removeCached(key);
         if (eligible && cacheMode === 'DEFAULT' && pending.has(key)) {
           const data = await waitWithSignal(pending.get(key), signal, remainingMs());
           sendAudit({ operationId: operation, timestamp: new Date().toISOString(), correlationId, outcome: 'SUCCESS', cache: 'COALESCED' }, target);
           return { data: copy(data), metrics: { elapsedMs: performance.now() - started, cache: 'COALESCED', correlationId, restRequests: 0, ...invocationTimings() } };
         }
         // A stale in-flight read must not repopulate cache after a write or invalidation.
         const generation = epoch;
         if (mutating) clear();
         const reviewedContext = mutating ? registry.context.resolve(args) : null;
         const approval = mutating ? await operationPolicy.before(operation, args, reviewedContext, `${bound?.identity}:${runtime.revision}`) : null;
         if (mutating && stable(reviewedContext) !== stable(registry.context.resolve(args))) throw Object.assign(new Error('The active write context changed after review.'), { code: 'EPM_IDENTITY_CHANGED' });
         const request = measureStage('operationMs', prepared.execute);
         if (eligible && cacheMode === 'DEFAULT') pending.set(key, request);
         try {
           const data = await request;
           await operationPolicy.after(approval, data);
           if (Object.values(data?.results || {}).some(part => [401, 403].includes(part?.httpStatus))) clear();
          if (eligible && cacheMode !== 'BYPASS' && generation === epoch && !['PARTIAL_SUCCESS', 'FAILED'].includes(data?.status)) {
             const resolvedKey = stable([operation, args, scope, bindingRevision(target), epoch]);
             storeCached(resolvedKey, data);
           }
           const cacheState = metadataReads.length ? metadataReads.every(part => part.cache === 'HIT') ? 'HIT'
             : metadataReads.every(part => ['HIT', 'COALESCED'].includes(part.cache)) ? 'COALESCED'
             : metadataReads.every(part => part.cache === 'BYPASSED') ? 'BYPASSED' : 'MISS' : eligible ? 'MISS' : 'BYPASSED';
           sendAudit({ operationId: operation, timestamp: new Date().toISOString(), correlationId, outcome: 'SUCCESS', cache: cacheState }, target);
           return { data, metrics: { elapsedMs: performance.now() - started, cache: cacheState, correlationId,
             ...invocationTimings(),
             ...(cacheState === 'HIT' ? { ageMs: Math.max(...metadataReads.map(part => part.ageMs || 0)) } : {}),
             restRequests: trace.filter(stage => stage.httpStatus).length, responseBytes: trace.reduce((sum, stage) => sum + (stage.responseBytes || 0), 0),
             ...(approval ? { writeVerification: 'HOST_READBACK' } : {}),
             ...(trace.some(stage => stage.attempts !== undefined) ? { attempts: trace.reduce((sum, stage) => sum + (stage.attempts || 0), 0),
               cookieUsed: trace.some(stage => stage.cookieUsed === true) } : {}) } };
         } catch (error) { if (error.httpStatus === 401 || error.httpStatus === 403 || ['EPM_AUTH_EXCHANGE_UNCERTAIN', 'EPM_IDENTITY_CHANGED', 'EPM_CREDENTIAL_UNAVAILABLE'].includes(error.code)) { clear(); registry.context.clear(); } throw error;
         } finally { if (mutating) clear(); if (pending.get(key) === request) pending.delete(key); }
        } catch (error) {
          if (operation === 'list_servers' && ['EPM_REQUEST_CANCELLED', 'EPM_REQUEST_TIMEOUT'].includes(error.code)) {
            runtime.providerGeneration++; runtime.resolving.clear(); clear();
          }
          sendAudit({ operationId: registry.operations[operation] ? operation : 'UNKNOWN', timestamp: new Date().toISOString(), correlationId, outcome: 'FAILED', code: publicFailure(error).code }, args?.server || registry.context.get().server);
          throw publicException({ ...publicFailure(error), ...invocationTimings() });
        } finally { active--; }
      }));
      } catch (error) { throw publicException(error); }
    },
    close() {
      if (active) throw Object.assign(new Error('Wait for active operations before closing the library.'), { code: 'EPM_CLIENT_BUSY' });
      closed = true;
      runtime.closed = true;
      runtime.providerGeneration++;
      clear();
      for (const binding of runtime.connections.values()) binding.close();
      runtime.connections.clear(); runtime.inventory.clear();
      runtime.providerControls = {}; runtime.resolving.clear();
      runtime.readMetadata = undefined;
    }
  };
}
