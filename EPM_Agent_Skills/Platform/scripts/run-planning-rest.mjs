#!/usr/bin/env node
import fs from 'node:fs/promises';
import path from 'node:path';
import { createHash, randomUUID } from 'node:crypto';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { createAuthConnection, planningCatalogSha256 } from './epm_planning_core/auth_bridge.js';
import { completeFormGrid, formGrid, formGridReadBack } from './epm_planning_core/form-patch.js';
import { isAuthenticatedExecutor } from '../../Auth/scripts/epm_auth_node.mjs';

const specs = new URL('../references/specs/', import.meta.url);
const fail = (code, message) => Object.assign(new Error(message), { code });
const invalid = () => fail('EPM_REST_ARGUMENT_INVALID', 'Use documented catalog keys, parameters and JSON payloads.');
const plain = value => value !== null && typeof value === 'object' && !Array.isArray(value);
const freeze = value => {
  if (value && typeof value === 'object') { Object.values(value).forEach(freeze); Object.freeze(value); }
  return value;
};
const formPatchPath = /^\/HyperionPlanning\/rest\/v3\/applications\/[^/]+\/formdefinitions\/[^/]+$/;
// These exact POST contracts retrieve data; configured artifact load rules still apply.
const retrievals = new Set([
  'epm-pbcs-applications-api:POST:/applications/{application}/forms/{idorname}/exportdata',
  'epm-pbcs-applications-api:POST:/applications/{appname}/dashboards/{idorname}/exportdata',
  'epm-pbcs-dimensions-api:POST:/applications/{appname}/members/action/search',
  'epm-pbcs-dimension-api:POST:/applications/{appname}/plantypes/{plantype}/dimensions/{dimname}/memberselectionmembers',
  'epm-pbcs-semantic-foundation-api:POST:/applications/{application}/semanticfoundation/pov',
  'epm-pbcs-semantic-foundation-api:POST:/applications/{application}/semanticfoundation/forms/action/findbyslices'
]);
const messages = {
  EPM_REST_ARGUMENT_INVALID: 'Use documented catalog keys, parameters and JSON payloads.',
  EPM_REST_CONTRACT_CHANGED: 'Contract and catalog differ. Obtain a complete approved package.',
  EPM_REST_REFERENCE_ONLY: 'This operation ships as reference and is not executable under this package policy.',
  EPM_REST_MEDIA_UNSUPPORTED: 'Use an authenticated host tool supporting the documented non-JSON media type.',
  EPM_REST_PROVIDER_UNAVAILABLE: 'Expose an authenticated REST host provider; do not recreate the EPM connection.',
  EPM_REST_AUTH_INVALID: 'Use the shared Infra Auth session for this Planning target.',
  EPM_REST_NETWORK_FAILED: 'The Planning target could not be reached from this execution context.',
  EPM_REST_APPROVAL_REQUIRED: 'The trusted host must authorize this operation under its configured policy.',
  EPM_REST_FORM_GRID_REQUIRED: 'Form PATCH must include the complete saved grid axes. Read the form first and preserve its POV, page, row and column definitions.',
  EPM_REST_DISPATCH_UNCERTAIN: 'The request may have executed. Reconcile target state; do not replay it.',
  EPM_REST_FAILED: 'REST adapter failed. Review local host diagnostics without exposing credentials.'
};
export function publicFailure(error) {
  const code = Object.hasOwn(messages, error?.code) ? error.code : 'EPM_REST_FAILED';
  return { code, message: messages[code] };
}

export async function catalog() {
  return JSON.parse(await fs.readFile(new URL('endpoint-catalog.json', specs), 'utf8')).operations;
}

export async function describe(key) {
  const entry = (await catalog()).find(item => item.key === key);
  if (!entry) throw invalid();
  const digest = createHash('sha256').update(await fs.readFile(new URL(entry.spec, specs))).digest('hex');
  if (digest !== entry.sha256) throw fail('EPM_REST_CONTRACT_CHANGED');
  return entry;
}

