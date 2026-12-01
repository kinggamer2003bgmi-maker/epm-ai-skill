// Compare only returned evidence. Label equality alone cannot establish canonical identity.
export function assessFormContext(grid, expectedContext, displayMemberAs) {
  if (!expectedContext) return undefined;
  const info = grid.gridInfo || {};
  const dimensions = [...(info.povDimNames || []), ...(info.pageDimNames || [])];
  const canonical = value => value && typeof value === 'object'
    ? [value.memberName, value.name].find(name => typeof name === 'string' && name.length > 0) : undefined;
  const label = value => typeof value === 'string' ? value : canonical(value);
  const checks = Object.entries(expectedContext).map(([dimension, expected]) => {
    const positions = dimensions.flatMap((name, index) => name === dimension ? [index] : []);
    if (positions.length !== 1 || !Array.isArray(grid.pov) || dimensions.length !== grid.pov.length) {
      return { dimension, expected, status: 'UNVERIFIED', reason: 'NO_UNIQUE_POV_EVIDENCE' };
    }
    const returned = grid.pov[positions[0]], actual = label(returned);
    const canonicalKnown = Boolean(canonical(returned)) || displayMemberAs === 'Member Name' && typeof actual === 'string';
    const status = !canonicalKnown ? 'UNVERIFIED' : actual === expected ? 'MATCHED' : 'MISMATCH';
    return { dimension, expected, ...(actual ? { returned: actual } : {}), status,
      ...(status === 'UNVERIFIED' ? { reason: 'DISPLAY_LABEL_NOT_CANONICAL', labelMatchesExpected: actual === expected } : {}) };
  });
  return { status: checks.some(check => check.status === 'MISMATCH') ? 'MISMATCH'
    : checks.every(check => check.status === 'MATCHED') ? 'MATCHED' : 'UNVERIFIED', checks,
    scope: 'POV_AND_PAGE_ONLY', automaticRetry: false };
}

export function validateFormSelections({ filterMembers, overrideMembers }) {
  if (filterMembers?.some(member => overrideMembers?.includes(member))) {
    throw Object.assign(new Error('Conflicting Form selections.'), { code: 'EPM_FORM_SELECTION_CONFLICT' });
  }
}
