import { createHash } from 'node:crypto';
import { readFileSync, readdirSync, lstatSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createAuthenticatedExecutor, isAuthenticatedExecutor } from '../../../Auth/scripts/epm_auth_node.mjs';
import { requireThat, SmError } from './contracts.js';

const packageRoot = fileURLToPath(new URL('../../../', import.meta.url));
function sourceFiles(relative) {
  const absolute = join(packageRoot, relative);
  return readdirSync(absolute).sort().flatMap(name => {
    if (name === '__pycache__' || name === '.DS_Store') return [];
    const path = join(relative, name), info = lstatSync(join(packageRoot, path));
    requireThat(!info.isSymbolicLink(), 'Runtime dependencies must not be symbolic links.', 'SM_CONNECTION_INVALID');
    if (info.isDirectory()) return sourceFiles(path);
    return /\.(?:py|js|mjs|json|md|yaml)$/.test(name) && name !== 'integrity-manifest.json' ? [path] : [];
  });
}
const catalogFiles = [
  'StrategicModeling/StrategicModeling-SKILL.md', 'StrategicModeling/package.json',
  ...sourceFiles('StrategicModeling/scripts'), ...sourceFiles('StrategicModeling/references'),
  ...sourceFiles('StrategicModeling/skills'), ...sourceFiles('Auth/scripts'),
].sort();
// Auth implementation changes invalidate proposals just as SM contract changes do.
export const smCatalogSha256 = createHash('sha256').update(JSON.stringify(catalogFiles.map(path =>
  [path, createHash('sha256').update(readFileSync(join(packageRoot, path))).digest('hex')]))).digest('hex');

export function requireSmExecutor(executor) {
  requireThat(isAuthenticatedExecutor(executor), 'Use an executor issued by the shared Auth skill.', 'SM_AUTH_REQUIRED');
  requireThat(executor.metadata.catalogSha256 === smCatalogSha256,
    'The Auth session binding does not match this SM and Auth runtime.', 'SM_AUTH_REQUIRED');
  requireThat(executor.metadata.business === 'Planning',
    'Strategic Modeling requires a Planning business-process environment.', 'SM_PRODUCT_BOUNDARY');
  return executor;
}

export function mapAuthFailure(error) {
  const codes = {
    EPM_IDENTITY_CHANGED: ['SM_AUTH_REQUIRED', 'The Auth binding changed; establish a fresh session and review a new proposal.'],
    EPM_CREDENTIAL_UNAVAILABLE: ['SM_AUTH_REQUIRED', 'The shared Auth session is unavailable; use Auth to recover it.'],
    EPM_AUTH_EXCHANGE_UNCERTAIN: ['SM_AUTH_REQUIRED', 'Auth renewal has an uncertain outcome; recover through Auth before another operation.'],
    EPM_CONNECTION_INVALID: ['SM_AUTH_REQUIRED', 'The shared Auth connection is invalid.'],
    EPM_REQUEST_CANCELLED: ['SM_CANCELLED', 'Request cancelled; inspect request-sent evidence before further action.'],
    EPM_REQUEST_TIMEOUT: ['SM_TIMEOUT', 'Request timed out; inspect request-sent evidence before further action.'],
    EPM_REDIRECT_BLOCKED: ['SM_HTTP_ERROR', 'A redirect was blocked; no retry was performed.'],
    EPM_NETWORK_FAILED: ['SM_TRANSPORT_ERROR', 'The configured transport failed; no retry was performed.'],
  };
  if (!codes[error?.code]) return error;
  const [code, message] = codes[error.code];
  const mapped = new SmError(code, message, Number.isInteger(error.status) ? error.status : undefined);
  mapped.authCode = error.code;
  mapped.requestSent = error.requestSent === true;
  mapped.authenticationRequestSent = error.authenticationRequestSent === true;
  if (error.authenticationOutcome === 'uncertain') mapped.authenticationOutcome = 'uncertain';
  if (['ENOTFOUND', 'EAI_AGAIN', 'ECONNREFUSED', 'ECONNRESET', 'ETIMEDOUT'].includes(error.networkCode)) mapped.networkCode = error.networkCode;
  return mapped;
}

export function createSmConnectionProvider(options = {}) {
  const allowed = new Set(['environmentRegistry', 'environmentId', 'connectionName', 'transport', 'timeoutMs', 'pythonExecutable']);
  requireThat(Object.keys(options).every(key => allowed.has(key)),
    'Configure the shared Auth registry and optional transport; identity and credentials are Auth-owned.', 'SM_CONNECTION_INVALID');
  const { environmentRegistry, environmentId, connectionName = 'default', transport, timeoutMs, pythonExecutable } = options;
  requireThat(typeof connectionName === 'string' && connectionName.trim(), 'Choose a nonblank connection name.', 'SM_CONNECTION_INVALID');
  let connection;
  return Object.freeze({
    async getConnection(name) {
      if (name !== connectionName) return null;
      connection ??= createAuthenticatedExecutor({ environmentRegistry, environmentId,
        catalogSha256: smCatalogSha256, transport, timeoutMs, pythonExecutable }).then(requireSmExecutor);
      return connection;
    },
    async close() { if (connection) await (await connection).close(); },
  });
}
