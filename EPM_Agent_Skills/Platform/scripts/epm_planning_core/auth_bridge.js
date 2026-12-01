import { createAuthenticatedExecutor, isAuthenticatedExecutor } from '../../../Auth/scripts/epm_auth_node.mjs';
import { createHash } from 'node:crypto';
import { readFileSync, readdirSync, lstatSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import path from 'node:path';

// Auth owns every credential and session. Planning passes only the generated
// registry reference and its current catalog fingerprint across this boundary.
export function planningCatalogSha256() {
  const digest = createHash('sha256');
  const packageRoot = fileURLToPath(new URL('../../../', import.meta.url));
  const assertPlainPath = target => {
    for (let current = path.resolve(target); ; current = path.dirname(current)) {
      if (lstatSync(current).isSymbolicLink()) throw Object.assign(new Error('Source dependencies must not be symbolic links.'), { code: 'EPM_CONNECTION_INVALID' });
      if (current === path.resolve(packageRoot)) break;
    }
  };
  for (const [label, directory] of [['planning', new URL('./', import.meta.url)], ['specs', new URL('../../references/specs/', import.meta.url)], ['Auth', new URL('../../../Auth/scripts/', import.meta.url)]]) {
    digest.update(label).update('\0');
    const base = fileURLToPath(directory);
    assertPlainPath(base);
    const collect = current => readdirSync(current, { withFileTypes: true }).flatMap(entry => {
      const file = path.join(current, entry.name);
      if (entry.isSymbolicLink()) throw Object.assign(new Error('Source dependencies must not be symbolic links.'), { code: 'EPM_CONNECTION_INVALID' });
      return entry.isDirectory() && entry.name !== '__pycache__' ? collect(file)
        : entry.isFile() && /\.(?:py|js|mjs|yaml|json)$/.test(entry.name) ? [file] : [];
    });
    for (const file of collect(base).sort()) digest.update(path.relative(base, file)).update('\0').update(readFileSync(file)).update('\0');
  }
  for (const file of ['../../package.json', '../../skills/data-exploration/references/manifest.json']) {
    const target = new URL(file, import.meta.url); assertPlainPath(fileURLToPath(target));
    digest.update(file).update('\0').update(readFileSync(target)).update('\0');
  }
  return digest.digest('hex');
}
export async function createAuthConnection(options = {}) {
  const allowed = new Set(['environmentRegistry', 'environmentId', 'transport', 'timeoutMs', 'cookiePolicy', 'pythonExecutable']);
  if (!options || typeof options !== 'object' || Object.keys(options).some(key => !allowed.has(key))) {
    throw Object.assign(new Error('Use an Auth session registry and supported transport options.'), { code: 'EPM_CONNECTION_INVALID' });
  }
  return createAuthenticatedExecutor({ ...options, catalogSha256: planningCatalogSha256() });
}
export { isAuthenticatedExecutor };
