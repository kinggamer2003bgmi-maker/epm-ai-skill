// Project-owned validation for the finite set of operation input contracts.
const own = (value, key) => Object.prototype.hasOwnProperty.call(value, key);
const object = value => value !== null && typeof value === 'object' && !Array.isArray(value);
const put = (target, key, value) => {
  if (key !== '__proto__') target[key] = value;
};
const issue = (issues, path, code) => issues.push({ path: [...path], code });

export class InputSchema {
  constructor(definition) { this.definition = Object.freeze(definition); Object.freeze(this); }
  next(change) { return new InputSchema({ ...this.definition, ...change }); }
  optional() { return new InputSchema({ kind: 'optional', inner: this }); }
  nullable() { return new InputSchema({ kind: 'nullable', inner: this }); }
  default(value) { return new InputSchema({ kind: 'default', inner: this, value }); }
  min(value) { return this.check({ kind: 'min', value }); }
  max(value) { return this.check({ kind: 'max', value }); }
  int() { return this.next({ integer: true }); }
  regex(pattern) { return this.check({ kind: 'regex', pattern }); }
  trim() { return this.check({ kind: 'trim' }); }
  strict() { return this.next({ mode: 'strict' }); }
  passthrough() { return this.next({ mode: 'passthrough' }); }
  describe(description) { return this.next({ description }); }
  check(check) { return this.next({ checks: [...(this.definition.checks || []), check] }); }
  refine(predicate) { return this.check({ kind: 'refine', predicate }); }
  superRefine(callback) { return this.check({ kind: 'refine', callback }); }
  safeParse(value) {
    const issues = [];
    const parsed = read(this, value, [], issues);
    return issues.length ? { success: false, error: { issues } } : { success: true, data: parsed.value };
  }
  parse(value) {
    const result = this.safeParse(value);
    if (result.success) return result.data;
    throw Object.assign(new Error('Invalid input.'), { issues: result.error.issues });
  }
}

function read(schema, value, path, issues) {
  const def = schema.definition;
  let aborted = false;
  const invalid = code => { issue(issues, path, code); aborted = true; };
  switch (def.kind) {
    case 'optional':
      if (value === undefined && def.inner.definition.kind !== 'default') break;
      return read(def.inner, value, path, issues);
    case 'nullable':
      if (value === null) break;
      return read(def.inner, value, path, issues);
    case 'default':
      if (value === undefined) value = structuredClone(def.value);
      else return read(def.inner, value, path, issues);
      break;
    case 'unknown': break;
    case 'string': if (typeof value !== 'string') invalid('invalid_type'); break;
    case 'boolean': if (typeof value !== 'boolean') invalid('invalid_type'); break;
    case 'number':
      if (typeof value !== 'number' || !Number.isFinite(value) || (def.integer && !Number.isInteger(value))) invalid('invalid_type');
      else if (def.integer && Math.abs(value) > Number.MAX_SAFE_INTEGER) issue(issues, path, value < 0 ? 'too_small' : 'too_big');
      break;
    case 'enum': if (!def.values.includes(value)) invalid('invalid_value'); break;
    case 'literal': if (value !== def.value) invalid('invalid_value'); break;
    case 'array':
      if (!Array.isArray(value)) invalid('invalid_type');
      else value = Array.from(value, (entry, index) => {
        path.push(index);
        const parsed = read(def.item, entry, path, issues);
        path.pop();
        aborted ||= parsed.aborted;
        return parsed.value;
      });
      break;
    case 'object':
      if (!object(value)) invalid('invalid_type');
      else {
        const result = {};
        for (const [key, child] of def.entries) {
          const present = own(value, key);
          if ((!present || value[key] === undefined) && child.definition.kind === 'optional'
            && child.definition.inner.definition.kind !== 'default') {
            if (present) put(result, key, undefined);
            continue;
          }
          path.push(key);
          const parsed = read(child, present ? value[key] : undefined, path, issues);
          path.pop();
          aborted ||= parsed.aborted;
          if (present || parsed.value !== undefined) put(result, key, parsed.value);
        }
        if (def.mode !== 'strip') {
          let extra = false;
          for (const key in value) if (own(value, key) && !own(def.shape, key)) {
            extra = true;
            if (def.mode === 'passthrough') put(result, key, value[key]);
          }
          if (def.mode === 'strict' && extra) { issue(issues, path, 'unrecognized_keys'); aborted = true; }
        }
        value = result;
      }
      break;
    case 'record':
      if (!object(value)) invalid('invalid_type');
      else {
        const result = {};
        for (const key of Object.keys(value)) {
          const keyIssues = [];
          read(def.key, key, [], keyIssues);
          if (keyIssues.length) { issue(issues, [...path, key], 'invalid_key'); aborted = true; continue; }
          path.push(key);
          const parsed = read(def.item, value[key], path, issues);
          path.pop();
          aborted ||= parsed.aborted;
          put(result, key, parsed.value);
        }
        value = result;
      }
      break;
    case 'union': {
      const results = [];
      let success;
      for (const option of def.options) {
        const local = [];
        const result = { parsed: read(option, value, path, local), issues: local };
        if (!local.length) { success = result; break; }
        results.push(result);
      }
      if (success) value = success.parsed.value;
      else {
        const continuable = results.filter(result => !result.parsed.aborted);
        if (continuable.length === 1) { issues.push(...continuable[0].issues); value = continuable[0].parsed.value; }
        else invalid('invalid_union');
      }
      break;
    }
    case 'discriminatedUnion': {
      if (!object(value)) { invalid('invalid_type'); break; }
      const selected = own(value, def.key) && def.options.find(option => option.definition.shape[def.key].definition.value === value[def.key]);
      if (!selected) { issue(issues, [...path, def.key], 'invalid_union'); aborted = true; }
      else return read(selected, value, path, issues);
      break;
    }
    default: throw new Error('Unsupported input contract.');
  }
  for (const check of def.checks || []) {
    if (check.kind === 'trim' && typeof value === 'string') value = value.trim();
    if (check.kind === 'min' || check.kind === 'max') {
      const measured = def.kind === 'number' ? (typeof value === 'number' && Number.isFinite(value) ? value : undefined) : value?.length;
      if (check.kind === 'min' ? measured < check.value : measured > check.value) issue(issues, path, check.kind === 'min' ? 'too_small' : 'too_big');
    }
    if (check.kind === 'regex' && typeof value === 'string') {
      check.pattern.lastIndex = 0;
      if (!check.pattern.test(value)) issue(issues, path, 'invalid_format');
    }
    if (check.kind === 'refine' && !aborted) {
      if (check.predicate && !check.predicate(value)) issue(issues, path, 'custom');
      if (check.callback) check.callback(value, { addIssue: detail => issue(issues, [...path, ...(detail.path || [])], detail.code || 'custom') });
    }
  }
  return { value, aborted };
}

