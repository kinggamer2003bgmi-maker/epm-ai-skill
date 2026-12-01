import { createHash, randomUUID } from 'node:crypto';
import { requireThat, finite, identifier } from './contracts.js';
import { goalSeek, compare } from './analysis.js';

function stable(value) {
  return Array.isArray(value) ? value.map(stable) : value && typeof value === 'object'
    ? Object.fromEntries(Object.keys(value).sort().map(key => [key, stable(value[key])])) : value;
}
export const digest = value => createHash('sha256').update(JSON.stringify(stable(value))).digest('hex');
export const close = (actual, expected) => finite(actual) && finite(expected) && Math.abs(actual - expected) <= Math.max(0.001, Math.abs(expected) * 1e-9);
export function buildImportRequest(plan) {
  const periods = [...new Set(plan.adjustments.map(row => row.period))].sort(), byAccount = new Map();
  for (const row of plan.adjustments) {
    requireThat(finite(row.proposedRawValue), 'Import values must be finite.');
    if (!byAccount.has(row.accountId)) byAccount.set(row.accountId, Array(periods.length).fill('#missing'));
    const data = byAccount.get(row.accountId), index = periods.indexOf(row.period);
    requireThat(data[index] === '#missing', 'Duplicate import intersection.');
    data[index] = row.proposedRawValue;
  }
  return { writeToInput: false, missingValueOption: 'IGNORE', valuePreservationOption: 'INPUT_VALUES',
    dataGrid: { pov: [plan.scenarioName], columns: [periods],
      rows: [...byAccount].map(([id, data]) => ({ headers: [id], data })) } };
}
export async function proposeCreate(c, args) {
  requireThat(args.inheritanceMethod === undefined || args.inheritanceMethod === 'INHERITS', 'Only inherited scenarios are supported.');
  requireThat(args.useActuals === undefined || args.useActuals === 'NEVER', 'This workflow requires useActuals NEVER.');
  const parent = (await c.entity('scenario', args.parentScenario)).name;
  const scenarioName = identifier(args.scenarioName);
  requireThat(Array.isArray(args.accounts) && args.accounts.length > 0 && args.accounts.length <= 100,
    'Select one to 100 explicit accounts.');
  const accounts = [];
  for (const name of args.accounts) {
    const account = await c.entity('account', name);
    accounts.push({ id: account.id, name: account.name });
  }
  requireThat(new Set(accounts.map(account => account.id)).size === accounts.length, 'Accounts must be distinct.');
  const existing = await c.catalog('scenario');
  requireThat(!existing.some(row => row.name.toLowerCase() === scenarioName.toLowerCase()),
    'A proposed scenario already exists; choose a new name.');
  const proposal = { proposalId: randomUUID(), createdAt: Date.now(), expiresAt: Date.now() + 15 * 60 * 1000,
    context: { origin: c.session.origin, identity: c.session.identity, application: c.application, model: c.modelName },
    scenarioPlans: [{ kind: 'create-only', scenarioName, parentScenario: parent,
      inheritanceMethod: 'INHERITS', useActuals: 'NEVER', accounts,
      ...(args.description === undefined ? {} : { description: args.description }) }],
    status: 'AWAITING_APPROVAL', writebackPerformed: false,
    caveat: 'This creates a scenario with the selected account list. It does not import values or calculate the model.' };
  return { ...proposal, digest: digest(proposal) };
}
export async function propose(c, args, eps = false) {
  const parent = (await c.entity('scenario', args.parentScenario)).name;
  const [period] = await c.periods([args.period]), target = await c.entity('account', args.targetAccount);
  const units = await c.scale(target), baseline = await c.values([target], [parent], [period]);
  const startingRawValue = baseline(target, parent, period);
  requireThat(finite(startingRawValue), 'Target starting value is unavailable.');
  requireThat((args.targetValue === undefined) !== (args.improvementPercent === undefined), 'Supply targetValue OR improvementPercent.');
  if (args.improvementPercent !== undefined) requireThat(finite(args.improvementPercent) && args.improvementPercent > 0 && startingRawValue !== 0,
    'A positive percentage and nonzero baseline are required.');
  const requested = args.targetValue ?? (startingRawValue + Math.abs(startingRawValue) * args.improvementPercent / 100) / units.factor;
  requireThat(finite(requested), 'A finite target value is required.');
  const levers = eps ? [args.revenueAccount, args.expenseAccount] : args.levers;
  requireThat(Array.isArray(levers) && levers.length > 0 && levers.length <= 4, 'Select one to four explicit source accounts.');
  const goals = [];
  const solverTarget = requested + (args.strictlyGreater ? Math.max(Math.abs(requested) * 1e-6, 0.001) : 0);
  for (const lever of levers) goals.push(await goalSeek(c, { scenario: parent, targetAccount: target.id, sourceAccount: lever,
    targetPeriod: period, startPeriod: period, endPeriod: period, targetValue: solverTarget }));
  requireThat(new Set(goals.map(goal => goal.sourceAccountId)).size === goals.length && !goals.some(g => g.sourceAccountId === target.id),
    'Source accounts must be distinct from one another and the target.');
  const consistent = g => g.converged && g.adjustments.length === 1 && g.adjustments[0].period === period
    && finite(g.adjustments[0].rawStartingValue) && finite(g.adjustments[0].rawProposedValue)
    && close(g.sourceResult.targetAccountValueBefore, startingRawValue);
  requireThat(goals.filter(g => g.converged).every(consistent), 'Goal Seek did not yield consistent, finite single-period solutions.');
  // Partial EPS results are informational: never retain an executable proposal.
  if (eps && goals.some(g => !g.converged)) {
    return { status: goals.some(g => g.converged) ? 'PARTIAL_PREVIEW' : 'NOT_CONVERGED',
      readyForApproval: false, scenarioPlans: [], writebackPerformed: false,
      parentScenario: parent, period,
      target: { account: target.name, startingValue: startingRawValue / units.factor, requestedValue: requested, units },
      alternatives: goals.map((preview, index) => ({
        alternative: index === 0 ? 'Revenue-led' : 'Expense-led',
        status: preview.converged ? 'PREVIEW_READY' : 'NOT_CONVERGED',
        expectedValue: preview.converged ? preview.target.achievedValue : null,
        preview,
      })).concat([{ alternative: 'Balanced', status: 'UNAVAILABLE', expectedValue: null,
        reason: 'Both single-lever solutions are required to form the balanced proposal; no combined outcome is verified.' }]),
      nextStep: 'Review the unsuccessful lever with the user. Regenerate an exact proposal before any approval or execution.',
      operatingTradeoffs: levers.map(account => `Assess feasibility, service, capacity and growth consequences of changing ${account}.`),
      monteCarlo: { status: 'UNAVAILABLE', reason: 'No supported SM Monte Carlo operation is packaged.' } };
  }
  requireThat(goals.every(consistent), 'Goal Seek did not yield consistent, finite single-period solutions.');
  const comparisonPeriods = await c.periods(args.comparisonPeriods || [period]);
  const adjustment = (goal, weight) => ({ accountId: goal.sourceAccountId, account: goal.sourceAccount, period,
    currentRawValue: goal.adjustments[0].rawStartingValue,
    proposedRawValue: goal.adjustments[0].rawStartingValue + (goal.adjustments[0].rawProposedValue - goal.adjustments[0].rawStartingValue) * weight,
    units: goal.sourceUnits, weightOfSingleLeverSolution: weight });
  const makePlan = (scenarioName, adjustments) => ({ scenarioName: identifier(scenarioName), parentScenario: parent,
    inheritanceMethod: 'INHERITS', useActuals: 'NEVER', adjustments, comparisonPeriods,
    goal: { accountId: target.id, account: target.name, period, startingRawValue, targetRawValue: requested * units.factor,
      units, operator: args.strictlyGreater ? '>' : '>=' } });
  let plans;
  if (eps) {
    identifier(args.prefix);
    plans = [makePlan(args.prefix + '_Revenue_Growth', [adjustment(goals[0], 1)]),
      makePlan(args.prefix + '_Expense_Reduction', [adjustment(goals[1], 1)]),
      makePlan(args.prefix + '_Balanced', goals.map(goal => adjustment(goal, 0.5)))];
  } else plans = [makePlan(args.scenarioName, goals.map(goal => adjustment(goal, 1 / goals.length)))];
  const existing = new Set((await c.catalog('scenario')).map(row => row.name.toLowerCase()));
  requireThat(plans.every(plan => !existing.has(plan.scenarioName.toLowerCase())), 'A proposed scenario already exists; choose a new name.');
  const proposal = { proposalId: randomUUID(), createdAt: Date.now(), expiresAt: Date.now() + 15 * 60 * 1000,
    context: { origin: c.session.origin, identity: c.session.identity, application: c.application, model: c.modelName },
    scenarioPlans: plans, status: 'AWAITING_APPROVAL',
    caveat: 'Weighted combinations of single-lever solutions are proposals, not verified combined outcomes. Approve before creation; calculate and read back before claiming target attainment.',
    operatingTradeoffs: levers.map(account => `Assess feasibility, service, capacity and growth consequences of changing ${account}.`),
    writebackPerformed: false,
    ...(eps ? { monteCarlo: { status: 'UNAVAILABLE', reason: 'No supported SM Monte Carlo operation is packaged.' } } : {}) };
  return { ...proposal, digest: digest(proposal) };
}
export async function execute(c, proposal, { confirmedDigest, consumed, signal }) {
  requireThat(proposal.status === 'AWAITING_APPROVAL' && Array.isArray(proposal.scenarioPlans)
    && proposal.scenarioPlans.length > 0, 'A complete reviewed proposal is required for execution.', 'SM_APPROVAL_REQUIRED');
  const { digest: hash, ...content } = proposal;
  requireThat(hash === digest(content), 'Proposal integrity check failed.', 'SM_APPROVAL_REQUIRED');
  requireThat(confirmedDigest === hash, 'Confirm the exact displayed proposal before execution.', 'SM_APPROVAL_REQUIRED');
  requireThat(proposal.context.origin === c.session.origin && proposal.context.identity === c.session.identity
    && proposal.context.application === c.application && proposal.context.model === c.modelName, 'Proposal target or acting identity changed.', 'SM_APPROVAL_REQUIRED');
  requireThat(Date.now() < proposal.expiresAt && !consumed.has(proposal.proposalId), 'Proposal expired or was already attempted.', 'SM_APPROVAL_REQUIRED');
  async function verifyFresh() {
    const existing = await c.session.all('Model_getScenarios', { path: c.path });
    for (const plan of proposal.scenarioPlans) {
      requireThat(!existing.some(s => s.name.toLowerCase() === plan.scenarioName.toLowerCase()), 'Scenario already exists; refusing overwrite.');
      requireThat(existing.some(s => s.name === plan.parentScenario), 'Parent scenario is no longer available.', 'SM_STALE_PROPOSAL');
      if (plan.kind === 'create-only') {
        for (const account of plan.accounts) {
          const current = await c.session.call('Model_getAccountDetail', {
            path: { ...c.path, account: account.id }, query: { fields: 'id,name' } });
          requireThat((current.id === undefined || current.id === account.id) && current.name === account.name,
            'Selected account changed; regenerate proposal.', 'SM_STALE_PROPOSAL');
        }
        continue;
      }
      const accounts = [];
      for (const id of [...new Set([...plan.adjustments.map(a => a.accountId), plan.goal.accountId])]) accounts.push(await c.entity('account', id));
      const read = await c.values(accounts, [plan.parentScenario], [...new Set([...plan.adjustments.map(a => a.period), plan.goal.period])]);
      for (const a of plan.adjustments) requireThat(close(read({ id: a.accountId }, plan.parentScenario, a.period), a.currentRawValue), 'Parent inputs changed; regenerate proposal.', 'SM_STALE_PROPOSAL');
      requireThat(close(read({ id: plan.goal.accountId }, plan.parentScenario, plan.goal.period), plan.goal.startingRawValue), 'Parent target changed; regenerate proposal.', 'SM_STALE_PROPOSAL');
    }
  }
  signal?.throwIfAborted();
  await verifyFresh();
  requireThat(!consumed.has(proposal.proposalId) && Date.now() < proposal.expiresAt, 'Proposal already attempted or expired.', 'SM_APPROVAL_REQUIRED');
  consumed.add(proposal.proposalId);
  const operations = [];
  for (const plan of proposal.scenarioPlans) {
    const operation = { scenario: plan.scenarioName, status: 'IN_PROGRESS', completedStages: [], mutationAttempted: false };
    operations.push(operation);
    let stage = 'create';
    try {
      requireThat(Date.now() < proposal.expiresAt, 'Proposal expired before the next scenario.', 'SM_APPROVAL_REQUIRED');
      signal?.throwIfAborted();
      operation.mutationAttempted = true;
      operation.create = await c.session.call('Model_createScenario', { path: c.path, body: {
        name: plan.scenarioName, parentScenario: plan.parentScenario, inheritanceMethod: 'INHERITS', useActuals: 'NEVER',
        accounts: plan.kind === 'create-only' ? plan.accounts.map(account => account.id)
          : [...new Set(plan.adjustments.map(row => row.accountId))],
        ...(plan.description === undefined ? {} : { description: plan.description }) } }, true);
      requireThat(operation.create.name === plan.scenarioName, 'Created scenario response does not match the approved name.', 'SM_RESPONSE_CONTRACT');
      operation.completedStages.push(stage);
      if (plan.kind === 'create-only') {
        stage = 'read-back';
        const detail = await c.session.call('Model_getScenario', { path: { ...c.path, scenario: plan.scenarioName } });
        const sameAccounts = Array.isArray(detail.accounts) && detail.accounts.length === plan.accounts.length
          && new Set(detail.accounts).size === detail.accounts.length
          && plan.accounts.every(account => detail.accounts.includes(account.id));
        operation.validation = [
          { field: 'name', expected: plan.scenarioName, actual: detail.name, status: detail.name === plan.scenarioName ? 'PASS' : 'FAIL' },
          { field: 'parentScenario', expected: plan.parentScenario, actual: detail.parentScenario,
            status: detail.parentScenario === plan.parentScenario ? 'PASS' : 'FAIL' },
          { field: 'inheritanceMethod', expected: 'INHERITS', actual: detail.inheritanceMethod,
            status: detail.inheritanceMethod === 'INHERITS' ? 'PASS' : 'FAIL' },
          { field: 'useActuals', expected: 'NEVER', actual: detail.useActuals,
            status: detail.useActuals === 'NEVER' ? 'PASS' : 'FAIL' },
          { field: 'accounts', expected: plan.accounts, actual: detail.accounts ?? null, status: sameAccounts ? 'PASS' : 'FAIL' },
          ...(plan.description === undefined ? [] : [{ field: 'description', expected: plan.description, actual: detail.description,
            status: detail.description === plan.description ? 'PASS' : 'FAIL' }]),
        ];
        operation.completedStages.push(stage);
        operation.status = operation.validation.every(row => row.status === 'PASS') ? 'COMPLETED' : 'VALIDATION_FAILED';
      } else {
        stage = 'import';
        operation.import = await c.session.call('Model_importDataSlice', { path: c.path, body: buildImportRequest(plan) }, true);
        requireThat(operation.import.numRejectedCells === 0, 'Import rejected cells or returned an unverified result.', 'SM_IMPORT_UNVERIFIED');
        operation.completedStages.push(stage);
        stage = 'calculate';
        operation.calculate = await c.session.call('Model_calculateScenario', { path: c.path, body: { scenarios: [plan.scenarioName] } }, true);
        requireThat(operation.calculate.httpStatus === 204, 'Calculation completion is not verified.', 'SM_CALCULATION_UNVERIFIED');
        operation.completedStages.push(stage);
        stage = 'read-back';
        const accounts = [];
        for (const id of [...new Set([...plan.adjustments.map(a => a.accountId), plan.goal.accountId])]) accounts.push(await c.entity('account', id));
        const read = await c.values(accounts, [plan.scenarioName], [...new Set([...plan.adjustments.map(a => a.period), plan.goal.period])]);
        operation.validation = plan.adjustments.map(row => {
          const actual = read({ id: row.accountId }, plan.scenarioName, row.period);
          return { account: row.account, period: row.period, expected: row.proposedRawValue / row.units.factor,
            actual: finite(actual) ? actual / row.units.factor : null, units: row.units,
            status: close(actual, row.proposedRawValue) ? 'PASS' : 'FAIL' };
        });
        const goal = plan.goal, actual = read({ id: goal.accountId }, plan.scenarioName, goal.period);
        operation.validation.push({ account: goal.account, period: goal.period, minimumTarget: goal.targetRawValue / goal.units.factor,
          actual: finite(actual) ? actual / goal.units.factor : null, units: goal.units,
          improvementPercent: finite(actual) && goal.startingRawValue !== 0 ? (actual - goal.startingRawValue) / Math.abs(goal.startingRawValue) * 100 : null,
          status: finite(actual) && (goal.operator === '>' ? actual > goal.targetRawValue : actual >= goal.targetRawValue) ? 'PASS' : 'FAIL' });
        operation.completedStages.push(stage);
        stage = 'comparison';
        c.cache.delete('scenario');
        operation.comparison = await compare(c, { accounts: accounts.map(a => a.id), baseline: plan.parentScenario,
          comparison: plan.scenarioName, periods: plan.comparisonPeriods });
        operation.completedStages.push(stage);
        operation.status = operation.validation.every(row => row.status === 'PASS') ? 'COMPLETED' : 'VALIDATION_FAILED';
      }
    } catch (error) {
      if (stage === 'create' && error.requestSent === false) operation.mutationAttempted = false;
      operation.status = !operation.mutationAttempted ? 'BLOCKED_BEFORE_WRITE'
        : ['create', 'import', 'calculate'].includes(stage) ? 'OUTCOME_NEEDS_REVIEW' : 'VALIDATION_UNAVAILABLE';
      operation.failedStage = stage;
      operation.error = { code: error.code || 'SM_EXECUTION_FAILED', message: 'Inspect the scenario and execution evidence before any further changes. No retry or rollback was performed.' };
    }
    if (operation.status !== 'COMPLETED') break;
  }
  return { status: operations.length === proposal.scenarioPlans.length && operations.every(o => o.status === 'COMPLETED') ? 'COMPLETED' : 'NEEDS_REVIEW',
    operations, writebackAttempted: operations.some(o => o.mutationAttempted),
    writebackPerformed: operations.some(o => o.completedStages.includes('create')) ? true : operations.some(o => o.mutationAttempted) ? null : false,
    unattemptedScenarios: proposal.scenarioPlans.slice(operations.length).map(p => p.scenarioName),
    operatingTradeoffs: proposal.operatingTradeoffs, sourceScenarioOverwritten: false };
}
