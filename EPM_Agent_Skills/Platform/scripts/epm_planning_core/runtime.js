import { AsyncLocalStorage } from 'node:async_hooks';
import { randomUUID } from 'node:crypto';

const storage = new AsyncLocalStorage();
export function createRuntime() {
  return { id: randomUUID(), connections: new Map(), inventory: new Map(), resolving: new Map(), providerControls: {},
    providerUnavailable: false, revision: 0, providerGeneration: 0 };
}
const fallback = createRuntime();
export const currentRuntime = () => storage.getStore() || fallback;
export const inRuntime = (runtime, callback) => storage.run(runtime, callback);
