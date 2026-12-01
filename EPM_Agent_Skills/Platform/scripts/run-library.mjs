#!/usr/bin/env node
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { spawn } from 'node:child_process';
import { createClientLibrary, runtimeCapabilities } from './epm_planning_core/index.js';
const root = fileURLToPath(new URL('../', import.meta.url));
const fail = (code, message) => Object.assign(new Error(message), { code });
export function publicLaunchFailure(error) {
  const allowed = new Set(['EPM_LIBRARY_LAUNCH_ARGUMENT_INVALID', 'EPM_LIBRARY_LAUNCH_CONFIG_INVALID',
    'EPM_PROVIDER_UNAVAILABLE', 'EPM_OPERATION_UNKNOWN', 'EPM_OPERATION_DENIED']);
  const code = allowed.has(error?.code) ? error.code : 'EPM_LIBRARY_LAUNCH_FAILED';
  return { code, message: code === 'EPM_LIBRARY_LAUNCH_ARGUMENT_INVALID' ? 'Use --registry, --environment, --server, --provider, --config, --check or --describe.'
    : code === 'EPM_PROVIDER_UNAVAILABLE' ? 'The Auth-backed provider is unavailable.' : 'Planning launch failed. Check local settings and the shared Auth session.' };
}
export function resolveHostPath(value, base, paths = path) {
  if (typeof value !== 'string' || !value.trim()) throw fail('EPM_LIBRARY_LAUNCH_CONFIG_INVALID', 'A nonempty local path is required.');
  return value.startsWith('file:') ? fileURLToPath(value) : paths.resolve(base, value);
}
export function launchSettings(argv, env = process.env) {
  const values = {}, flags = { check: false };
  for (let i = 0; i < argv.length; i++) {
    if (argv[i] === '--check') flags.check = true;
    else if (['--registry', '--environment', '--server', '--provider', '--config', '--describe', '--python'].includes(argv[i]) && argv[i + 1]) values[argv[i].slice(2)] = argv[++i];
    else throw fail('EPM_LIBRARY_LAUNCH_ARGUMENT_INVALID', 'Unsupported launcher option.');
  }
  let config = {}, base = process.cwd();
  if (values.config) {
    const file = resolveHostPath(values.config, base); base = path.dirname(file);
    try { config = JSON.parse(fs.readFileSync(file, 'utf8')); } catch { throw fail('EPM_LIBRARY_LAUNCH_CONFIG_INVALID', 'Unreadable launcher configuration.'); }
    if (!config || typeof config !== 'object' || Array.isArray(config) || Object.keys(config).some(key => !['environmentRegistry', 'environmentId', 'server', 'providerModule', 'pythonExecutable'].includes(key))) {
      throw fail('EPM_LIBRARY_LAUNCH_CONFIG_INVALID', 'Unsupported launcher configuration fields.');
    }
  }
  const registryValue = values.registry ?? (env.EPM_AUTH_REGISTRY || undefined) ?? config.environmentRegistry;
  const providerValue = values.provider ?? (env.EPM_CLIENT_LIBRARY_PROVIDER || undefined) ?? config.providerModule;
  const environmentRegistry = registryValue ? resolveHostPath(registryValue, values.registry || env.EPM_AUTH_REGISTRY ? process.cwd() : base) : undefined;
  const providerModule = providerValue ? resolveHostPath(providerValue, values.provider || env.EPM_CLIENT_LIBRARY_PROVIDER ? process.cwd() : base) : undefined;
  if (environmentRegistry && providerModule) throw fail('EPM_LIBRARY_LAUNCH_ARGUMENT_INVALID', 'Choose one Auth session source.');
  const describe = values.describe?.split(',');
  if (describe?.some(value => !value.trim())) throw fail('EPM_LIBRARY_LAUNCH_ARGUMENT_INVALID', 'Empty operation name.');
  if (providerModule && !fs.existsSync(providerModule)) throw fail('EPM_PROVIDER_UNAVAILABLE', 'Provider not found.');
  return { libraryPath: root, environmentRegistry, environmentId: values.environment ?? (env.EPM_AUTH_ENVIRONMENT || undefined) ?? config.environmentId,
    pythonExecutable: values.python ?? (env.EPM_AUTH_PYTHON || undefined) ?? config.pythonExecutable, server: values.server ?? (env.EPM_PLANNING_CONNECTION_NAME || undefined) ?? config.server ?? 'planning', providerModule, describe, ...flags };
}
export async function run(argv = process.argv.slice(2), env = process.env) {
  const settings = launchSettings(argv, env);
  if (settings.check || settings.describe) {
    const client = await createClientLibrary();
    try {
      const result = settings.describe ? { name: client.name, version: client.version, operations: settings.describe.map(name => client.describe(name)) }
        : { status: 'OK', library: { name: client.name, version: client.version }, runtime: { node: process.versions.node, platform: process.platform, architecture: process.arch },
          providerConfigured: Boolean(settings.providerModule || settings.environmentRegistry), planningRequests: 0, capabilities: runtimeCapabilities(), warnings: [] };
      process.stdout.write(JSON.stringify(result) + '\n');
    } finally { client.close(); }
    return;
  }
  const childEnv = { ...env, EPM_AUTH_REGISTRY: settings.environmentRegistry || '', EPM_AUTH_ENVIRONMENT: settings.environmentId || '',
    EPM_AUTH_PYTHON: settings.pythonExecutable || '', EPM_PLANNING_CONNECTION_NAME: settings.server, EPM_CLIENT_LIBRARY_PROVIDER: settings.providerModule || '' };
  const child = spawn(process.execPath, [fileURLToPath(new URL('./epm_planning.js', import.meta.url))], { env: childEnv, stdio: ['inherit', 'inherit', 'pipe'] });
  let failed = false;
  child.stderr.on('data', () => { failed = true; });
  await new Promise((resolve, reject) => {
    child.once('error', () => reject(fail('EPM_LIBRARY_LAUNCH_FAILED', 'Cannot launch Planning.')));
    child.once('close', code => { process.exitCode = code ?? 1; if (failed && code !== 0) process.stderr.write('Planning session stopped. No operation was automatically replayed.\n'); resolve(); });
  });
}
if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  try { await run(); } catch (error) { process.stdout.write(JSON.stringify({ id: null, error: publicLaunchFailure(error) }) + '\n'); process.exitCode = 1; }
}
