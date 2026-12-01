import { createHash } from 'node:crypto';

const canonical = value => Array.isArray(value) ? value.map(canonical) : value && typeof value === 'object'
  ? Object.fromEntries(Object.keys(value).sort().map(key => [key, canonical(value[key])])) : value;
const digest = value => createHash('sha256').update(JSON.stringify(canonical(value))).digest('hex');
const median = values => {
  const sorted = [...values].sort((a,b) => a-b), middle = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[middle] : (sorted[middle - 1] + sorted[middle]) / 2;
};

export async function benchmarkRequests({ baseline, updated, app, repetitions = 5 }) {
  if (!Number.isInteger(repetitions) || repetitions < 2 || repetitions > 20) throw new Error('Use 2-20 repetitions.');
  const samples = { baseline: [], updated: [] }, originalFetch = globalThis.fetch;
  let current;
  globalThis.fetch = async (url, init = {}) => {
    const headers = new Headers(init.headers);
    current.restRequests++;
    if (headers.has('cookie') && !headers.has('authorization')) current.cookieOnlyRequests++;
    if (headers.has('authorization')) current.basicRequests++;
    return originalFetch(url, init);
  };
  try {
    for (let round = 0; round < repetitions; round++) {
      for (const name of round % 2 ? ['updated', 'baseline'] : ['baseline', 'updated']) {
        current = { restRequests: 0, cookieOnlyRequests: 0, basicRequests: 0 };
        const start = performance.now();
        const result = await (name === 'baseline' ? baseline : updated).planTypes(app);
        samples[name].push({ ...current, elapsedMs: performance.now() - start, responseHash: digest(result),
          resultBytes: Buffer.byteLength(JSON.stringify(result)), prettyResultBytes: Buffer.byteLength(JSON.stringify(result, null, 2)) });
      }
    }
  } finally { globalThis.fetch = originalFetch; }
  const summary = Object.fromEntries(Object.entries(samples).map(([name, values]) => [name, {
    firstMs: values[0].elapsedMs, warmMedianMs: median(values.slice(1).map(v => v.elapsedMs)),
    warmRangeMs: [Math.min(...values.slice(1).map(v => v.elapsedMs)), Math.max(...values.slice(1).map(v => v.elapsedMs))],
    restRequests: values.reduce((s,v) => s + v.restRequests,0), cookieOnlyRequests: values.reduce((s,v) => s + v.cookieOnlyRequests,0), basicRequests: values.reduce((s,v) => s + v.basicRequests,0)
  }]));
  return { operation: 'PUBLIC_PLAN_TYPE_METADATA', repetitions, samples, summary,
    identicalResponses: new Set([...samples.baseline, ...samples.updated].map(v => v.responseHash)).size === 1,
    notes: ['Auth session and connection state are supplied by each benchmark caller; cold-start state is not assumed.', 'No data exports, load rules, writes or result cache.', 'Byte counts are measured; token counts and model latency are not measured.'] };
}
