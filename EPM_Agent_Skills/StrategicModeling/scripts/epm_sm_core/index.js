import { requireSmExecutor, mapAuthFailure } from './auth_bridge.js';
import { Context } from './context.js';
import { createSession } from './transport.js';
import { operations, describeOperation, requireThat, identifier, validate, SmError } from './contracts.js';
import * as analysis from './analysis.js';
import { propose, proposeCreate, execute } from './scenarios.js';

export { createSmConnectionProvider } from './auth_bridge.js';
export { SmError } from './contracts.js';
const string = { type: 'string', minLength: 1 }, number = { type: 'number' }, boolean = { type: 'boolean' };
const strings = { type: 'array', minItems: 1, items: string };
const fields = { account: string, accounts: strings, scenario: string, scenarios: strings, periods: strings, period: string,
  objective: string, baseline: string, comparison: string, report: string, template: string, rollup: string, businesscase: string, dimension: string,
  targetAccount: string, sourceAccount: string, targetValue: number, targetPeriod: string, startPeriod: string, endPeriod: string,
  adjustmentMethod: { type: 'string', enum: ['SamePercentage', 'SameAmount'] }, zeroSuppress: boolean, threshold: number,
  maxDepth: { type: 'integer' }, top: { type: 'integer' }, scenarioName: string, parentScenario: string, levers: strings,
  improvementPercent: number, strictlyGreater: boolean, comparisonPeriods: strings, prefix: string, revenueAccount: string, expenseAccount: string,
  proposalId: string, confirmedDigest: { type: 'string', pattern: '^[a-f0-9]{64}$' }, description: string,
  inheritanceMethod: { type: 'string', enum: ['INHERITS'] }, useActuals: { type: 'string', enum: ['NEVER'] } };
