import { isAuthenticatedExecutor } from './auth_bridge.js';
import { isAbsolute } from 'node:path';
import { pathToFileURL } from 'node:url';
import { currentRuntime } from './runtime.js';
import { requestWithAuthDeadline } from './request-deadline.js';
import { Readable } from 'node:stream';
import { connectionBinding, providerEntries, providerControls } from './connection-binding.js';
import { requestOptions, remainingMs, waitWithSignal } from './request-context.js';

const connections = () => currentRuntime().connections;
const resolving = () => currentRuntime().resolving;

const closeUnbound = entry => {
  const candidate = entry?.connection ?? entry;
  if (isAuthenticatedExecutor(candidate) && ![...connections().values()].some(binding => binding.authExecutor === candidate)) candidate.close();
};
const closeInventory = entries => { try { providerEntries(entries).forEach(closeUnbound); } catch {} };
async function waitForProviderResult(load, dispose) {
  let abandoned = false, completed = false, value;
  const pending = Promise.resolve().then(load);
  pending.then(result => { completed = true; value = result; if (abandoned) dispose(result); }, () => {});
  try { return await waitWithSignal(pending, requestOptions().signal, remainingMs()); }
  catch (error) { abandoned = true; if (completed) dispose(value); throw error; }
}

export function setHostProvider(provider) {
  currentRuntime().providerGeneration++;
  try { currentRuntime().providerControls = providerControls(provider); }
  catch { throw unavailable(); }
  currentRuntime().providerUnavailable = false;
}

export function connectionError(code, message) {
  return Object.assign(new Error(message), { code });
}
const unavailable = () => connectionError('EPM_PROVIDER_UNAVAILABLE',
  'The external connection provider is unavailable or returned an invalid binding. Check the provider integration; do not register the EPM connection again.');

// Connections and executors stay in process; only named, nonsecret metadata is exposed.
export function registerHostConnection(name, connection, options = {}) {
  if (currentRuntime().closed) throw connectionError('EPM_CLIENT_CLOSED', 'EPM Client Library is closed.');
  if (typeof name !== 'string' || !name.trim()) throw new Error('Host connection needs a nonempty name.');
  if (connections().has(name)) throw new Error(`Host connection '${name}' is already bound.`);
  let binding;
  try { binding = connectionBinding(name, connection, options); }
  catch {
    throw connectionError('EPM_CONNECTION_INVALID', 'The connection requires a shared Auth executor and valid Planning options.');
  }
  connections().set(name, binding);
  currentRuntime().revision++;
  binding.revision = currentRuntime().revision;
  return () => { if (connections().get(name) === binding) { connections().delete(name); binding.close(); currentRuntime().revision++; } };
}

export function hostConnection(name) { return connections().get(name); }
export function listHostConnections() {
  const metadata = new Map(currentRuntime().inventory);
  for (const [name, binding] of connections()) metadata.set(name, binding.metadata);
  return [...metadata.values()].map(value => ({ ...value }));
}

export async function loadHostConnections(modulePath = process.env.EPM_CLIENT_LIBRARY_PROVIDER) {
  currentRuntime().providerControls = {};
  currentRuntime().providerUnavailable = false;
  if (!modulePath) return;
  const cleanup = [];
  try {
    if (!isAbsolute(modulePath)) throw new Error('EPM_CLIENT_LIBRARY_PROVIDER must be an absolute path to a trusted host module.');
    const provider = await import(pathToFileURL(modulePath).href);
    const supplied = typeof provider.default === 'function' ? await provider.default() : provider.default;
    const controls = providerControls(supplied ?? provider);
    // Enumeration is optional; a failure to list must not block on-demand resolution.
    const entries = typeof controls.getConnection === 'function' ? [] : typeof controls.listConnections === 'function'
      ? await controls.listConnections() : [];
    for (const entry of providerEntries(entries)) await rememberEntry(entry, cleanup, controls);
    currentRuntime().providerControls = controls;
  } catch (error) {
    cleanup.reverse().forEach(remove => remove());
    currentRuntime().providerUnavailable = true;
    throw unavailable();
  }
}

