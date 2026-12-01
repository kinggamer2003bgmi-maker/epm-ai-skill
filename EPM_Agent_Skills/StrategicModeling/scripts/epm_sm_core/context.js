import { requireThat, identifier, finite, collection } from './contracts.js';

export function resolve(catalog, name, kind) {
  identifier(name);
  const byId = catalog.filter(row => row.id === name);
  const matches = byId.length ? byId : catalog.filter(row => row.name?.toLowerCase() === name.toLowerCase());
  requireThat(matches.length === 1, `${kind} must resolve uniquely: ${name}. Ask for an exact name or ID.`, 'SM_RESOLUTION_REQUIRED');
  return matches[0];
}
export function accountScale(model, account) {
  let scale = account.scale;
  const type = account.dataType || account.datatype;
  requireThat(typeof type === 'string' && type, 'Account data type is unavailable.', 'SM_UNITS_UNKNOWN');
  if (!scale || scale.toLowerCase() === 'default') scale = type.toLowerCase() === 'currency' ? model.scale : 'Ones';
  const factors = { ones: 1, units: 1, thousands: 1000, millions: 1e6, billions: 1e9 };
  const factor = factors[String(scale).toLowerCase()];
  requireThat(factor, 'SM display scale is unknown or unsupported.', 'SM_UNITS_UNKNOWN');
  return { factor, scale, dataType: type, currency: type.toLowerCase() === 'currency' ? model.currency ?? null : null };
}
export class Context {
  constructor(session, application, model) {
    this.session = session; this.application = identifier(application);
    this.modelName = model === undefined ? undefined : identifier(model);
    this.path = { application, ...(model === undefined ? {} : { model }) };
    this.cache = new Map();
  }
  async memo(key, fn) {
    if (!this.cache.has(key)) this.cache.set(key, Promise.resolve().then(fn));
    return this.cache.get(key);
  }
  async properties() {
    requireThat(this.modelName, 'Select a Strategic Modeling model.');
    return this.memo('model', async () => {
      const properties = await this.session.call('Model_getModelProperties', { path: this.path });
      requireThat(typeof properties.name === 'string' && properties.name.toLowerCase() === this.modelName.toLowerCase(),
        'Model metadata does not match the selected model.', 'SM_RESPONSE_CONTRACT');
      return properties;
    });
  }
  async catalog(kind) {
    const ids = { account: 'Model_getAccounts', scenario: 'Model_getScenarios', period: 'Model_getTimePeriods', report: 'Model_getReports' };
    return this.memo(kind, () => this.session.all(ids[kind], { path: this.path }));
  }
  async entity(kind, name) {
    return this.memo(`${kind}:${name}`, async () => {
      const summary = resolve(await this.catalog(kind), name, kind);
      if (kind !== 'account') return summary;
      requireThat(typeof summary.id === 'string' && summary.id, 'Account ID is missing.', 'SM_RESPONSE_CONTRACT');
      const detail = await this.session.call('Model_getAccountDetail', { path: { ...this.path, account: summary.id },
        query: { fields: 'id,name,description,accounttype,datatype,valuestoragetype,aggregationtype,scale,userdefinedaccount' } });
      requireThat((detail.id === undefined || detail.id === summary.id) && (detail.name === undefined || detail.name === summary.name),
        'Account detail conflicts with the resolved account.', 'SM_RESPONSE_CONTRACT');
      return { ...summary, ...detail };
    });
  }
  async scale(account) { return accountScale(await this.properties(), account); }
  async periods(names) {
    requireThat(Array.isArray(names) && names.length > 0 && names.length <= 100 && new Set(names).size === names.length, 'Provide distinct, bounded periods.');
    const result = [];
    for (const name of names) result.push((await this.entity('period', name)).name);
    return result;
  }
  async values(accounts, scenarios, periods) {
    requireThat(accounts.length && accounts.length * scenarios.length * periods.length <= 10000, 'Bound the values selection to 10,000 intersections.');
    const payload = await this.session.call('Model_getAccountValues', { path: this.path, query: {
      q: JSON.stringify({ accounts: accounts.map(row => row.id), scenarios, periods }) } });
    requireThat(!payload.hasMore, 'Values response is incomplete.', 'SM_RESPONSE_CONTRACT');
    const values = new Map();
    for (const row of collection(payload)) {
      requireThat(accounts.some(a => a.id === row.id), 'Unexpected account in values response.', 'SM_RESPONSE_CONTRACT');
      requireThat(Array.isArray(row.scenarios), 'Missing scenario values.', 'SM_RESPONSE_CONTRACT');
      for (const scenario of row.scenarios) {
        requireThat(scenarios.includes(scenario.scenario) && scenario.periods && typeof scenario.periods === 'object', 'Unexpected scenario context.', 'SM_RESPONSE_CONTRACT');
        for (const [period, value] of Object.entries(scenario.periods)) {
          requireThat(periods.includes(period), 'Unexpected period in values response.', 'SM_RESPONSE_CONTRACT');
          const key = JSON.stringify([row.id, scenario.scenario, period]);
          requireThat(!values.has(key), 'Duplicate value intersection.', 'SM_RESPONSE_CONTRACT');
          values.set(key, finite(value) ? value : null);
        }
      }
    }
    return (account, scenario, period) => values.get(JSON.stringify([account.id, scenario, period])) ?? null;
  }
}
