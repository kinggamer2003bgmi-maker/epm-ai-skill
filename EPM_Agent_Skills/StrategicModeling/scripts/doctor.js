import { createSmClientLibrary } from './epm_sm_core/index.js';
const missing = ['structuredClone', 'AbortController', 'Headers', 'Response', 'TextEncoder', 'TextDecoder'].filter(key => typeof globalThis[key] === 'undefined');
const library = createSmClientLibrary({ provider: { getConnection: async () => null } });
console.log(JSON.stringify({ ok: !missing.length, runtime: process.version, platform: process.platform,
  architecture: process.arch, missing, analysisCommands: library.discover().length,
  documentedRestOperations: library.listRestOperations().length, epmRequests: 0,
  note: 'Local runtime check only; authentication, network and live SM behavior are not verified.' }, null, 2));
if (missing.length) process.exitCode = 1;