// Resolve an existing host-owned handle; this does not provision or persist a connection.
export async function resolveHostConnection(name) {
  if (hostConnection(name)) return true;
  if (currentRuntime().providerUnavailable) throw unavailable();
  if (typeof currentRuntime().providerControls.getConnection !== 'function') return false;
  if (!resolving().has(name)) {
    const runtime = currentRuntime();
    const generation = runtime.providerGeneration;
    const controls = runtime.providerControls;
    const pending = (async () => {
      let entry;
      try { entry = await controls.getConnection(name); }
      catch { throw unavailable(); }
      if (entry === null || entry === undefined) return false;
      try {
        const normalizer = controls.normalizeConnection;
        if (normalizer) entry = await normalizer.call(controls, entry, { name });
        if (runtime.closed || generation !== runtime.providerGeneration) throw connectionError('EPM_IDENTITY_CHANGED', 'The host identity changed while resolving access.');
        if (!hostConnection(name)) {
          registerHostConnection(name, entry);
          hostConnection(name).providerOwned = true;
        }
      } catch (error) {
        const candidate = entry?.connection ?? entry;
        if (isAuthenticatedExecutor(candidate)) candidate.close();
        if (['EPM_CLIENT_CLOSED', 'EPM_IDENTITY_CHANGED'].includes(error.code)) throw error;
        throw unavailable();
      }
      return true;
    })();
    resolving().set(name, pending);
  }
  const pending = resolving().get(name);
  try { return await pending; } finally { if (resolving().get(name) === pending) resolving().delete(name); }
}

export async function refreshHostConnections({ invalidate = false } = {}) {
  if (currentRuntime().providerUnavailable) throw unavailable();
  if (invalidate) {
    currentRuntime().providerGeneration++;
    resolving().clear();
    for (const [name, binding] of connections()) if (binding.providerOwned) { connections().delete(name); binding.close(); }
    currentRuntime().inventory.clear();
    currentRuntime().revision++;
  }
  if (typeof currentRuntime().providerControls.listConnections !== 'function') return;
  const runtime = currentRuntime();
  const generation = runtime.providerGeneration;
  const controls = runtime.providerControls;
  const assertCurrent = () => {
    if (runtime.closed || generation !== runtime.providerGeneration) throw connectionError('EPM_IDENTITY_CHANGED', 'The host identity changed during inventory refresh.');
  };
  const cleanup = [];
  try {
    const entries = await waitForProviderResult(() => controls.listConnections(), closeInventory);
    try {
      assertCurrent();
      // Enumeration supplies metadata; refresh existing identities through explicit rebinds.
      const selected = providerEntries(entries);
      currentRuntime().inventory.clear();
      for (const entry of selected) { assertCurrent(); await rememberEntry(entry, cleanup, controls, assertCurrent); }
    } finally { closeInventory(entries); }
  } catch (error) {
    cleanup.reverse().forEach(remove => remove());
    if (['EPM_REQUEST_CANCELLED', 'EPM_REQUEST_TIMEOUT', 'EPM_IDENTITY_CHANGED'].includes(error.code)) throw error;
    throw unavailable();
  }
}

async function rememberEntry(entry, cleanup, controls, assertCurrent = () => {}) {
  if (!entry || typeof entry.name !== 'string' || !entry.name.trim()) throw new Error('Provider inventory needs a connection name.');
  currentRuntime().inventory.set(entry.name, { name: entry.name, connectionSource: 'AUTH' });
  if (!hostConnection(entry.name) && (Object.hasOwn(entry, 'connection') || typeof entry.request === 'function'
    || typeof entry.fetch === 'function' || typeof entry.execute === 'function' || typeof entry.send === 'function')) {
    const binding = controls.normalizeConnection ? await waitForProviderResult(() => controls.normalizeConnection(entry, { name: entry.name }), closeUnbound) : entry;
    try { assertCurrent(); cleanup.push(registerHostConnection(entry.name, binding)); }
    catch (error) { const candidate = binding?.connection ?? binding; if (isAuthenticatedExecutor(candidate)) candidate.close(); throw error; }
    hostConnection(entry.name).providerOwned = true;
  }
}