export async function prepareRequest(input) {
  if (!plain(input) || Object.keys(input).some(key => ![
    'key', 'server', 'pathParameters', 'query', 'body', 'approvalReference', 'timeoutMs'
  ].includes(key)) || typeof input.server !== 'string' || !input.server.trim()) throw invalid();
  const entry = await describe(input.key);
  if (entry.execution !== 'DIRECT_OR_HOST') throw fail('EPM_REST_REFERENCE_ONLY');
  const successMedia = Object.entries(entry.responses).filter(([status]) => /^2/.test(status))
    .flatMap(([, media]) => media);
  if (successMedia.length && !successMedia.some(type => type === 'application/json' || type.endsWith('+json'))) {
    throw fail('EPM_REST_MEDIA_UNSUPPORTED');
  }
  const params = input.pathParameters ?? {}, query = input.query ?? {};
  if (!plain(params) || !plain(query)) throw invalid();
  const names = [...entry.path.matchAll(/\{([^}]+)\}/g)].map(match => match[1]);
  if (Object.keys(params).some(name => !names.includes(name))) throw invalid();
  const resolvedPath = entry.path.replace(/\{([^}]+)\}/g, (_, name) => {
    const value = params[name];
    if (!['string', 'number'].includes(typeof value) || !String(value).trim()
      || ['.', '..'].includes(String(value)) || /[\x00-\x1f\\/]/.test(String(value))) throw invalid();
    return encodeURIComponent(String(value));
  });
  const queryNames = entry.parameters.filter(item => item.in === 'query').map(item => item.name);
  if (Object.keys(query).some(name => !queryNames.includes(name))) throw invalid();
  for (const parameter of entry.parameters) {
    if (parameter.required && parameter.in !== 'path'
      && (parameter.in !== 'query' || !Object.hasOwn(query, parameter.name))) throw invalid();
  }
  const hasBody = Object.hasOwn(input, 'body');
  if (entry.requestBody.required && !hasBody || entry.method === 'GET' && hasBody) throw invalid();
  if (hasBody && !Object.keys(entry.requestBody.content || {}).some(type => type === 'application/json' || type.endsWith('+json'))) {
    throw fail('EPM_REST_MEDIA_UNSUPPORTED');
  }
  const timeoutMs = input.timeoutMs ?? 120000;
  if (!Number.isSafeInteger(timeoutMs) || timeoutMs <= 0 || timeoutMs > 2147483647) throw invalid();
  return freeze({ key: entry.key, contract: entry.reference, contractSha256: entry.sha256,
    server: input.server, method: entry.method, path: resolvedPath,
    query: structuredClone(query), ...(hasBody ? { body: structuredClone(input.body) } : {}),
    ...(input.approvalReference !== undefined ? { approvalReference: input.approvalReference } : {}),
    correlationId: randomUUID(), timeoutMs });
}

// Provider code is trusted host configuration, never an operation argument.
export async function executeRequest(input, provider) {
  if (Buffer.byteLength(JSON.stringify(input)) > 8 * 1024 * 1024) throw invalid();
  const request = await prepareRequest(input);
  const executor = provider?.authExecutor;
  if (!isAuthenticatedExecutor(executor) || executor.metadata?.business !== 'Planning'
    || executor.metadata?.catalogSha256 !== planningCatalogSha256()) throw fail('EPM_REST_AUTH_INVALID');
  let target;
  try { target = new URL(request.server); } catch { throw invalid(); }
  if (target.protocol !== 'https:' || target.origin !== executor.origin || target.username || target.password
    || target.search || target.hash) throw fail('EPM_REST_AUTH_INVALID');
  const governance = request.key.startsWith('epm-pbcs-business-concepts-api:')
    || /^epm-pbcs-objects-api:(?:GET|POST|PUT):.*\/businessconceptassociations(?:\/action\/delete)?$/.test(request.key)
    || /^epm-pbcs-semantic-foundation-api:POST:.*\/semanticfoundation\/workbooks\/action\/(?:import|export)$/.test(request.key);
  const reviewed = request.method !== 'GET' && !governance && !retrievals.has(request.key);
  if (reviewed) {
    let approved = false;
    try {
      approved = typeof provider.approvePlanningRest === 'function'
        && typeof provider.verifyPlanningRest === 'function'
        && typeof request.approvalReference === 'string' && Boolean(request.approvalReference.trim())
        && await provider.approvePlanningRest(request) === true;
    } catch { /* Private review errors never become public diagnostics. */ }
    if (!approved) throw fail('EPM_REST_APPROVAL_REQUIRED');
  }
  const controller = new AbortController();
  let timer;
  const timeout = new Promise((_, reject) => {
    timer = setTimeout(() => {
      controller.abort(); reject(fail('EPM_REST_DISPATCH_UNCERTAIN'));
    }, request.timeoutMs);
  });
  try {
    const isFormPatch = request.method === 'PATCH' && formPatchPath.test(request.path);
    const readForm = async () => {
      const raw = await Promise.race([executor.request({ url: new URL(request.path, executor.origin).href,
        method: 'GET', headers: { Accept: 'application/json' }, signal: controller.signal }), timeout]);
      if (!raw.ok || raw.redirected) return null;
      const content = await raw.text();
      if (Buffer.byteLength(content) > 32 * 1024 * 1024) return null;
      try { return JSON.parse(content); } catch { return null; }
    };
    if (isFormPatch) {
      let savedForm;
      try { savedForm = await readForm(); }
      catch { throw fail('EPM_REST_FORM_GRID_REQUIRED'); }
      if (!completeFormGrid(formGrid(savedForm), request.body?.gridDefinition)) {
        throw fail('EPM_REST_FORM_GRID_REQUIRED');
      }
    }
    const response = await Promise.race([
      Promise.resolve().then(async () => {
        const url = new URL(request.path, executor.origin);
        for (const [name, value] of Object.entries(request.query)) {
          const values = Array.isArray(value) ? value : [value];
          for (const item of values) {
            if (item === null || !['string', 'number', 'boolean', 'object'].includes(typeof item)) throw invalid();
            url.searchParams.append(name, typeof item === 'object' ? JSON.stringify(item) : String(item));
          }
        }
        const raw = await executor.request({ url: url.href, method: request.method,
          headers: { Accept: 'application/json', ...(Object.hasOwn(request, 'body') ? { 'Content-Type': 'application/json' } : {}) },
          ...(Object.hasOwn(request, 'body') ? { body: JSON.stringify(request.body) } : {}), signal: controller.signal });
        const content = await raw.text();
        if (Buffer.byteLength(content) > 32 * 1024 * 1024) throw fail('EPM_REST_DISPATCH_UNCERTAIN');
        let body;
        try { body = content ? JSON.parse(content) : {}; }
        catch {
          if (raw.ok) throw fail('EPM_REST_MEDIA_UNSUPPORTED');
          body = { error: 'Non-JSON error response omitted.' };
        }
        return { status: raw.status, redirected: raw.redirected, body };
      }), timeout
    ]);
    if (!plain(response) || !Number.isInteger(response.status) || response.status < 200
      || response.status > 599 || response.status >= 300 && response.status < 400
      || response.redirected || !Object.hasOwn(response, 'body')) throw fail('EPM_REST_DISPATCH_UNCERTAIN');
    const result = { correlationId: request.correlationId, key: request.key,
      httpStatus: response.status, body: response.body, automaticRetry: false };
    if (Buffer.byteLength(JSON.stringify(result)) > 32 * 1024 * 1024) throw fail('EPM_REST_DISPATCH_UNCERTAIN');
    const success = response.status >= 200 && response.status < 300;
    let formAxesVerified = !isFormPatch;
    if (success && isFormPatch) {
      try { formAxesVerified = formGridReadBack(request.body.gridDefinition, formGrid(await readForm())); }
      catch { formAxesVerified = false; }
    }
    let verified = false;
    if (success && reviewed && formAxesVerified) {
      try { verified = await Promise.race([provider.verifyPlanningRest(request, freeze(structuredClone(result))), timeout]) === true; }
      catch { verified = false; }
    }
    return { ...result, status: !success ? 'HTTP_ERROR' : !reviewed ? 'RESPONSE_RECEIVED'
      : verified ? 'VERIFIED' : 'UNVERIFIED', verification: reviewed ? verified : 'AGENT_MUST_CHECK_BODY',
      ...(isFormPatch ? { formAxesVerified } : {}) };
  } catch (error) {
    if (error?.code === 'EPM_NETWORK_FAILED') throw fail('EPM_REST_NETWORK_FAILED');
    if (['EPM_CREDENTIAL_UNAVAILABLE', 'EPM_IDENTITY_CHANGED', 'EPM_CONNECTION_INVALID'].includes(error?.code)) {
      throw fail('EPM_REST_AUTH_INVALID');
    }
    if (['EPM_REST_MEDIA_UNSUPPORTED', 'EPM_REST_ARGUMENT_INVALID', 'EPM_REST_FORM_GRID_REQUIRED'].includes(error?.code)) throw error;
    throw fail(request.method === 'GET' ? 'EPM_REST_FAILED' : 'EPM_REST_DISPATCH_UNCERTAIN');
  }
  finally { clearTimeout(timer); }
}

