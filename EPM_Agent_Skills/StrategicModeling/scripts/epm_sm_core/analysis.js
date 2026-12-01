import { readFileSync } from 'node:fs';
import { requireThat, finite, collection } from './contracts.js';
import { resolve } from './context.js';

const mapping = JSON.parse(readFileSync(new URL('../../references/objective-account-mapping.json', import.meta.url), 'utf8'));
const display = (value, factor) => finite(value) ? value / factor : null;
const delta = (a, b) => finite(a) && finite(b) ? b - a : null;
const percent = (change, base) => finite(change) && finite(base) && base !== 0 ? change / Math.abs(base) * 100 : null;
const sign = action => {
  const verb = String(action || '').trim().split(/\s/)[0].toLowerCase();
  return ['add', 'take', 'use', 'include'].includes(verb) ? 1 : ['subtract', 'less', 'deduct'].includes(verb) ? -1 : null;
};
export async function contextReport(c, args) {
  const properties = await c.properties();
  const result = { modelProperties: properties, scenarios: await c.catalog('scenario'), periods: await c.catalog('period') };
  if (args.account) {
    const account = await c.entity('account', args.account);
    result.resolvedAccount = { ...account, units: await c.scale(account) };
  }
  return result;
}
export async function objective(c, args) {
  const entries = mapping.entries || mapping.objectives || mapping;
  const query = args.objective.trim().toLowerCase();
  const exact = entries.filter(row => (row.objective || row.name || '').toLowerCase() === query);
  const matches = exact.length ? exact : entries.filter(row => (row.synonyms || []).some(name => name.toLowerCase() === query));
  requireThat(matches.length === 1, 'Objective must match one local mapping; clarify or extend the mapping.', 'SM_RESOLUTION_REQUIRED');
  const verified = [], unavailable = [];
  for (const name of [...new Set(matches[0].accounts)]) {
    try { const account = await c.entity('account', name); verified.push({ id: account.id, name: account.name }); }
    catch (error) { if (error.code !== 'SM_RESOLUTION_REQUIRED') throw error; unavailable.push(name); }
  }
  return { objective: matches[0].objective || matches[0].name, verifiedModelAccounts: verified,
    unavailableSeededCandidates: unavailable, liveBusinessConceptsUsed: false,
    mappingSource: 'Packaged objective-account-mapping.json; candidates are not automatic selections or proven optimal levers.' };
}
export async function trend(c, args) {
  const account = await c.entity('account', args.account);
  const scenario = (await c.entity('scenario', args.scenario)).name;
  const periods = await c.periods(args.periods), units = await c.scale(account);
  const raw = await c.values([account], [scenario], periods);
  const table = [];
  for (const [i, period] of periods.entries()) {
    const value = display(raw(account, scenario, period), units.factor);
    const previous = table.at(-1)?.value ?? null;
    const change = delta(previous, value);
    const consecutiveYear = i > 0 && /^\d{4}$/.test(period) && /^\d{4}$/.test(periods[i - 1]) && Number(period) === Number(periods[i - 1]) + 1;
    table.push({ period, value, previousSelectedPeriodChange: change, previousSelectedPeriodPercent: percent(change, previous),
      yearOverYearChange: consecutiveYear ? change : null, yearOverYearPercent: consecutiveYear ? percent(change, previous) : null });
  }
  return { account: account.name, scenario, units, table,
    chartReady: { category: periods, series: [{ name: account.name, values: table.map(row => row.value) }] },
    interpretation: 'Describe verified changes; missing values are not zero. Operational causes require audit or scenario evidence.' };
}
export async function compare(c, args) {
  const accounts = [];
  for (const name of args.accounts) accounts.push(await c.entity('account', name));
  const baseline = (await c.entity('scenario', args.baseline)).name;
  const comparison = (await c.entity('scenario', args.comparison)).name;
  requireThat(baseline !== comparison, 'Select two different scenarios.');
  const periods = await c.periods(args.periods), raw = await c.values(accounts, [baseline, comparison], periods);
  const table = [], series = [];
  for (const account of accounts) {
    const units = await c.scale(account);
    for (const period of periods) {
      const base = display(raw(account, baseline, period), units.factor), other = display(raw(account, comparison, period), units.factor);
      const variance = delta(base, other);
      table.push({ account: account.name, accountId: account.id, period, baseline: base, comparison: other,
        variance, variancePercent: percent(variance, base), units,
        comparability: base === null || other === null ? 'MISSING_VALUES' : units.dataType.toLowerCase() === 'currency' && !units.currency ? 'UNIT_METADATA_INCOMPLETE' : 'SAME_ACCOUNT_AND_UNITS' });
    }
    for (const scenario of [baseline, comparison]) series.push({ name: `${account.name} - ${scenario}`, units,
      values: periods.map(period => display(raw(account, scenario, period), units.factor)) });
  }
  return { baseline, comparison, table, chartReady: { category: periods, series },
    interpretation: 'Variance is comparison minus baseline. Percentage uses absolute baseline; zero baseline is undefined. Do not mix unlike units on one chart axis.' };
}
export async function audit(c, args) {
  const account = await c.entity('account', args.account), scenario = (await c.entity('scenario', args.scenario)).name;
  const [period] = await c.periods([args.period]), units = await c.scale(account);
  const raw = await c.values([account], [scenario], [period]);
  const source = await c.session.call('Model_getAuditTrail', { path: { ...c.path, account: account.id },
    query: { scenario, period, zeroSuppress: args.zeroSuppress ?? false } });
  requireThat(Array.isArray(source.steps), 'Audit response is missing calculation steps.', 'SM_RESPONSE_CONTRACT');
  const contributors = [];
  for (const step of source.steps) {
    const child = await c.entity('account', step.accountId);
    const childUnits = await c.scale(child);
    contributors.push({ ...step, account: child.name, rawValue: finite(step.value) ? step.value : null,
      value: display(step.value, childUnits.factor), units: childUnits, sign: sign(step.action) });
  }
  const fullyAdditive = contributors.every(row => row.sign !== null);
  return { account: account.name, accountId: account.id, scenario, period, units, value: display(raw(account, scenario, period), units.factor),
    calculationFormula: contributors.length ? contributors.map(row => `${row.action}: ${row.account}`).join('; ') : 'No calculation steps returned; do not infer a formula.',
    immediateContributors: contributors, sourceAuditTrail: source,
    plainEnglishExplanation: fullyAdditive && contributors.length
      ? `Strategic Modeling calculates ${account.name} using the listed signed contributions. Each value is displayed in its own account scale.`
      : 'Follow the returned calculation actions; these are not assumed to be an additive formula.' };
}
export async function goalSeek(c, args) {
  const target = await c.entity('account', args.targetAccount), source = await c.entity('account', args.sourceAccount);
  const scenario = (await c.entity('scenario', args.scenario)).name;
  const [targetPeriod] = await c.periods([args.targetPeriod]), [startPeriod] = await c.periods([args.startPeriod]), [endPeriod] = await c.periods([args.endPeriod]);
  const catalog = await c.catalog('period');
  requireThat(catalog.findIndex(p => p.name === startPeriod) <= catalog.findIndex(p => p.name === endPeriod), 'Goal Seek start period must precede end period.');
  const targetUnits = await c.scale(target), sourceUnits = await c.scale(source);
  const response = await c.session.call('Model_executeGoalSeek', { path: c.path, body: {
    targetAccount: target.id, sourceAccount: source.id, scenario, targetPeriod, startPeriod, endPeriod,
    targetValue: args.targetValue * targetUnits.factor, adjustmentMethod: args.adjustmentMethod || 'SamePercentage' } });
  requireThat(typeof response.converged === 'boolean'
    && (Array.isArray(response.adjustments) || (!response.converged && response.adjustments === undefined)),
    'Unrecognized Goal Seek response.', 'SM_RESPONSE_CONTRACT');
  // Goal Seek may return display names while the request uses verified account IDs.
  const accountCatalog = await c.catalog('account');
  for (const [field, account] of Object.entries({ targetAccount: target, sourceAccount: source })) {
    const returned = response[field];
    if (returned === undefined) continue;
    const ids = accountCatalog.filter(row => row.id === returned);
    const matches = ids.length ? ids : accountCatalog.filter(row => row.name === returned);
    requireThat(typeof returned === 'string' && matches.length === 1 && matches[0].id === account.id,
      `Goal Seek returned conflicting context for ${field}; expected the resolved account ID or its unique model name.`,
      'SM_RESPONSE_CONTRACT');
  }
  for (const [field, expected] of Object.entries({ scenario, targetPeriod })) {
    requireThat(response[field] === undefined || response[field] === expected,
      `Goal Seek returned conflicting context for ${field}.`, 'SM_RESPONSE_CONTRACT');
  }
  if (!response.converged) {
    return { targetAccount: target.name, targetAccountId: target.id, sourceAccount: source.name, sourceAccountId: source.id,
      scenario, targetPeriod, targetUnits, sourceUnits,
      target: { startingValue: display(response.targetAccountValueBefore, targetUnits.factor),
        requestedValue: args.targetValue, achievedValue: null },
      adjustments: [], converged: false, status: 'NOT_CONVERGED', writebackPerformed: false,
      message: 'SM Goal Seek did not converge; no validated adjustment is available. This does not establish that the target is infeasible.',
      sourceResult: response };
  }
  requireThat(finite(response.targetAccountValueBefore) && finite(response.targetAccountValueAfter)
    && response.adjustments.length > 0
    && response.adjustments.every(row => finite(row?.currentValue) && finite(row?.proposedValue)),
    'Converged Goal Seek response is missing finite values.', 'SM_RESPONSE_CONTRACT');
  const adjustments = response.adjustments.map(row => {
    const startingValue = display(row.currentValue, sourceUnits.factor), proposedValue = display(row.proposedValue, sourceUnits.factor);
    const requiredChange = delta(startingValue, proposedValue);
    return { period: row.period, startingValue, proposedValue, requiredChange, requiredChangePercent: percent(requiredChange, startingValue),
      rawStartingValue: row.currentValue, rawProposedValue: row.proposedValue };
  });
  return { targetAccount: target.name, targetAccountId: target.id, sourceAccount: source.name, sourceAccountId: source.id,
    scenario, targetPeriod, targetUnits, sourceUnits, target: { startingValue: display(response.targetAccountValueBefore, targetUnits.factor),
      requestedValue: args.targetValue, achievedValue: display(response.targetAccountValueAfter, targetUnits.factor) },
    adjustments, converged: response.converged, writebackPerformed: false,
    operatingTradeoff: `Assess whether changes to ${source.name} are operationally feasible; a mathematical solution alone does not establish business feasibility.`,
    sourceResult: response };
}
export async function dataSlice(c, args) {
  const accounts = [];
  for (const name of args.accounts) accounts.push(await c.entity('account', name));
  const scenario = (await c.entity('scenario', args.scenario)).name, periods = await c.periods(args.periods);
  const result = await c.session.call('Model_exportDataSlice', { path: c.path, body: { gridDefinition: {
    ignoreUnknownMembers: false, pov: { dimensions: ['Scenario'], members: [[scenario]] },
    columns: [{ dimensions: ['Time'], members: [periods] }], rows: [{ dimensions: ['Account'], members: [accounts.map(a => a.id)] }] } } });
  requireThat(Array.isArray(result.rows), 'Export response is missing rows.', 'SM_RESPONSE_CONTRACT');
  const table = [];
  const seen = new Set();
  for (const row of result.rows) {
    const account = accounts.find(a => a.id === row.headers?.[0]);
    requireThat(account && Array.isArray(row.data) && row.data.length === periods.length, 'Export grid does not match requested intersections.', 'SM_RESPONSE_CONTRACT');
    requireThat(!seen.has(account.id), 'Duplicate account row in export.', 'SM_RESPONSE_CONTRACT');
    seen.add(account.id);
    const units = await c.scale(account);
    row.data.forEach((value, index) => table.push({ account: account.name, period: periods[index], rawValue: value, value: display(value, units.factor), units }));
  }
  requireThat(accounts.every(account => seen.has(account.id)), 'Export is missing requested account rows.', 'SM_RESPONSE_CONTRACT');
  return { scenario, table, sourceResult: result };
}
export async function report(c, args) {
  const selected = resolve(await c.catalog('report'), args.report, 'Report');
  const result = await c.session.call('Model_getReportData', { path: { ...c.path, report: selected.name } });
  const periods = args.periods ? await c.periods(args.periods) : null;
  const scenarios = [];
  for (const scenario of args.scenarios || []) scenarios.push((await c.entity('scenario', scenario)).name);
  requireThat(Array.isArray(result.accounts), 'Report response is missing accounts.', 'SM_RESPONSE_CONTRACT');
  const table = [];
  for (const row of result.accounts) {
    const account = await c.entity('account', row.id), units = await c.scale(account);
    for (const scenario of row.scenarios || []) for (const [period, value] of Object.entries(scenario.periods || {})) {
      if ((!scenarios.length || scenarios.includes(scenario.scenario)) && (!periods || periods.includes(period)))
        table.push({ account: account.name, scenario: scenario.scenario, period, value: display(value, units.factor), units });
    }
  }
  return { report: selected, table, filtering: 'Requested scenario and period filters applied to report-defined results.' };
}
export async function drivers(c, args) {
  const target = await c.entity('account', args.account), scenario = (await c.entity('scenario', args.scenario)).name;
  const periods = await c.periods(args.periods), targetUnits = await c.scale(target);
  const raw = await c.values([target], [scenario], periods), results = [], boundaries = [];
  const maxDepth = args.maxDepth ?? 4, threshold = args.threshold ?? 5;
  requireThat(Number.isInteger(maxDepth) && maxDepth >= 1 && maxDepth <= 8 && finite(threshold) && threshold >= 0, 'Invalid driver bounds.');
  async function walk(account, period, multiplier, path, seen, depth, supplied) {
    const payload = supplied || await c.session.call('Model_getAuditTrail', { path: { ...c.path, account: account.id }, query: { scenario, period, zeroSuppress: true } });
    requireThat(Array.isArray(payload.steps), 'Audit response missing steps.', 'SM_RESPONSE_CONTRACT');
    const leaves = [];
    for (const step of payload.steps) {
      const actionSign = sign(step.action);
      if (actionSign === null) { boundaries.push({ path, action: step.action, reason: 'Non-additive action; contribution unavailable.' }); continue; }
      const child = await c.entity('account', step.accountId), units = await c.scale(child), nextPath = [...path, child.name];
      let nested = [], boundary = null;
      if (step.drillable) {
        if (seen.has(child.id)) boundary = 'Cycle';
        else if (depth + 1 >= maxDepth) boundary = 'Depth limit';
        else {
          const next = await c.session.call('Model_getAuditTrail', { path: { ...c.path, account: child.id }, query: { scenario, period, zeroSuppress: true } });
          requireThat(Array.isArray(next.steps), 'Audit response missing steps.', 'SM_RESPONSE_CONTRACT');
          if (next.steps.some(s => sign(s.action) === null)) boundary = 'Non-additive calculation';
          else nested = await walk(child, period, multiplier * actionSign, nextPath, new Set([...seen, child.id]), depth + 1, next);
        }
      }
      if (nested.length) leaves.push(...nested);
      else {
        const comparable = units.dataType.toLowerCase() === targetUnits.dataType.toLowerCase() && units.currency === targetUnits.currency;
        const contributionPercent = comparable && finite(step.value) && raw(target, scenario, period) !== null && raw(target, scenario, period) !== 0
          ? multiplier * actionSign * step.value / Math.abs(raw(target, scenario, period)) * 100 : null;
        leaves.push({ account: child.name, accountId: child.id, value: display(step.value, units.factor), units,
          contributionPercent, calculationPath: nextPath, boundary: boundary || (comparable ? null : 'Incompatible units') });
      }
    }
    return leaves;
  }
  for (const period of periods) {
    const leaves = await walk(target, period, 1, [target.name], new Set([target.id]), 0);
    results.push({ period, targetValue: display(raw(target, scenario, period), targetUnits.factor),
      significantDrivers: leaves.filter(row => row.contributionPercent !== null && Math.abs(row.contributionPercent) >= threshold)
        .sort((a, b) => Math.abs(b.contributionPercent) - Math.abs(a.contributionPercent)),
      unavailableContributions: leaves.filter(row => row.contributionPercent === null) });
  }
  return { account: target.name, scenario, units: targetUnits, results, boundaries,
    chartReady: results.map(result => ({ period: result.period, drivers: result.significantDrivers.map(row => ({ path: row.calculationPath, contributionPercent: row.contributionPercent })) })),
    interpretation: 'Signed calculation contributions are not causal sensitivities. Percentages may exceed 100% when components offset. Recursion boundaries are explicit.' };
}
export async function varianceDrivers(c, args) {
  requireThat(args.top === undefined || (Number.isInteger(args.top) && args.top > 0 && args.top <= 100), 'Top must be between 1 and 100.');
  const left = await drivers(c, { ...args, scenario: args.baseline, periods: [args.period], threshold: 0 });
  const right = await drivers(c, { ...args, scenario: args.comparison, periods: [args.period], threshold: 0 });
  const ids = [...new Set([...left.results, ...right.results].flatMap(r => [...r.significantDrivers, ...r.unavailableContributions]).map(row => row.accountId))];
  if (!ids.length) return { rankedContributors: [], boundaries: [...left.boundaries, ...right.boundaries], interpretation: 'No comparable additive contributors were resolved.' };
  const result = await compare(c, { accounts: ids, baseline: args.baseline, comparison: args.comparison, periods: [args.period] });
  return { ...result, rankedContributors: result.table.filter(row => finite(row.variancePercent)).sort((a, b) => Math.abs(b.variancePercent) - Math.abs(a.variancePercent)).slice(0, args.top ?? 10),
    boundaries: [...left.boundaries, ...right.boundaries], interpretation: 'Ranked by absolute percentage change in additive-path accounts, not causal attribution or optimal-lever selection.' };
}