const optionalOutput = schema => schema.definition.kind === 'optional'
  || (schema.definition.kind === 'nullable' && optionalOutput(schema.definition.inner));
function json(schema) {
  const def = schema.definition;
  let result;
  switch (def.kind) {
    case 'optional': result = json(def.inner); break;
    case 'default': result = { default: structuredClone(def.value), ...json(def.inner) }; break;
    case 'nullable': result = { anyOf: [json(def.inner), { type: 'null' }] }; break;
    case 'unknown': result = {}; break;
    case 'string': result = { type: 'string' }; break;
    case 'boolean': result = { type: 'boolean' }; break;
    case 'number': result = def.integer ? { type: 'integer', minimum: -Number.MAX_SAFE_INTEGER, maximum: Number.MAX_SAFE_INTEGER } : { type: 'number' }; break;
    case 'enum': result = { type: 'string', enum: [...def.values] }; break;
    case 'literal': result = { type: typeof def.value, const: def.value }; break;
    case 'array': result = { type: 'array', items: json(def.item) }; break;
    case 'record': result = { type: 'object', propertyNames: json(def.key), additionalProperties: json(def.item) }; break;
    case 'object': {
      const properties = {};
      for (const [key, child] of Object.entries(def.shape)) put(properties, key, json(child));
      const required = Object.keys(def.shape).filter(key => !optionalOutput(def.shape[key]));
      result = { type: 'object', properties, ...(required.length ? { required } : {}), additionalProperties: def.mode === 'passthrough' ? {} : false };
      break;
    }
    case 'union': result = { anyOf: def.options.map(json) }; break;
    case 'discriminatedUnion': result = { oneOf: def.options.map(json) }; break;
    default: throw new Error('Unsupported input contract.');
  }
  for (const check of def.checks || []) {
    if (check.kind === 'min') result[def.kind === 'string' ? 'minLength' : def.kind === 'array' ? 'minItems' : 'minimum'] = check.value;
    if (check.kind === 'max') result[def.kind === 'string' ? 'maxLength' : def.kind === 'array' ? 'maxItems' : 'maximum'] = check.value;
    if (check.kind === 'regex') result.pattern = check.pattern.source;
  }
  if (def.description !== undefined) result.description = def.description;
  return result;
}

export const s = Object.freeze({
  string: () => new InputSchema({ kind: 'string' }),
  number: () => new InputSchema({ kind: 'number' }),
  boolean: () => new InputSchema({ kind: 'boolean' }),
  unknown: () => new InputSchema({ kind: 'unknown' }),
  literal: value => new InputSchema({ kind: 'literal', value }),
  enum: values => new InputSchema({ kind: 'enum', values: Object.freeze([...values]) }),
  array: item => new InputSchema({ kind: 'array', item }),
  object: shape => new InputSchema({ kind: 'object', shape: Object.freeze({ ...shape }),
    entries: Object.freeze(Object.entries(shape).map(entry => Object.freeze(entry))), mode: 'strip' }),
  record: (key, item) => new InputSchema({ kind: 'record', key, item }),
  union: options => new InputSchema({ kind: 'union', options: Object.freeze([...options]) }),
  discriminatedUnion: (key, options) => new InputSchema({ kind: 'discriminatedUnion', key, options: Object.freeze([...options]) })
});

export const toJSONSchema = schema => ({ $schema: 'https://json-schema.org/draft/2020-12/schema', ...json(schema) });
