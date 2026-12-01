import { requireSmExecutor, mapAuthFailure } from './auth_bridge.js';
import { SmError, requireThat, operationRequest, describeOperation, collection } from './contracts.js';

export function serviceOrigin(serviceUrl) {
  let url;
  try { url = new URL(serviceUrl); } catch { throw new SmError('SM_CONNECTION_INVALID', 'An absolute HTTPS EPM service URL is required.'); }
  requireThat(url.protocol === 'https:' && !url.username && !url.password && !url.search && !url.hash,
    'Use an HTTPS EPM URL without credentials, query, or fragment.', 'SM_CONNECTION_INVALID');
  requireThat(['/', '/epmcloud', '/epmcloud/', '/HyperionPlanning', '/HyperionPlanning/',
    '/HyperionPlanning/rest/sm/v1', '/HyperionPlanning/rest/sm/v1/'].includes(url.pathname),
    'Unrecognized EPM service path; verify the target.', 'SM_CONNECTION_INVALID');
  return url.origin;
}
async function normalize(response, maxBytes, statuses) {
  requireThat(response && Number.isInteger(response.status), 'Host response requires an HTTP status.', 'SM_RESPONSE_CONTRACT');
  if (response.status < 200 || response.status >= 300) {
    if (response.body?.cancel) await response.body.cancel().catch(() => {});
    throw new SmError('SM_HTTP_ERROR', `SM REST returned HTTP ${response.status}; no retry or authentication fallback was attempted.`, response.status);
  }
  requireThat(statuses.includes(String(response.status)), 'SM returned an undocumented success status; verify the deployed API contract.', 'SM_RESPONSE_CONTRACT');
  if (typeof response.arrayBuffer === 'function') {
    let bytes = 0;
    const chunks = [];
    if (response.body) {
      const reader = response.body.getReader();
      try {
        while (true) {
          const { value, done } = await reader.read();
          if (done) break;
          bytes += value.byteLength;
          requireThat(bytes <= maxBytes, 'SM response exceeds the configured limit.', 'SM_RESPONSE_LIMIT');
          chunks.push(Buffer.from(value));
        }
      } finally { await reader.cancel().catch(() => {}); reader.releaseLock(); }
    }
    if (!bytes) return { httpStatus: response.status };
    try { return JSON.parse(Buffer.concat(chunks).toString('utf8')); }
    catch { throw new SmError('SM_RESPONSE_CONTRACT', 'SM returned non-JSON content.'); }
  }
  const value = response.data;
  requireThat(value !== undefined || response.status === 204, 'Host response requires parsed data.', 'SM_RESPONSE_CONTRACT');
  requireThat(Buffer.byteLength(JSON.stringify(value ?? null)) <= maxBytes, 'SM response exceeds the configured limit.', 'SM_RESPONSE_LIMIT');
  return value ?? { httpStatus: response.status };
}
export function createSession(connection, { signal, maxRequests = 500, timeoutMs = 90000, maxBytes = 16 * 1024 * 1024 } = {}) {
  requireSmExecutor(connection);
  const origin = serviceOrigin(connection.origin);
  const evidence = [];
  let requests = 0;
  async function call(id, args, write = false) {
    const op = describeOperation(id);
    requireThat(op.effect === 'read' || write, 'Writes require an approved scenario execution.', 'SM_APPROVAL_REQUIRED');
    const request = operationRequest(id, args);
    const routeTemplate = '/HyperionPlanning/rest/sm' + op.path;
    requireThat(++requests <= maxRequests, 'SM request budget exceeded.', 'SM_REQUEST_LIMIT');
    signal?.throwIfAborted();
    const abort = new AbortController();
    // The branded Auth executor bounds transport and response-body cancellation.
    // Await its rejection so refresh-token uncertainty is not lost to a generic
    // competing cancellation promise.
    const cancel = () => abort.abort();
    signal?.addEventListener('abort', cancel, { once: true });
    let timedOut = false;
    const timer = setTimeout(() => { timedOut = true; abort.abort(); }, timeoutMs);
    const started = Date.now();
    try {
      const response = await connection.request({ path: request.path, method: request.method,
        headers: { Accept: 'application/json', ...(request.body === undefined ? {} : { 'Content-Type': 'application/json' }) },
        body: request.body === undefined ? undefined : JSON.stringify(request.body), signal: abort.signal });
      const payload = await normalize(response, maxBytes, Object.keys(op.responses));
      const httpStatus = response.status;
      evidence.push({ operation: id, method: request.method, routeTemplate, effect: op.effect,
        status: 'SUCCEEDED', httpStatus, requestSent: true, elapsedMs: Date.now() - started });
      return payload;
    } catch (failure) {
      const error = mapAuthFailure(failure);
      if (timedOut && error instanceof SmError) {
        error.code = 'SM_TIMEOUT';
        error.message = 'SM operation timed out; inspect request-sent evidence before further action.';
      }
      const networkCode = [error?.networkCode, error?.cause?.code, error?.code].find(code =>
        ['ENOTFOUND', 'EAI_AGAIN', 'ECONNREFUSED', 'ECONNRESET', 'ETIMEDOUT'].includes(code));
      evidence.push({ operation: id, method: request.method, routeTemplate, effect: op.effect,
        status: 'FAILED', httpStatus: error.status, errorCode: networkCode || (error instanceof SmError ? error.code : 'SM_TRANSPORT_ERROR'),
        requestSent: typeof error.requestSent === 'boolean' ? error.requestSent : undefined,
        authenticationRequestSent: typeof error.authenticationRequestSent === 'boolean' ? error.authenticationRequestSent : undefined,
        authenticationOutcome: error.authenticationOutcome,
        elapsedMs: Date.now() - started });
      if (error instanceof SmError) throw error;
      throw new SmError('SM_TRANSPORT_ERROR', `Host connection failed${networkCode ? ` (${networkCode})` : ''}; no retry was performed.`);
    } finally { clearTimeout(timer); signal?.removeEventListener('abort', cancel); }
  }
  async function all(id, args = {}) {
    let offset = 0;
    const rows = [];
    for (let page = 0; page < 500; page++) {
      const result = await call(id, { ...args, query: { ...args.query, offset, limit: 200 } });
      const batch = collection(result);
      rows.push(...batch);
      if (!result.hasMore) return rows;
      requireThat(batch.length && (result.offset === undefined || result.offset === offset), 'Incomplete SM pagination.', 'SM_RESPONSE_CONTRACT');
      offset += batch.length;
    }
    throw new SmError('SM_RESPONSE_LIMIT', 'SM pagination exceeded the page limit.');
  }
  return { call, all, evidence, origin, identity: connection.identity };
}
