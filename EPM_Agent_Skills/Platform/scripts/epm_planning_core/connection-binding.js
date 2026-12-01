import { isAuthenticatedExecutor, planningCatalogSha256 } from './auth_bridge.js';
export function planningRestRoot(value) {
  const url = new URL(value);
  if (url.protocol !== 'https:' || url.username || url.password || url.search || url.hash) {
    throw new Error('Supply an HTTPS Planning root without credentials, query or fragment.');
  }
  const pathname = url.pathname.replace(/\/+$/, '');
  if (!pathname) url.pathname = '/HyperionPlanning/rest/v3';
  else if (pathname.endsWith('/HyperionPlanning')) url.pathname = pathname + '/rest/v3';
  else if (pathname.endsWith('/rest/v3')) url.pathname = pathname;
  else throw new Error('Use the server origin, HyperionPlanning root or Planning REST v3 root.');
  return url.href.replace(/\/$/, '');
}

// Adapt execution, not authentication: credentials and private fields never become metadata.
export function connectionBinding(name, supplied, overrides = {}) {
  const envelope = supplied && typeof supplied === 'object' && Object.hasOwn(supplied, 'connection');
  if (envelope && supplied.name !== undefined && supplied.name !== name) throw new Error('Connection identity does not match the requested name.');
  const connection = envelope ? supplied.connection : supplied;
  const options = { ...(envelope ? supplied.options : {}), ...overrides };
  if (!isAuthenticatedExecutor(connection)) throw new Error('Use a shared Auth executor created from an Auth session registry.');
  if (connection.metadata?.business !== 'Planning' || connection.metadata?.catalogSha256 !== planningCatalogSha256()) throw new Error('Auth executor must bind the current Planning catalog and business.');
  if (options.execute !== undefined || options.normalizeResponse !== undefined || options.requestStyle !== undefined) {
    throw new Error('Auth executor behavior cannot be replaced by connection options.');
  }
  const root = planningRestRoot(options.restBaseUrl ?? connection.origin);
  if (new URL(root).origin !== connection.origin) throw new Error('Planning target must match the Auth session origin.');
  const callback = connection.request;
  const requestStyle = 'object';
  for (const key of ['defaultApp', 'admDefaultCube']) {
    if (options[key] !== undefined && (typeof options[key] !== 'string' || !options[key].trim())) throw new Error(`${key} must be a nonempty string.`);
  }
  if (options.timeoutMs !== undefined && (!Number.isFinite(options.timeoutMs) || options.timeoutMs <= 0)) throw new Error('timeoutMs must be positive.');
  if (options.supportedOperations !== undefined && (!Array.isArray(options.supportedOperations)
    || options.supportedOperations.some(name => typeof name !== 'string' || !name.trim()))) throw new Error('supportedOperations must be a name array.');
  for (const key of ['auditTargetReference', 'auditPrincipalReference']) {
    if (options[key] !== undefined && (typeof options[key] !== 'string' || !/^[A-Za-z0-9_.:-]{1,128}$/.test(options[key]))) throw new Error('Audit references must be bounded opaque identifiers.');
  }
  return { auditReferences: { ...(options.auditTargetReference ? { targetReference: options.auditTargetReference } : {}),
    ...(options.auditPrincipalReference ? { principalReference: options.auditPrincipalReference } : {}) },
    metadata: { name, connectionSource: 'AUTH', defaultApp: options.defaultApp || '',
    admDefaultCube: options.admDefaultCube || '' }, root, requestStyle,
    authExecutor: connection, execute: callback.bind(connection), validateSession: connection.validateSession?.bind(connection), close: connection.close.bind(connection), identity: connection.identity, authMetadata: connection.metadata, timeoutMs: options.timeoutMs,
    supportedOperations: options.supportedOperations ? new Set(options.supportedOperations) : undefined };
}

export function providerEntries(value) {
  const named = ([name, connection]) => {
    if (connection && typeof connection === 'object' && Object.hasOwn(connection, 'connection')) {
      if (connection.name !== undefined && connection.name !== name) throw new Error('Provider key and connection name differ.');
      return { ...connection, name };
    }
    return { name, connection };
  };
  if (value instanceof Map) return [...value].map(named);
  if (Array.isArray(value)) return value.map(entry => typeof entry === 'string' ? { name: entry } : entry);
  if (value && typeof value === 'object') return Object.entries(value).map(named);
  throw new Error('Provider inventory must be an array, Map or named connection record.');
}

export function providerControls(provider) {
  if (provider && (typeof provider.getConnection === 'function' || typeof provider.listConnections === 'function')) return provider;
  const entries = providerEntries(provider);
  if (entries.some(entry => !entry || typeof entry.name !== 'string' || !entry.name.trim())
    || new Set(entries.map(entry => entry.name)).size !== entries.length) throw new Error('Provider names must be nonempty and unique.');
  const byName = new Map(entries.map(entry => [entry.name, entry]));
  return { listConnections: async () => entries, getConnection: async name => byName.get(name) ?? null };
}
