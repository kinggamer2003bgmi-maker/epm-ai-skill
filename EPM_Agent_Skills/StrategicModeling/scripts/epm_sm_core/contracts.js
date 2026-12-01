import { readFileSync } from 'node:fs';

export const spec = JSON.parse(readFileSync(new URL('../../references/strategic-modeling-openapi.yaml', import.meta.url), 'utf8'));
export class SmError extends Error {
  constructor(code, message, status) { super(message); this.code = code; this.status = status; }
}
export function requireThat(condition, message, code = 'SM_INVALID_INPUT') {
  if (!condition) throw new SmError(code, message);
}
export function identifier(value) {
  requireThat(typeof value === 'string' && value.trim() && value.length <= 512 && !/[\x00-\x1f]/.test(value)
    && !['.', '..'].includes(value), 'A nonblank, bounded identifier is required.');
  return value;
}
export const finite = value => typeof value === 'number' && Number.isFinite(value);
export function collection(payload) {
  const rows = Array.isArray(payload) ? payload : payload?.items;
  requireThat(Array.isArray(rows), 'Expected an SM collection.', 'SM_RESPONSE_CONTRACT');
  return rows;
}
function dereference(schema) {
  if (!schema?.$ref) return schema || {};
  requireThat(schema.$ref.startsWith('#/components/schemas/'), 'Unsupported schema reference.');
  const result = spec.components.schemas[schema.$ref.split('/').at(-1)];
  requireThat(result, 'Unknown schema reference.');
  return result;
}
export function validate(value, inputSchema, label = 'input') {
  const schema = dereference(inputSchema);
  if (value === null && schema.nullable) return;
  for (const part of schema.allOf || []) validate(value, part, label);
  if (schema.enum) requireThat(schema.enum.includes(value), `${label}: unsupported enum value.`);
  if (schema.type === 'object') {
    requireThat(value !== null && typeof value === 'object' && !Array.isArray(value), `${label}: expected object.`);
    for (const key of schema.required || []) requireThat(value[key] !== undefined, `${label}.${key}: required.`);
    for (const [key, child] of Object.entries(schema.properties || {})) if (value[key] !== undefined) validate(value[key], child, `${label}.${key}`);
  } else if (schema.type === 'array') {
    requireThat(Array.isArray(value) && value.length >= (schema.minItems || 0) && value.length <= 10000, `${label}: invalid array.`);
    for (const item of value) validate(item, schema.items || {}, label);
  } else if (schema.type === 'string') {
    requireThat(typeof value === 'string' && value.length >= (schema.minLength || 0) && (!schema.pattern || new RegExp(schema.pattern).test(value)), `${label}: invalid string.`);
  } else if (schema.type === 'number' || schema.type === 'integer') {
    requireThat(finite(value) && (schema.type !== 'integer' || Number.isInteger(value)), `${label}: expected finite number.`);
    requireThat((schema.minimum === undefined || value >= schema.minimum) && (schema.maximum === undefined || value <= schema.maximum), `${label}: outside allowed bounds.`);
  } else if (schema.type === 'boolean') requireThat(typeof value === 'boolean', `${label}: expected boolean.`);
}
const writeIds = new Set(['Model_createScenario', 'Model_importDataSlice', 'Model_calculateScenario']);
export const operations = Object.entries(spec.paths).flatMap(([path, methods]) => Object.entries(methods)
  .filter(([method]) => ['get', 'post', 'patch', 'delete'].includes(method))
  .map(([method, op]) => ({ ...op, path, method: method.toUpperCase(),
    effect: method === 'get' || ['Model_executeGoalSeek', 'Model_exportDataSlice'].includes(op.operationId) ? 'read' : 'write',
    enabled: method === 'get' || ['Model_executeGoalSeek', 'Model_exportDataSlice'].includes(op.operationId) || writeIds.has(op.operationId) })));
export function describeOperation(id) {
  const operation = operations.find(row => row.operationId === id);
  requireThat(operation, 'Unknown SM operation.', 'SM_UNSUPPORTED_OPERATION');
  return structuredClone(operation);
}
export function operationRequest(id, { path = {}, query = {}, body } = {}) {
  const op = describeOperation(id);
  requireThat(op.enabled, 'This SM operation is documented but not enabled.', 'SM_UNSUPPORTED_OPERATION');
  const route = op.path.replace(/\{([^}]+)\}/g, (_, name) => encodeURIComponent(identifier(path[name])));
  const allowedQuery = new Map((op.parameters || []).filter(p => p.in === 'query').map(p => [p.name, p]));
  for (const [key, value] of Object.entries(query)) {
    requireThat(allowedQuery.has(key), `Unsupported query parameter: ${key}`);
    validate(value, allowedQuery.get(key).schema, key);
  }
  for (const parameter of allowedQuery.values()) if (parameter.required) requireThat(query[parameter.name] !== undefined, `${parameter.name}: required.`);
  if (op.requestBody) validate(body, op.requestBody.content['application/json'].schema, 'body');
  else requireThat(body === undefined, 'This operation has no request body.');
  const search = new URLSearchParams(Object.entries(query).map(([key, val]) => [key, String(val)]));
  return { method: op.method, path: `/HyperionPlanning/rest/sm${route}${search.size ? '?' + search : ''}`, body, effect: op.effect, operationId: id };
}
