const plain = value => value !== null && typeof value === 'object' && !Array.isArray(value);
const axes = ['povAxisDefinition', 'pageAxisDefinition', 'rowAxisDefinition', 'columnAxisDefinition'];

export const formGrid = body => (plain(body?.formDefinition) ? body.formDefinition : body)?.gridDefinition;
const dimensions = grid => axes.flatMap(name => grid[name]?.dimensions || []).sort();

export function completeFormGrid(before, proposed) {
  if (!plain(before) || !plain(proposed)) return false;
  if (axes.some(name => Object.hasOwn(before, name) && !Object.hasOwn(proposed, name))) return false;
  const selected = dimensions(proposed);
  return selected.length === new Set(selected).size
    && JSON.stringify(selected) === JSON.stringify(dimensions(before));
}

export function formGridReadBack(expected, actual) {
  if (!plain(actual)) return false;
  return axes.every(name => {
    if (!Object.hasOwn(expected, name)) return !Object.hasOwn(actual, name);
    const wanted = expected[name], observed = actual[name];
    if (!plain(wanted) || !plain(observed)
      || JSON.stringify(wanted.dimensions || []) !== JSON.stringify(observed.dimensions || [])) return false;
    return ['members', 'segments'].every(field => !Object.hasOwn(wanted, field)
      || JSON.stringify(wanted[field]) === JSON.stringify(observed[field]));
  });
}
