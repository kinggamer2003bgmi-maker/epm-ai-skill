import { createClientLibrary, runtimeCapabilities } from './epm_planning_core/index.js';

// Installation diagnostics stay local: no provider import, authentication or Planning probe.
const client = await createClientLibrary();
try {
  console.log(JSON.stringify({ status: 'OK', library: { name: client.name, version: client.version },
    runtime: { node: process.versions.node, platform: process.platform, architecture: process.arch },
    operations: client.listOperations().length, planningRequests: 0,
    capabilities: runtimeCapabilities(), warnings: [] }, null, 2));
} finally { client.close(); }
