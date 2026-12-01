import { createHash } from 'node:crypto';
import { canonical } from './operation-policy.js';

const typed = schema => schema && typeof schema === 'object' && (schema.type || schema.$ref || schema.oneOf || schema.anyOf || schema.allOf || schema.enum);
const risks = new Set(['READ', 'WRITE', 'LOAD_RULE_EXPORT', 'ARTIFACT_EXPORT']);
function validateReferences(value, document, seen = new Set()) {
  if (!value || typeof value !== 'object' || seen.has(value)) return;
  seen.add(value);
  if (value.$ref) {
    if (typeof value.$ref !== 'string' || !value.$ref.startsWith('#/components/schemas/')) throw new Error('Only local schema references are supported.');
    const target = value.$ref.slice(2).split('/').reduce((node, key) => node?.[key.replace(/~1/g, '/').replace(/~0/g, '~')], document);
    if (!target) throw new Error('Schema reference cannot be resolved.');
    validateReferences(target, document, seen);
  }
  if (value.type === 'array' && !typed(value.items)) throw new Error('Array items need a typed schema.');
  for (const item of Object.values(value)) validateReferences(item, document, seen);
}
// Build-only normalized public OpenAPI. Raw UI contracts are never silently converted into executable routes.
export function generateContractCatalog(documents, approval) {
  if (!approval?.reference || !approval?.reviewer || !approval?.sourceDigests) throw new Error('API-owner approval and source digests are required.');
  const operations = new Map();
  const sources = [];
  for (const [source, document] of Object.entries(documents)) {
    const sha256 = createHash('sha256').update(canonical(document)).digest('hex');
    if (approval.sourceDigests[source] !== sha256) throw new Error('Approved source digest does not match.');
    if (!/^3\./.test(document.openapi || '')) throw new Error('Supply normalized OpenAPI 3 JSON.');
    sources.push({ source, sha256 });
    for (const [path, methods] of Object.entries(document.paths || {})) {
      if (!/^\/applications(?:\/|$)/.test(path) || /internal|efsuirest|(?:^|\/)\.\.?($|\/)|%|\\|\?/.test(path)) throw new Error('Only reviewed public application routes may be generated.');
      for (const [method, definition] of Object.entries(methods)) {
        if (!['get', 'post', 'put', 'patch', 'delete'].includes(method)) continue;
        const { operationId, security = document.security, 'x-epm-risk': risk } = definition;
        if (typeof operationId !== 'string' || !/^[A-Za-z][A-Za-z0-9_]*$/.test(operationId) || operations.has(operationId)) throw new Error('Operation IDs must be durable, unique identifiers.');
        if (!risks.has(risk) || !Array.isArray(security) || !security.length || security.some(item => !Object.keys(item).length)) throw new Error('Explicit risk and authentication metadata are required.');
        for (const requirement of security) for (const scheme of Object.keys(requirement)) {
          if (!document.components?.securitySchemes?.[scheme]) throw new Error('Declared authentication scheme is missing.');
        }
        const parameters = [...(methods.parameters || []), ...(definition.parameters || [])];
        if (parameters.some(parameter => parameter.$ref || !['path', 'query'].includes(parameter.in) || !typed(parameter.schema))) throw new Error('Resolve typed path/query parameters before generation.');
        if (new Set(parameters.map(parameter => `${parameter.in}:${parameter.name}`)).size !== parameters.length) throw new Error('Duplicate parameters need explicit normalization.');
        for (const match of path.matchAll(/\{([^}]+)\}/g)) {
          if (!parameters.some(parameter => parameter.in === 'path' && parameter.name === match[1] && parameter.required === true)) throw new Error('Path placeholders need required typed parameters.');
        }
        const input = definition.requestBody?.content?.['application/json']?.schema;
        if (definition.requestBody && !typed(input)) throw new Error('Typed JSON request body required.');
        const success = Object.entries(definition.responses || {}).find(([status]) => /^2\d\d$/.test(status));
        const output = success?.[1]?.content?.['application/json']?.schema;
        if (!typed(output)) throw new Error('A typed success response is required.');
        validateReferences({ parameters, input, output }, document);
        const retry = definition['x-epm-retry'];
        if (!['NO_AUTOMATIC_REPLAY', 'IDEMPOTENT_HOST_CONTROLLED'].includes(retry)) throw new Error('Explicit retry semantics required.');
        operations.set(operationId, { operationId, method: method.toUpperCase(), path, parameters, inputSchema: input || null,
          outputSchema: output, components: document.components?.schemas || {}, risk, security, retry,
          apiVersion: document.info?.version || 'UNKNOWN', tags: definition.tags || [], source, sha256 });
      }
    }
  }
  if (!operations.size) throw new Error('No approved operations found.');
  return { schemaVersion: 1, approval: { reference: approval.reference, reviewer: approval.reviewer },
    sources: sources.sort((a, b) => a.source.localeCompare(b.source)),
    operations: [...operations.values()].sort((a, b) => a.operationId.localeCompare(b.operationId)) };
}

export function assertContractCompatibility(previous, current) {
  const newer = new Map(current.operations.map(operation => [operation.operationId, operation]));
  for (const operation of previous.operations) {
    const next = newer.get(operation.operationId);
    for (const field of ['method', 'path', 'inputSchema', 'outputSchema', 'components', 'parameters', 'risk', 'security', 'retry']) {
      if (!next || canonical(operation[field]) !== canonical(next[field])) throw new Error('Wire contract change requires a reviewed migration.');
    }
  }
}
