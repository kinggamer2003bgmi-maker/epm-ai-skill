import { AsyncLocalStorage } from 'node:async_hooks';
const storage = new AsyncLocalStorage();
export const requestOptions = () => storage.getStore() || {};
export const withRequestOptions = (options, callback) => storage.run(options, callback);
export const timedOut = () => Object.assign(new Error('EPM request deadline exceeded. An export or write may have executed; do not automatically replay it.'), { code: 'EPM_REQUEST_TIMEOUT' });
export const remainingMs = (fallback = 120000) => {
  const options = requestOptions();
  const remaining = options.deadline === undefined ? fallback : Math.min(fallback, options.deadline - performance.now());
  if (remaining <= 0) throw timedOut();
  return Math.min(remaining, 2147483647);
};
export const cancelled = () => Object.assign(new Error('Request cancelled. An export or write may have executed; do not automatically replay it.'), { code: 'EPM_REQUEST_CANCELLED' });
export function throwIfCancelled(signal) { if (signal?.aborted) throw signal.reason?.code === 'EPM_REQUEST_TIMEOUT' ? signal.reason : cancelled(); }
export async function waitWithSignal(promise, signal, timeoutMs) {
  // Observe already-started work even when the caller was cancelled before waiting.
  const started = typeof promise === 'function' ? undefined : Promise.resolve(promise);
  started?.catch(() => {});
  throwIfCancelled(signal);
  const work = started || Promise.resolve().then(promise);
  if (!signal && timeoutMs === undefined) return work;
  let reject;
  const aborted = new Promise((_, fail) => { reject = fail; });
  const listener = () => { try { throwIfCancelled(signal); } catch (error) { reject(error); } };
  signal?.addEventListener('abort', listener, { once: true });
  const timer = timeoutMs === undefined ? undefined : setTimeout(() => reject(timedOut()), Math.min(timeoutMs, 2147483647));
  try { return await Promise.race([work, aborted]); }
  finally { signal?.removeEventListener('abort', listener); clearTimeout(timer); }
}
