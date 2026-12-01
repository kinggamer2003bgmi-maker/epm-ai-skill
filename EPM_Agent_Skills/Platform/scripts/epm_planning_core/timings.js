import { requestOptions } from './request-context.js';

const fields = ['argumentValidationMs', 'providerResolutionMs', 'operationMs', 'authorizationMs',
  'planningHeadersMs', 'responseDecodeMs'];

export function safeTimings(value) {
  if (!value || typeof value !== 'object') return undefined;
  const entries = fields.filter(key => Number.isFinite(value[key]) && value[key] >= 0)
    .map(key => [key, value[key]]);
  return entries.length ? Object.fromEntries(entries) : undefined;
}

export function safeAuthentication(value) {
  if (!value || typeof value !== 'object') return undefined;
  const entries = ['cookieRequests', 'rejectedRequests', 'cookieInvalidations', 'safeGetRetries']
    .filter(key => Number.isSafeInteger(value[key]) && value[key] >= 0).map(key => [key, value[key]]);
  return entries.length ? Object.fromEntries(entries) : undefined;
}

export async function measureStage(field, callback) {
  const timing = requestOptions().timing;
  if (!timing) return callback();
  const start = performance.now();
  try { return await callback(); }
  finally { timing[field] = (timing[field] || 0) + performance.now() - start; }
}

export function invocationTimings() {
  const options = requestOptions();
  if (!options.timing) return {};
  const headers = (options.trace || []).filter(stage => Number.isFinite(stage.headersMs));
  const authentication = (options.trace || []).filter(stage => stage.attempts !== undefined);
  return { timings: safeTimings({ ...options.timing,
    planningHeadersMs: headers.reduce((sum, stage) => sum + stage.headersMs, 0) }),
    ...(authentication.length ? { authentication: {
      cookieRequests: authentication.filter(stage => stage.cookieUsed).length,
      rejectedRequests: authentication.filter(stage => stage.authenticationRejected).length,
      cookieInvalidations: authentication.filter(stage => stage.cookiesCleared).length,
      safeGetRetries: authentication.filter(stage => stage.safeGetRetry).length } } : {}) };
}
