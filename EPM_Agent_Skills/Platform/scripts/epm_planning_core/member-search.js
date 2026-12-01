const required = (value, label) => {
  if (typeof value !== 'string' || !value.trim()) throw new Error(`${label} must be a non-empty string.`);
  return value.trim();
};
const strings = (value, label, maximum, allowed) => {
  if (!Array.isArray(value) || !value.length || value.length > maximum) throw new Error(`${label} requires 1-${maximum} values.`);
  const values = value.map(item => required(item, label));
  if (values.some(item => item.length > 80 || (allowed && !allowed.includes(item))) || new Set(values).size !== values.length) throw new Error(`Invalid or duplicate ${label}.`);
  return values;
};
const integer = (value, label, fallback, min, max) => {
  const result = value ?? fallback;
  if (!Number.isSafeInteger(result) || result < min || result > max) throw new Error(`${label} must be ${min}-${max}.`);
  return result;
};

export function memberSearchPayload(input) {
  if (input.q !== undefined || input.memberSelectionString !== undefined) throw new Error('Search accepts literal text, not q or member-selection expressions.');
  if (input.planType !== undefined || input.cube !== undefined) throw new Error('Use planTypes explicitly; omit it for application-level search.');
  const text = required(input.text, 'text');
  if (text.length > 80) throw new Error('text must be at most 80 characters.');
  if (input.excludeExpensivePropertiesByDefault !== undefined && typeof input.excludeExpensivePropertiesByDefault !== 'boolean') throw new Error('excludeExpensivePropertiesByDefault must be boolean.');
  const fields = input.fields === undefined ? ['id', 'name', 'dimName', 'uniqueName', 'path', 'parentName', 'usedIn', 'alias'] : strings(input.fields, 'fields', 100);
  return {
    text, dimensions: strings(input.dimensions, 'dimensions', 10),
    ...(input.planTypes !== undefined ? { planTypes: strings(input.planTypes, 'planTypes', 10) } : {}),
    matchModes: strings(input.matchModes ?? ['EXACT', 'CONTAINS'], 'matchModes', 2, ['EXACT', 'CONTAINS']),
    searchFields: strings(input.searchFields ?? ['NAME', 'ALIAS'], 'searchFields', 2, ['NAME', 'ALIAS']),
    ...(input.aliasTableNames !== undefined ? { aliasTableNames: strings(input.aliasTableNames, 'aliasTableNames', 10) } : {}),
    fields: strings([...new Set([...fields, 'id', 'name', 'dimName'])], 'fields', 100),
    excludeExpensivePropertiesByDefault: input.excludeExpensivePropertiesByDefault ?? true,
    offset: integer(input.offset, 'offset', 0, 0, 2147483647),
    limit: integer(input.limit, 'limit', 25, 1, 1000)
  };
}

export function assessMemberSearch(body, request) {
  if (!Array.isArray(body?.items)) throw new Error('Search response omitted items.');
  const seen = new Set();
  for (const item of body.items) {
    const key = `${required(item.dimName, 'dimension')}\u0000${required(item.id, 'id')}`;
    required(item.name, 'name');
    if (seen.has(key) || !request.dimensions.includes(item.dimName)) throw new Error('Duplicate or out-of-scope search candidate.');
    seen.add(key);
    if (!Array.isArray(item.matchEvidence) || !item.matchEvidence.length) throw new Error('Search omitted matchEvidence.');
    for (const evidence of item.matchEvidence) {
      const value = required(evidence.value, 'matching value').toLowerCase();
      const text = request.text.toLowerCase();
      if (!request.matchModes.includes(evidence.mode) || !request.searchFields.includes(evidence.field)
          || (evidence.mode === 'EXACT' ? value !== text : !value.includes(text))) throw new Error('Inconsistent search match evidence.');
      if (evidence.field === 'ALIAS' && (!evidence.aliasTableName || (request.aliasTableNames && !request.aliasTableNames.includes(evidence.aliasTableName)))) throw new Error('Unresolved alias-table evidence.');
    }
  }
  const { totalResults, hasMore, items } = body;
  const pagingConsistent = Number.isSafeInteger(totalResults) && totalResults >= 0 && typeof hasMore === 'boolean'
    && items.length === Math.min(request.limit, Math.max(0, totalResults - request.offset))
    && hasMore === (request.offset + items.length < totalResults);
  const complete = pagingConsistent && request.offset === 0 && !hasMore;
  const unique = complete && items.length === 1 && items[0].matchEvidence.some(value => value.mode === 'EXACT');
  return { status: !complete ? 'INCOMPLETE' : !items.length ? 'NO_MATCH' : unique ? 'UNIQUE' : items.length > 1 ? 'AMBIGUOUS' : 'CANDIDATE',
    allCandidatesIncluded: complete, uniquenessEstablished: unique, pagingConsistent };
}
