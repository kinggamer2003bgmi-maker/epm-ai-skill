const plain = value => value !== null && typeof value === 'object' && !Array.isArray(value);
const error = message => Object.assign(new Error(message), { code: 'EPM_EXPORT_BOUNDS' });
const flags = ['suppressMissingBlocks', 'suppressMissingRows', 'suppressMissingColumns', 'suppressMissingRowsNative',
  'suppressMissingSuppressesZero', 'suppressInvalidScenarioTps', 'suppressInvalidColumns', 'suppressInvalidRows',
  'predictionSupportForDynCalcMbrs', 'autoCorrectSegments'];
const strings = value => Array.isArray(value) && value.length > 0 && value.every(item => typeof item === 'string' && item.trim());
const literal = value => {
  if (typeof value !== 'string' || !value.trim() || /[\x00-\x1f@&(){}\[\];,:*?"']/.test(value)) {
    throw error('Ad hoc exports require explicit literal member names, not expressions, variables, ranges or wildcards. Resolve selections first or use a saved Form.');
  }
};
const keys = (value, allowed) => { if (Object.keys(value).some(key => !allowed.includes(key))) throw error('Unsupported export request field.'); };

export function validateExportDataRequest(gridRequest, { maxRows = 50, maxColumns = 50 } = {}) {
  if (!plain(gridRequest) || !plain(gridRequest.gridDefinition)) throw error('gridRequest.gridDefinition is required.');
  if (gridRequest.formatPercentageAsPercent !== undefined) throw error('Use the deployed field formatPercetageAsPercent.');
  keys(gridRequest, ['gridDefinition', 'exportPlanningData', 'formatPercetageAsPercent']);
  for (const key of ['exportPlanningData', 'formatPercetageAsPercent']) {
    if (gridRequest[key] !== undefined && typeof gridRequest[key] !== 'boolean') throw error(`${key} must be boolean.`);
  }
  if (![maxRows, maxColumns].every(value => Number.isInteger(value) && value >= 1 && value <= 5000)) throw error('Export bounds must be 1-5000.');
  const definition = gridRequest.gridDefinition;
  keys(definition, ['povAxisDefinition', 'rowAxisDefinition', 'columnAxisDefinition', ...flags]);
  for (const key of flags) if (definition[key] !== undefined && typeof definition[key] !== 'boolean') throw error(`${key} must be boolean.`);
  if (definition.autoCorrectSegments === true) throw error('Bounded exports cannot use autoCorrectSegments:true. Supply complete explicit axes.');
  const seen = new Set();
  const axis = (name, segmented) => {
    const value = definition[name];
    if (!value && !segmented) return 1;
    if (!plain(value) || !strings(value.dimensions)) throw error(`${name}.dimensions must be nonempty.`);
    keys(value, ['dimensions', segmented ? 'segments' : 'members']);
    for (const dimension of value.dimensions) {
      const identity = dimension.trim().toLowerCase();
      if (seen.has(identity)) throw error('Dimensions must be unique within and across axes.');
      seen.add(identity);
    }
    if (!segmented) {
      if (!strings(value.members) || value.members.length !== value.dimensions.length) throw error(`${name}.members must be a flat string array aligned to dimensions.`);
      value.members.forEach(literal); return 1;
    }
    if (!Array.isArray(value.segments) || !value.segments.length) throw error(`${name}.segments must be nonempty.`);
    return value.segments.reduce((total, segment, index) => {
      if (!Array.isArray(segment) || segment.length !== value.dimensions.length || !segment.every(strings)) {
        throw error(`${name}.segments[${index}] must be a nonempty member-list matrix aligned to dimensions.`);
      }
      let product = 1;
      for (const members of segment) {
        members.forEach(literal); product *= members.length;
        if (!Number.isSafeInteger(product) || product > 5000) throw error('Axis Cartesian product exceeds 5000.');
      }
      return total + product;
    }, 0);
  };
  axis('povAxisDefinition', false);
  const rows = axis('rowAxisDefinition', true), columns = axis('columnAxisDefinition', true);
  if (rows > maxRows || columns > maxColumns || rows * columns > 250000) throw error('Explicit axis selections exceed requested bounds or the 250000-cell hard limit.');
  return { rows, columns, cells: rows * columns, mode: 'EXPLICIT_REQUEST_SCOPE', serverLimitParameter: false };
}
