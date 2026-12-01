import { s, InputSchema, toJSONSchema } from "./input-schema.js";
import { operationMetadata } from './operation-policy.js';
import { publicFailure } from './public-errors.js';

export class OperationRegistry {
  #descriptions = new Map();
  constructor({ instructions, context }) {
    this.instructions = instructions;
    this.context = context;
    this.operations = Object.create(null);
  }
  registerOperation(name, definition, handler) {
    if (this.operations[name]) throw new Error(`Duplicate operation '${name}'.`);
    const schema = definition.inputSchema instanceof InputSchema
      ? definition.inputSchema : s.object(definition.inputSchema || {}).strict();
    this.operations[name] = { ...definition, ...operationMetadata(name), schema, handler };
  }
  list() {
    return Object.keys(this.operations).map(name => this.describe(name));
  }
  summaries() {
    return Object.entries(this.operations).map(([name, operation]) => ({ name, ...operationMetadata(name),
      title: operation.title, description: operation.description }));
  }
  describe(name) {
    const operation = this.operations[name];
    if (!this.#descriptions.has(name)) this.#descriptions.set(name, { name,
      ...operationMetadata(name), title: operation.title, description: operation.description,
      inputSchema: toJSONSchema(operation.schema) });
    return structuredClone(this.#descriptions.get(name));
  }
  validate(name, args = {}) {
    const operation = this.operations[name];
    if (!operation) throw Object.assign(new Error(`Unknown EPM operation '${name}'.`), { code: 'EPM_OPERATION_UNKNOWN' });
    const parsed = operation.schema.safeParse(args);
    if (!parsed.success) throw Object.assign(new Error('Invalid operation arguments.'), {
      code: 'EPM_ARGUMENT_INVALID', issues: parsed.error.issues.map(({ path, code }) => ({ path, code })) });
    return parsed.data;
  }
  async invoke(name, args = {}) {
    return this.prepare(name, args).execute();
  }
  prepare(name, args = {}) {
    const parsed = structuredClone(this.validate(name, args));
    const handler = this.operations[name].handler;
    return { args: parsed, execute: async () => {
      const result = await handler(parsed);
      if (result.error) {
        const detail = result.error;
        throw Object.assign(new Error(detail.message || 'EPM operation failed.'), {
          ...publicFailure(detail) });
      }
      return result.data;
    } };
  }
}