const definitions = {
  models: [[], []], context: [[], ['account']], objective: [['objective'], []],
  trend: [['account', 'scenario', 'periods'], []], compare: [['accounts', 'baseline', 'comparison', 'periods'], []],
  audit: [['account', 'scenario', 'period'], ['zeroSuppress']],
  drivers: [['account', 'scenario', 'periods'], ['threshold', 'maxDepth']],
  'variance-drivers': [['account', 'baseline', 'comparison', 'period'], ['maxDepth', 'top']],
  'goal-seek': [['targetAccount', 'sourceAccount', 'scenario', 'targetPeriod', 'targetValue', 'startPeriod', 'endPeriod'], ['adjustmentMethod']],
  'data-slice': [['accounts', 'scenario', 'periods'], []], reports: [[], []], report: [['report'], ['periods', 'scenarios']],
  dimensions: [[], ['account']], dimension: [['dimension'], []], templates: [[], []], template: [['template'], ['account']],
  rollups: [[], []], rollup: [['rollup'], ['businesscase']],
  'scenario-proposal': [['scenarioName', 'parentScenario', 'targetAccount', 'period', 'levers'], ['targetValue', 'improvementPercent', 'strictlyGreater', 'comparisonPeriods']],
  'create-scenario-proposal': [['scenarioName', 'parentScenario', 'accounts'], ['description', 'inheritanceMethod', 'useActuals']],
  'eps-proposal': [['prefix', 'parentScenario', 'targetAccount', 'period', 'revenueAccount', 'expenseAccount'], ['targetValue', 'improvementPercent', 'strictlyGreater', 'comparisonPeriods']],
  'execute-proposal': [['proposalId', 'confirmedDigest'], []],
  'planning-handoff': [[], []],
};
const noModel = new Set(['models', 'templates', 'template', 'rollups', 'rollup', 'planning-handoff']);
const descriptions = {
  models: 'List Strategic Modeling models.',
  context: 'Resolve model properties, scenarios, periods and an account.',
  objective: 'Match a business objective to verified model accounts using local mappings.',
  trend: 'Read account values over time with period changes and chart-ready data.',
  compare: 'Compare account values across two scenarios.',
  audit: 'Explain a calculation using its formula and contributing accounts.',
  drivers: 'Trace significant contributions along calculation paths.',
  'variance-drivers': 'Rank changed accounts along additive calculation paths.',
  'goal-seek': 'Preview a driver value needed to reach a target without writing.',
  'data-slice': 'Export a selected scenario, accounts and periods.',
  reports: 'List model reports.',
  report: 'Retrieve a selected model report.',
  dimensions: 'List custom dimensions.',
  dimension: 'Inspect a custom dimension and its members.',
  templates: 'List Strategic Modeling templates.',
  template: 'Inspect template properties and accounts.',
  rollups: 'List scenario rollups.',
  rollup: 'Inspect a rollup, business cases and status.',
  'scenario-proposal': 'Propose inherited scenario changes for review without writing.',
  'create-scenario-proposal': 'Propose an inherited scenario with an explicit account list, without changing values.',
  'eps-proposal': 'Propose revenue, expense and balanced EPS alternatives without writing.',
  'execute-proposal': 'Execute a retained scenario proposal after explicit user approval in chat.',
  'planning-handoff': 'Explain that Planning handoff is not implemented by this package.',
};
const traceModes = new Set(['off', 'summary', 'detailed']);
const skillNames = new Set(['epm-strategic-modeling']);
const guideNames = new Set(['data-exploration', 'scenario-automation', 'eps-scenario-automation']);
function buildTrace({ name, mode, clientSelectedSkill, clientSelectedGuide, requests, started, status, traceMode }) {
  if (traceMode === 'off') return undefined;
  return { selectedSkill: clientSelectedSkill ? { name: clientSelectedSkill, source: 'client-reported' } : null,
    selectedGuide: clientSelectedGuide ? { name: clientSelectedGuide, source: 'client-reported' } : null,
    operation: name, mode, status, requestCount: requests.length, totalElapsedMs: Date.now() - started,
    httpStatuses: [...new Set(requests.map(row => row.httpStatus).filter(Number.isInteger))],
    ...(traceMode === 'detailed' ? { requests: requests.map(({ operation, method, routeTemplate, effect, status, httpStatus, errorCode, requestSent, authenticationRequestSent, authenticationOutcome, elapsedMs }) =>
      ({ operation, method, routeTemplate, effect, status, httpStatus, errorCode, requestSent, authenticationRequestSent, authenticationOutcome, elapsedMs })) } : {}) };
}
function summarizeCommand(command) {
  requireThat(Object.hasOwn(definitions, command), 'Unknown SM command.', 'SM_UNSUPPORTED_OPERATION');
  return { name: 'sm.' + command, description: descriptions[command],
    effect: command === 'execute-proposal' ? 'write' : 'read',
    supported: command !== 'planning-handoff' };
}
function describeCommand(command) {
  requireThat(Object.hasOwn(definitions, command), 'Unknown SM command.', 'SM_UNSUPPORTED_OPERATION');
  const [required, optional] = definitions[command];
  return { ...summarizeCommand(command),
    inputSchema: { type: 'object', additionalProperties: false,
      required: ['product', 'server', 'application', ...(noModel.has(command) ? [] : ['model']), ...required],
      properties: { product: { type: 'string', enum: ['strategic-modeling'] }, server: string, application: string, model: string,
        ...Object.fromEntries([...required, ...optional].map(key => [key, fields[key]])) } } };
}
function commandName(name) {
  requireThat(typeof name === 'string' && name.startsWith('sm.'), 'Use an SM-namespaced operation; clarify ambiguous product context.', 'SM_PRODUCT_BOUNDARY');
  return name.slice(3);
}
export function createSmClientLibrary({ provider, timeoutMs, maxRequests, maxBytes } = {}) {
  requireThat(provider && typeof provider.getConnection === 'function', 'A host connection provider is required.', 'SM_CONNECTION_INVALID');
  const proposals = new Map(), consumed = new Set(), locks = new Set();
  function discover({ keyword = '', effect, includeUnsupported = false } = {}) {
    requireThat(typeof keyword === 'string' && typeof includeUnsupported === 'boolean'
      && (effect === undefined || effect === 'read' || effect === 'write'), 'Invalid discovery filter.');
    const query = keyword.toLowerCase();
    return Object.keys(definitions).map(summarizeCommand).filter(row =>
      (includeUnsupported || row.supported)
      && (row.name + ' ' + row.description).toLowerCase().includes(query)
      && (!effect || row.effect === effect));
  }
  function describe(name) {
    if (name.startsWith('sm.rest.')) {
      const op = describeOperation(name.slice(8));
      return { ...op, name, available: op.enabled && op.effect === 'read', writePolicy: op.effect === 'write' ? 'Only approved sm.execute-proposal can execute enabled writes.' : undefined };
    }
    return describeCommand(commandName(name));
  }
  async function invoke(name, input, { signal, traceMode = 'off', clientSelectedSkill, clientSelectedGuide } = {}) {
    requireThat(traceModes.has(traceMode), 'Select off, summary, or detailed execution trace mode.');
    requireThat(clientSelectedSkill === undefined || skillNames.has(clientSelectedSkill), 'Unknown client-selected SM skill.');
    requireThat(clientSelectedGuide === undefined || (clientSelectedSkill === 'epm-strategic-modeling' && guideNames.has(clientSelectedGuide)), 'Unknown client-selected SM guide or missing domain selection.');
    requireThat(input?.product === 'strategic-modeling', 'Explicit Strategic Modeling context is required; EPBCS alone is ambiguous.', 'SM_PRODUCT_BOUNDARY');
    const args = structuredClone(input);
    let command;
    if (name.startsWith('sm.rest.')) {
      const op = describeOperation(name.slice(8));
      requireThat(op.enabled && op.effect === 'read', 'Raw write operations are not callable; use approved scenario execution.', 'SM_APPROVAL_REQUIRED');
      requireThat(Object.keys(args).every(key => ['product', 'server', 'application', 'path', 'query', 'body'].includes(key)), 'Unexpected raw-operation argument.');
    } else {
      command = commandName(name);
      const description = describeCommand(command);
      requireThat(description.supported, 'This Strategic Modeling capability is not implemented.', 'SM_UNSUPPORTED_OPERATION');
      const schema = description.inputSchema;
      requireThat(Object.keys(args).every(key => Object.hasOwn(schema.properties, key)), 'Unknown argument; inspect the operation schema.');
      validate(args, schema);
    }
    identifier(args.server); identifier(args.application);
    const started = Date.now(), mode = command === 'execute-proposal' ? 'approved-write' : 'read-only';
    let session;
    const trace = (status) => buildTrace({ name, mode, clientSelectedSkill, clientSelectedGuide, requests: session?.evidence || [], started, status, traceMode });
    let connection;
    try {
      connection = await provider.getConnection(args.server);
      if (connection) { requireSmExecutor(connection); await connection.validateSession({ signal }); }
    } catch (failure) {
      const mapped = mapAuthFailure(failure);
      const error = mapped instanceof SmError ? mapped : new SmError('SM_PROVIDER_UNAVAILABLE', 'Shared Auth session is unavailable; use the Auth skill to resolve it.');
      error.executionTrace = trace('FAILED'); throw error;
    }
    if (!connection) {
      const error = new SmError('SM_CONNECTION_UNKNOWN', 'Named connection is unavailable; select the configured Auth connection name.');
      error.executionTrace = trace('FAILED'); throw error;
    }
    session = createSession(connection, { signal, timeoutMs, maxRequests, maxBytes });
    const context = new Context(session, args.application, args.model);
    const key = JSON.stringify([session.origin, args.application, args.model]);
    let locked = false;
    try {
      let result;
      if (name.startsWith('sm.rest.')) {
        requireThat(!args.path?.application || args.path.application === args.application, 'Application scope conflicts with path.');
        result = await session.call(name.slice(8), { path: { ...args.path, application: args.application }, query: args.query, body: args.body });
      } else if (command === 'execute-proposal') {
        requireThat(!locks.has(key), 'Another scenario execution is in progress for this model.', 'SM_MODEL_BUSY');
        locks.add(key); locked = true;
        const proposal = proposals.get(args.proposalId);
        requireThat(proposal, 'Proposal is unavailable in this process; regenerate and review it.', 'SM_APPROVAL_REQUIRED');
        result = await execute(context, proposal, { confirmedDigest: args.confirmedDigest, consumed, signal });
      } else if (command === 'scenario-proposal' || command === 'eps-proposal' || command === 'create-scenario-proposal') {
        for (const [id, proposal] of proposals) if (proposal.expiresAt <= Date.now()) proposals.delete(id);
        requireThat(proposals.size < 100, 'Proposal memory limit reached; start a fresh review session.');
        result = command === 'create-scenario-proposal' ? await proposeCreate(context, args)
          : await propose(context, args, command === 'eps-proposal');
        if (result.status === 'AWAITING_APPROVAL') {
          proposals.set(result.proposalId, structuredClone(result));
          result.approvalMode = 'chat-confirmation';
          result.readyForApproval = true;
        }
      } else {
        const functions = { context: analysis.contextReport, objective: analysis.objective, trend: analysis.trend,
          compare: analysis.compare, audit: analysis.audit, drivers: analysis.drivers, 'variance-drivers': analysis.varianceDrivers,
          'goal-seek': analysis.goalSeek, 'data-slice': analysis.dataSlice, report: analysis.report };
        if (functions[command]) result = await functions[command](context, args);
        else result = await metadata(context, command, args);
      }
      return { ok: true, source: 'Oracle EPM Strategic Modeling', resolvedContext: { server: args.server, application: args.application, model: args.model },
        result, executionDetails: { mode, requests: session.evidence },
        ...(traceMode === 'off' ? {} : { executionTrace: trace('SUCCEEDED') }) };
    } catch (error) {
      if (error instanceof SmError) {
        error.executionDetails = session.evidence; error.executionTrace = trace('FAILED'); throw error;
      }
      const failure = new SmError('SM_EXECUTION_FAILED', 'SM execution failed without a verified result. No automatic retry was performed.');
      failure.executionTrace = trace('FAILED'); throw failure;
    } finally { if (locked) locks.delete(key); }
  }
  return { discover, describe, invoke,
    listRestOperations: () => operations.map(op => ({ name: 'sm.rest.' + op.operationId, method: op.method, path: op.path,
      effect: op.effect, available: op.enabled && op.effect === 'read', scenarioWorkflowOnly: op.enabled && op.effect === 'write' })) };
}
async function metadata(c, command, args) {
  const all = (id, path = {}, query = {}) => c.session.all(id, { path: { ...c.path, ...path }, query });
  const one = (id, path = {}, query = {}) => c.session.call(id, { path: { ...c.path, ...path }, query });
  switch (command) {
    case 'models': return all('StrategicModeling_getModels');
    case 'reports': return c.catalog('report');
    case 'dimensions': return all('Model_getCustomDimensions', {}, args.account ? { q: JSON.stringify({ account: (await c.entity('account', args.account)).id }) } : {});
    case 'dimension': return all('Model_getCustomDimensionDetail', { dimension: args.dimension });
    case 'templates': return all('StrategicModeling_getTemplates');
    case 'template': return { properties: await one('Template_getProperties', { template: args.template }),
      accounts: args.account ? await one('Template_getAccountDetail', { template: args.template, account: args.account }) : await all('Template_getAccounts', { template: args.template }) };
    case 'rollups': return all('StrategicModeling_getRollups');
    case 'rollup': return { properties: await one('ScenarioRollup_getRollupInfo', { rollup: args.rollup }),
      businessCases: args.businesscase ? await one('ScenarioRollup_getBusinessCase', { rollup: args.rollup, businesscase: args.businesscase }) : await all('ScenarioRollup_getBusinessCases', { rollup: args.rollup }),
      status: await one('ScenarioRollup_getStatus', { rollup: args.rollup }, args.businesscase ? { businessCase: args.businesscase } : {}) };
    default: throw new SmError('SM_UNSUPPORTED_OPERATION', 'Unsupported SM metadata operation.');
  }
}
