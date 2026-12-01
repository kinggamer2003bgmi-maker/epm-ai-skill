import { createHash, randomUUID } from 'node:crypto';
import { requestOptions, remainingMs, waitWithSignal } from './request-context.js';

const writes = new Set(['create_semantic_context_intersection', 'replace_semantic_context_intersection',
  'delete_semantic_context_intersection', 'create_form_definition', 'patch_form_definition',
  'import_data_slice',
  'create_business_concept', 'update_business_concept', 'update_business_concept_associations',
  'add_object_business_concept_associations', 'merge_member_business_concept_associations',
  'apply_business_concept_governance', 'import_semantic_foundation_workbook']);
// Governance requests use shared Auth and server authorization; other writes retain host controls.
const serverAuthorized = new Set(['create_business_concept', 'update_business_concept', 'update_business_concept_associations', 'add_object_business_concept_associations', 'merge_member_business_concept_associations', 'apply_business_concept_governance', 'import_semantic_foundation_workbook']);
const local = new Set(['list_servers', 'use_rest_connection', 'use_context', 'get_context']);
const exports = new Set(['get_form_data', 'get_dashboard_data']);
const previews = new Set(['import_data_slice', 'import_semantic_foundation_workbook',
  'update_business_concept_associations', 'apply_business_concept_governance']);
const isWrite = name => writes.has(name) || /^(?:create|replace|delete|patch|import|change|update|add|merge|apply|set|run|execute)_/.test(name);
const mutationRequired = (name, args) => !local.has(name) && isWrite(name)
  && !(name === 'import_semantic_foundation_workbook' && args.mode === 'VALIDATE')
  && !(name === 'import_data_slice' && args.importRequest?.dryRun === true)
  && !(name === 'apply_business_concept_governance' && args.dryRun === true)
  && !(name === 'update_business_concept_associations' && args.dryRun !== false);
export const canonical = value => JSON.stringify(value, (_, item) => item && typeof item === 'object' && !Array.isArray(item)
  ? Object.fromEntries(Object.keys(item).sort().map(key => [key, item[key]])) : item);