export async function executeHostRequest(binding, endpoint, { method = 'GET', body, headers = {} } = {}) {
  const relativePath = '/rest/v3' + endpoint;
  const url = binding.root ? binding.root + endpoint : relativePath;
  return requestWithAuthDeadline(async signal => {
   let observedStatus;
   try {
    const options = { method, body, headers, redirect: 'manual', signal };
    let response;
    try {
      response = binding.requestStyle === 'fetch'
        ? await binding.execute(url, options)
        : binding.requestStyle === 'axios' ? await binding.execute({ url, method, headers, data: body, signal, maxRedirects: 0 })
        : await binding.execute({ ...options, url, path: relativePath });
    } catch (error) {
      if (!error?.response) {
        const known = ['EPM_AUTH_EXCHANGE_UNCERTAIN', 'EPM_REDIRECT_BLOCKED', 'EPM_RESPONSE_INVALID', 'EPM_IDENTITY_CHANGED', 'EPM_CONNECTION_INVALID', 'EPM_CREDENTIAL_UNAVAILABLE', 'EPM_NETWORK_FAILED', 'EPM_REQUEST_CANCELLED', 'EPM_REQUEST_TIMEOUT'];
        if (known.includes(error?.code)) throw Object.assign(connectionError(error.code, 'The Auth-backed request failed.'), { ...(typeof error.authenticationRequestSent === 'boolean' ? { authenticationRequestSent: error.authenticationRequestSent } : {}), ...(error.authenticationOutcome === 'uncertain' ? { authenticationOutcome: 'uncertain' } : {}), ...(Number.isInteger(error.status) ? { httpStatus: error.status } : {}), ...(typeof error.requestSent === 'boolean' ? { requestSent: error.requestSent } : {}) });
        signal.throwIfAborted();
        const network = ['ECONNREFUSED', 'ECONNRESET', 'ENOTFOUND', 'EAI_AGAIN', 'ENETUNREACH', 'EHOSTUNREACH',
          'ETIMEDOUT', 'UND_ERR_CONNECT_TIMEOUT', 'UND_ERR_SOCKET'];
        const code = network.includes(error?.code) || network.includes(error?.cause?.code) ? 'EPM_NETWORK_FAILED' : 'EPM_REQUEST_FAILED';
        throw connectionError(code, 'The authenticated provider request failed before an HTTP response was available.');
      }
      response = error.response;
    }
    if (binding.normalizeResponse) response = await binding.normalizeResponse(response);
    if (!response?.status && !response?.statusCode && response?.response) response = response.response;
    const status = response?.status ?? response?.statusCode;
    if (!Number.isInteger(status) || status < 200 || status > 599) throw connectionError('EPM_RESPONSE_INVALID', 'Invalid host response status.');
    observedStatus = status;
    if (response.redirected || (status >= 300 && status < 400)
      || binding.root && response.url && new URL(response.url).href !== new URL(url).href) {
      throw Object.assign(connectionError('EPM_REDIRECT_BLOCKED', 'Host REST redirects are blocked.'), { httpStatus: status });
    }
    if (typeof response.text === 'function' && response.body?.getReader) return response;
    const stream = response.body?.getReader ? response.body
      : response.body instanceof Readable ? Readable.toWeb(response.body)
        : response instanceof Readable ? Readable.toWeb(response) : undefined;
    if (stream) return new Response(stream, { status, headers: response.headers });
    let payload;
    if (typeof response.text === 'function') payload = await response.text();
    else if (Object.hasOwn(response, 'body')) payload = response.body;
    else if (Object.hasOwn(response, 'data')) payload = response.data;
    else if (typeof response.json === 'function') payload = await response.json();
    else if (status === 204 || status === 205) payload = null;
    else throw new Error('Host response needs body, data, text() or json().');
    if (payload !== null && payload !== undefined && typeof payload === 'object'
      && !(payload instanceof Uint8Array) && !(payload instanceof ArrayBuffer) && !(payload instanceof Blob)) payload = JSON.stringify(payload);
    return new Response(status === 204 || status === 205 ? null : payload, { status, headers: response.headers });
  } catch (error) {
    if (['EPM_AUTH_EXCHANGE_UNCERTAIN', 'EPM_IDENTITY_CHANGED', 'EPM_CONNECTION_INVALID', 'EPM_REQUEST_FAILED', 'EPM_NETWORK_FAILED', 'EPM_CREDENTIAL_UNAVAILABLE', 'EPM_REDIRECT_BLOCKED',
      'EPM_RESPONSE_INVALID', 'EPM_REQUEST_CANCELLED', 'EPM_REQUEST_TIMEOUT'].includes(error.code)) throw error;
    throw Object.assign(connectionError('EPM_RESPONSE_INVALID', 'The provider returned an invalid REST response.'),
      observedStatus === undefined ? {} : { httpStatus: observedStatus });
   }
  }, binding.timeoutMs);
}
