import { getServer } from './config.js';

export class ContextStore {
  constructor() { this.value = {}; }
  clear() { this.value = {}; }
  get() { return { ...this.value }; }
  #navigation(input = {}) { return Object.fromEntries(Object.entries(input).filter(([key, value]) => ['server', 'app', 'planType', 'cube', 'form', 'dashboard'].includes(key) && value !== undefined && value !== '')); }
  #merge(input) {
    const selected = this.#navigation(input);
    const serverChanged = selected.server && selected.server !== this.value.server;
    let next = { ...this.value, ...selected };
    if (serverChanged) {
      const server = getServer(selected.server);
      next = { server: selected.server, app: selected.app || server.defaultApp, planType: selected.planType || server.admDefaultCube || '', cube: selected.cube || '', form: selected.form || '', dashboard: selected.dashboard || '' };
    } else if (selected.app && selected.app !== this.value.app) {
      next = { ...next, planType: selected.planType || '', cube: selected.cube || '', form: selected.form || '', dashboard: selected.dashboard || '' };
    }
    if (next.server) { const server = getServer(next.server); next.app ||= server.defaultApp; }
    return next;
  }
  resolve(input) { return { ...this.#merge(input) }; }
  use(input) { this.value = this.#merge(input); return this.get(); }
  require(...keys) { const missing = keys.filter((key) => !this.value[key]); if (missing.length) throw new Error(`Missing context: ${missing.join(', ')}. Call use_context or supply it explicitly.`); return this.get(); }
}