async function main(args) {
  if (args.length !== 2) throw invalid();
  if (args[0] === '--discover') {
    const keyword = args[1].toLowerCase();
    return (await catalog()).filter(item => [item.key, item.summary, item.operationId].join(' ').toLowerCase().includes(keyword))
      .map(({ key, method, path, summary, execution }) => ({ key, method, path, summary, execution }));
  }
  if (args[0] === '--describe') return describe(args[1]);
  if (args[0] !== '--request') throw invalid();
  const source = await fs.readFile(args[1]);
  if (source.length > 8 * 1024 * 1024) throw invalid();
  const input = JSON.parse(source);
  await prepareRequest(input); // Reject invalid/unsupported requests before importing private code.
  const registry = process.env.EPM_AUTH_REGISTRY;
  if (!registry || !path.isAbsolute(registry)) throw fail('EPM_REST_AUTH_INVALID');
  const executor = await createAuthConnection({ environmentRegistry: registry,
    ...(process.env.EPM_AUTH_ENVIRONMENT ? { environmentId: process.env.EPM_AUTH_ENVIRONMENT } : {}),
    ...(process.env.EPM_AUTH_PYTHON ? { pythonExecutable: process.env.EPM_AUTH_PYTHON } : {}) });
  try {
    const modulePath = process.env.EPM_PLANNING_REST_APPROVAL_PROVIDER;
    let callbacks = {};
    if (modulePath) {
      if (!path.isAbsolute(modulePath)) throw fail('EPM_REST_PROVIDER_UNAVAILABLE');
      try { callbacks = (await import(pathToFileURL(modulePath).href)).default; }
      catch { throw fail('EPM_REST_PROVIDER_UNAVAILABLE'); }
    }
    return await executeRequest(input, { ...callbacks, authExecutor: executor });
  } finally { executor.close(); }
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  try { process.stdout.write(JSON.stringify(await main(process.argv.slice(2))) + '\n'); }
  catch (error) { process.stdout.write(JSON.stringify({ error: publicFailure(error) }) + '\n'); process.exitCode = 1; }
}