export function operationMetadata(name) {
  const risk = local.has(name) ? 'LOCAL' : isWrite(name) ? 'WRITE' : name === 'call_planning_rest' ? 'CUSTOM'
    : exports.has(name) ? 'LOAD_RULE_EXPORT' : name === 'export_semantic_foundation_workbook' ? 'ARTIFACT_EXPORT' : 'READ';
  return { operationId: name, risk, authentication: risk === 'LOCAL' ? 'LOCAL_CONTEXT' : 'SHARED_AUTH',
    tags: [name.includes('business_concept') || name.includes('semantic') ? 'governance' : name.includes('form') ? 'forms'
      : name.includes('dashboard') ? 'dashboards' : name.includes('member') ? 'members' : 'exploration'],
    sideEffects: risk === 'LOAD_RULE_EXPORT' ? ['CONFIGURED_LOAD_RULES'] : risk === 'ARTIFACT_EXPORT' ? ['PLANNING_OUTBOX_FILE']
      : risk === 'WRITE' ? ['PERSISTED_MUTATION'] : [], retry: 'NO_AUTOMATIC_REPLAY',
    compatibility: { targetAvailability: 'UNKNOWN', authorization: 'SERVER_ENFORCED' } };
}
const denied = () => Object.assign(new Error('Persisted writes require trusted host review, preflight/drift checks and read-back verification; confirmWrite alone is not approval.'), { code: 'EPM_OPERATION_DENIED' });
const digest = args => createHash('sha256').update(canonical(args)).digest('hex');
async function hostControl(callback, options, uncertain = false) {
  try { return await waitWithSignal(callback, options.signal, remainingMs()); }
  catch (error) {
    if (['EPM_REQUEST_CANCELLED', 'EPM_REQUEST_TIMEOUT'].includes(error.code)) throw error;
    throw Object.assign(new Error(uncertain ? 'Write may have completed but the host verification control failed. Do not replay it.'
      : 'The trusted host review control failed; no Planning mutation was sent.'), { code: uncertain ? 'EPM_WRITE_UNVERIFIED' : 'EPM_WRITE_REVIEW_FAILED' });
  }
}
const freeze = value => {
  if (value && typeof value === 'object' && !Object.isFrozen(value)) {
    Object.values(value).forEach(freeze); Object.freeze(value);
  }
  return value;
};
export function createOperationPolicy({ allowedOperations, enableWrites = false, writeControls, restRoutes = [] } = {}) {
  if (typeof enableWrites !== 'boolean') throw new Error('enableWrites must be boolean.');
  if (allowedOperations !== undefined && (!Array.isArray(allowedOperations) || allowedOperations.some(name => typeof name !== 'string'))) throw new Error('allowedOperations must be a name array.');
  if (!Array.isArray(restRoutes) || restRoutes.some(route => !['GET'].includes(route.method)
    || typeof route.endpoint !== 'string' || !route.endpoint.startsWith('/applications/') || route.endpoint.includes('?')
    || /(?:\.|%|\\|internal)/i.test(route.endpoint))) throw new Error('Custom routes need exact reviewed public GET endpoints without encoding or query.');
  if (enableWrites && (!writeControls || ['preflight', 'checkDrift', 'verify'].some(key => typeof writeControls[key] !== 'function'))) throw denied();
  const reviewedRoutes = restRoutes.map(route => Object.freeze({ method: route.method, endpoint: route.endpoint }));
  const allowed = allowedOperations ? new Set(allowedOperations) : null;
  const consumed = new Set();
  const visible = name => (!allowed || allowed.has(name)) && (name !== 'call_planning_rest' || reviewedRoutes.length > 0)
    && (local.has(name) || !isWrite(name) || serverAuthorized.has(name) || enableWrites || previews.has(name));
  return {
    visible,
    assert(name, args) {
      if (!visible(name)) throw denied();
      if (name === 'call_planning_rest' && !reviewedRoutes.some(route => route.method === args.method && route.endpoint === args.path)) throw denied();
      const mutation = mutationRequired(name, args);
      if (!mutation) return false;
      if (serverAuthorized.has(name)) return true;
      if (!enableWrites || args.confirmWrite !== true && !(args.mode === 'REPLACE' && args.confirmReplace === true)) throw denied();
      if (!args.server || !args.app) throw Object.assign(new Error('Reviewed writes require explicit server and application scope.'), { code: 'EPM_ARGUMENT_INVALID' });
      return mutation;
    },
    async before(name, args, context, identityRevision) {
      // Nonmutating imports are server dry-run/validation operations only.
      const mutation = mutationRequired(name, args);
      if (!mutation || serverAuthorized.has(name)) return null;
      const review = freeze({ operationId: name, requestDigest: digest({ args, context }), context: structuredClone(context),
        request: structuredClone(args), identityRevision, correlationId: requestOptions().correlationId });
      const options = requestOptions();
      const receipt = structuredClone(await hostControl(() => writeControls.preflight(review), options));
      if (!receipt || receipt.approved !== true || receipt.requestDigest !== review.requestDigest || receipt.identityRevision !== identityRevision
        || typeof receipt.principalReference !== 'string' || !receipt.principalReference || typeof receipt.id !== 'string'
        || !receipt.id || consumed.has(receipt.id) || !Number.isFinite(receipt.expiresAt) || receipt.expiresAt <= Date.now()) throw denied();
      if (consumed.size >= 4096) throw Object.assign(new Error('Write approval capacity reached; open a new reviewed session.'), { code: 'EPM_RESOURCE_LIMIT' });
      const unchanged = await hostControl(() => writeControls.checkDrift(review, receipt), options);
      if (unchanged !== true || receipt.expiresAt <= Date.now() || consumed.has(receipt.id)
        || receipt.requestDigest !== review.requestDigest || receipt.identityRevision !== identityRevision) throw denied();
      consumed.add(receipt.id);
      return { review, receipt, id: randomUUID() };
    },
    async after(approval, data) {
      if (!approval) return;
      const options = requestOptions();
      const verified = await hostControl(() => writeControls.verify(approval.review, approval.receipt, data), options, true);
      if (verified !== true) throw Object.assign(new Error('Write may have completed but read-back verification failed. Do not automatically replay it.'), { code: 'EPM_WRITE_UNVERIFIED' });
    }
  };
}
