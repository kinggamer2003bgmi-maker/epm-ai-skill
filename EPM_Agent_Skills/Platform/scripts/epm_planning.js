#!/usr/bin/env node
import { once } from 'node:events';
import { createClientLibrary, createAuthConnection } from './epm_planning_core/index.js';
import { publicFailure } from './epm_planning_core/public-errors.js';
import { randomUUID } from 'node:crypto';

let client;
try {
  if (process.env.EPM_AUTH_REGISTRY && process.env.EPM_CLIENT_LIBRARY_PROVIDER) throw Object.assign(new Error('Choose Auth registry or an Auth-backed provider.'), { code: 'EPM_CONNECTION_INVALID' });
  client = await createClientLibrary({ providerModule: process.env.EPM_CLIENT_LIBRARY_PROVIDER });
  if (process.env.EPM_AUTH_REGISTRY) {
    const connection = await createAuthConnection({ environmentRegistry: process.env.EPM_AUTH_REGISTRY,
      ...(process.env.EPM_AUTH_PYTHON ? { pythonExecutable: process.env.EPM_AUTH_PYTHON } : {}),
      ...(process.env.EPM_AUTH_ENVIRONMENT ? { environmentId: process.env.EPM_AUTH_ENVIRONMENT } : {}) });
    client.bindConnection(process.env.EPM_PLANNING_CONNECTION_NAME || 'planning', connection);
    process.once('exit', () => connection.close());
  }
}
catch (error) {
  process.stdout.write(JSON.stringify({ id: null, error: publicFailure(error, 'EPM_STARTUP_FAILED') }) + '\n');
  process.exitCode = 1;
}
if (!client) process.exit(1);
const MAX_LINE = 8 * 1024 * 1024;
const MAX_OUTPUT = 32 * 1024 * 1024;
// One process keeps connections, cookies and metadata alive across requests.
const encode = value => {
  let line = JSON.stringify(value) + '\n';
  if (Buffer.byteLength(line) > MAX_OUTPUT) line = JSON.stringify({ id: value.id, ...(value.timingId ? { timingId: value.timingId } : {}),
    error: { code: 'EPM_OUTPUT_LIMIT', message: 'Result exceeds the process output byte budget; request a smaller scope.' } }) + '\n';
  return line;
};
const jobs = new Set();
const controllers = new Map();
let outputQueue = Promise.resolve();
let queuedBytes = 0;
let outputFailed = false;
const outputAbort = new AbortController();
process.stderr.on('error', () => {});
const reportTiming = (timing, error) => {
  if (!timing || process.stderr.destroyed || process.stderr.writableLength > 65536) return;
  try { process.stderr.write(JSON.stringify({ kind: 'EPM_ADAPTER_TIMING', timingId: timing.id,
    receivedAt: timing.receivedAt, outputWrittenAt: new Date().toISOString(),
    adapterElapsedMs: performance.now() - timing.started, serializationMs: timing.serializationMs,
    outputQueueMs: timing.outputQueueMs, outputWriteMs: performance.now() - timing.writeStarted,
    outputStatus: error ? 'FAILED' : 'WRITTEN' }) + '\n'); } catch {}
};
process.stdout.on('error', () => { outputFailed = true; for (const controller of controllers.values()) controller.abort(); });
process.stdout.on('close', () => { outputFailed = true; outputAbort.abort(); for (const controller of controllers.values()) controller.abort(); });
const emit = (value, timing) => {
  const serializationStarted = timing ? performance.now() : undefined;
  if (timing) value = { ...value, timingId: timing.id };
  let line = encode(value);
  let bytes = Buffer.byteLength(line);
  if (queuedBytes + bytes > 64 * 1024 * 1024) {
    line = encode({ id: value.id, ...(timing ? { timingId: timing.id } : {}), error: { code: 'EPM_OUTPUT_LIMIT', message: 'Pending output exceeds the byte budget; consume results before retrying.' } });
    bytes = Buffer.byteLength(line);
  }
  queuedBytes += bytes;
  if (timing) { timing.serializationMs = performance.now() - serializationStarted; timing.queuedAt = performance.now(); }
  const pending = outputQueue.then(async () => {
    if (outputFailed) return;
    if (timing) { timing.outputQueueMs = performance.now() - timing.queuedAt; timing.writeStarted = performance.now(); }
    if (!process.stdout.write(line, error => reportTiming(timing, error))) await once(process.stdout, 'drain', { signal: outputAbort.signal });
  }).finally(() => { queuedBytes -= bytes; });
  outputQueue = pending.catch(() => { outputFailed = true; });
  return pending;
};
async function dispatch(line) {
  const started = performance.now(), receivedAt = new Date().toISOString();
  let message, controller, timing;
  try {
    if (Buffer.byteLength(line) > MAX_LINE) throw Object.assign(new Error('Request exceeds 8 MiB.'), { code: 'EPM_ARGUMENT_INVALID' });
    message = JSON.parse(line);
    if (!message || typeof message !== 'object' || Array.isArray(message)
      || !['string', 'number'].includes(typeof message.id) || typeof message.id === 'number' && !Number.isFinite(message.id)) throw Object.assign(new Error('A finite request id is required.'), { code: 'EPM_ARGUMENT_INVALID' });
    if (controllers.has(message.id)) throw Object.assign(new Error('The request id is already active.'), { code: 'EPM_ARGUMENT_INVALID' });
    if (message.operation === 'cancel') {
      const target = controllers.get(message.args?.id);
      target?.abort();
      await emit({ id: message.id, result: { cancellationRequested: Boolean(target) } });
      return;
    }
    if (controllers.size >= 16) throw Object.assign(new Error('Sixteen operations are already active.'), { code: 'EPM_CLIENT_BUSY' });
    if (message.options && (typeof message.options !== 'object' || Array.isArray(message.options)
      || Object.keys(message.options).some(key => !['cacheMode', 'timeoutMs', 'timings'].includes(key))
      || message.options.timings !== undefined && typeof message.options.timings !== 'boolean')) {
      throw Object.assign(new Error('Unsupported JSON invocation option.'), { code: 'EPM_ARGUMENT_INVALID' });
    }
    if (message.options?.timings === true) timing = { id: randomUUID(), started, receivedAt };
    controller = new AbortController();
    controllers.set(message.id, controller);
    const result = message.operation === 'discover' ? client.discover(message.args || {})
      : message.operation === 'describe_operation' ? client.describe(message.args?.operation)
      : message.operation === 'describe'
      ? { name: client.name, version: client.version, instructions: client.instructions, operations: client.listOperations() }
      : await client.invoke(message.operation, message.args || {}, { ...message.options, signal: controller.signal });
    await emit({ id: message.id, result }, timing);
  } catch (error) {
    await emit({ id: typeof message?.id === 'string' || typeof message?.id === 'number' ? message.id : null,
      error: publicFailure(error) }, timing);
  } finally { if (controller) controllers.delete(message.id); }
}
// Bound line assembly before parsing, and propagate slow-consumer backpressure to stdin.
let pieces = [], bufferedBytes = 0;
input: for await (const chunk of process.stdin) {
  let start = 0;
  while (start < chunk.length) {
    const end = chunk.indexOf(10, start);
    const piece = chunk.subarray(start, end < 0 ? chunk.length : end);
    if (bufferedBytes + piece.length > MAX_LINE) {
      await emit({ id: null, error: { code: 'EPM_ARGUMENT_INVALID', message: 'Input line exceeds 8 MiB; session closed.' } });
      pieces = []; bufferedBytes = 0; process.exitCode = 1; break input;
    }
    pieces.push(piece); bufferedBytes += piece.length;
    if (end < 0) break;
    const line = Buffer.concat(pieces, bufferedBytes).toString('utf8'); pieces = []; bufferedBytes = 0;
    if (line.trim()) {
      while (jobs.size >= 32) await Promise.race([...jobs].map(job => job.catch(() => {})));
      const job = dispatch(line); jobs.add(job);
      job.finally(() => jobs.delete(job)).catch(() => {});
    }
    start = end + 1;
  }
}
if (bufferedBytes) { while (jobs.size >= 32) await Promise.race([...jobs].map(job => job.catch(() => {}))); const job = dispatch(Buffer.concat(pieces, bufferedBytes).toString('utf8')); jobs.add(job); }
await Promise.allSettled(jobs);
await outputQueue;
client.close();
