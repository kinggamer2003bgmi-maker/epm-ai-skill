import { spawn } from 'node:child_process';
import { createHash } from 'node:crypto';
import { lstat } from 'node:fs/promises';
import { isAbsolute, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createCookieJar } from './epm_auth_cookies.mjs';

const branded = new WeakSet();
const safeErrors = new WeakSet();
const FRAME_LIMIT = 2 * 1024 * 1024;
const workerPath = fileURLToPath(new URL('./epm_auth_node.py', import.meta.url));
const forbiddenHeaders = new Set(['authorization', 'proxy-authorization', 'cookie', 'cookie2', 'host', 'set-cookie']);
const failure = (code = 'EPM_CREDENTIAL_UNAVAILABLE', requestSent = false, authenticationRequestSent = false) => {
  const error = Object.assign(new Error({
  EPM_IDENTITY_CHANGED: 'The shared Auth identity changed; create a new domain binding.',
  EPM_REQUEST_CANCELLED: 'The request was cancelled; a submitted operation may have executed.',
  EPM_REQUEST_TIMEOUT: 'The request timed out; a submitted operation may have executed.',
  EPM_REDIRECT_BLOCKED: 'Shared Auth blocked a REST redirect.',
  EPM_NETWORK_FAILED: 'The selected transport failed; no automatic retry was performed.',
  EPM_CONNECTION_INVALID: 'Use an Auth-generated HTTPS session and a valid transport.',
  EPM_AUTH_EXCHANGE_UNCERTAIN: 'The refresh exchange may have consumed its token; preserve Auth state and do not retry it.',
}[code] || 'The shared Auth session is unavailable; no automatic retry was performed.'), { code, requestSent, authenticationRequestSent });
  if (code === 'EPM_AUTH_EXCHANGE_UNCERTAIN') error.authenticationOutcome = 'uncertain';
  safeErrors.add(error);
  return error;
};

function checkSignal(signal) {
  if (signal?.aborted) throw failure('EPM_REQUEST_CANCELLED');
}
function withAbort(promise, signal) {
  if (signal?.aborted) return Promise.reject(failure('EPM_REQUEST_CANCELLED'));
  return new Promise((resolve, reject) => {
    let settled = false;
    const abort = () => { settled = true; signal?.removeEventListener('abort', abort); reject(failure('EPM_REQUEST_CANCELLED')); };
    signal?.addEventListener('abort', abort, { once: true });
    Promise.resolve(promise).then(value => {
      signal?.removeEventListener('abort', abort);
      if (settled) { if (value instanceof Response) value.body?.cancel().catch(() => {}); return; }
      settled = true; resolve(value);
    }, error => { signal?.removeEventListener('abort', abort); if (!settled) { settled = true; reject(error); } });
  });
}
function boundUrl(raw, origin) {
  if (typeof raw !== 'string' || !raw || /[\\\x00-\x20\x7f]/.test(raw)) throw failure('EPM_CONNECTION_INVALID');
  let url;
  try { url = new URL(raw, origin); } catch { throw failure('EPM_CONNECTION_INVALID'); }
  if (url.protocol !== 'https:' || url.origin !== origin || url.username || url.password || url.hash) throw failure('EPM_CONNECTION_INVALID');
  return url;
}
function safeHeaders(value) {
  let headers;
  try { headers = new Headers(value); } catch { throw failure('EPM_CONNECTION_INVALID'); }
  for (const name of headers.keys()) if (forbiddenHeaders.has(name)) throw failure('EPM_CONNECTION_INVALID');
  return headers;
}
function workerEnvironment() {
  const result = {};
  for (const key of ['PATH', 'SystemRoot', 'WINDIR', 'HOME', 'USERPROFILE', 'TEMP', 'TMP', 'LANG', 'LC_ALL']) {
    if (process.env[key] !== undefined) result[key] = process.env[key];
  }
  return result;
}

async function boundedBytes(response, maxBytes, signal) {
  if (!(response instanceof Response)) throw failure('EPM_CONNECTION_INVALID');
  if (!response.body) return Buffer.alloc(0);
  const reader = response.body.getReader(), chunks = [];
  let bytes = 0;
  try {
    while (true) {
      const { done, value } = await withAbort(reader.read(), signal);
      if (done) break;
      bytes += value.byteLength;
      if (bytes > maxBytes) throw failure();
      chunks.push(Buffer.from(value));
    }
    return Buffer.concat(chunks, bytes);
  } finally { reader.cancel().catch(() => {}); reader.releaseLock(); }
}

class Worker {
  constructor(pythonExecutable, transport) {
    const privateStdio = process.platform === 'win32';
    this.child = spawn(pythonExecutable, ['-I', '-B', workerPath, ...(privateStdio ? ['--private-stdio'] : [])], {
      shell: false, windowsHide: true, env: workerEnvironment(),
      stdio: privateStdio ? ['pipe', 'pipe', 'ignore'] : ['ignore', 'ignore', 'ignore', 'pipe', 'pipe'],
    });
    this.input = privateStdio ? this.child.stdin : this.child.stdio[3];
    this.output = privateStdio ? this.child.stdout : this.child.stdio[4];
    this.transport = transport;
    this.sequence = 0; this.pending = undefined; this.queue = Promise.resolve(); this.buffer = Buffer.alloc(0);
    this.child.on('error', () => this.stop(failure()));
    this.child.on('exit', () => this.stop(failure()));
    this.input.on('error', () => this.stop(failure()));
    this.output.on('error', () => this.stop(failure()));
    this.output.on('data', chunk => {
      this.buffer = Buffer.concat([this.buffer, chunk]);
      if (this.buffer.length > FRAME_LIMIT) return this.stop(failure());
      let end;
      while ((end = this.buffer.indexOf(10)) >= 0) {
        const frame = this.buffer.subarray(0, end); this.buffer = this.buffer.subarray(end + 1);
        try { this.receive(JSON.parse(frame.toString('utf8'))); } catch { this.stop(failure()); }
      }
    });
  }
  write(value) {
    const frame = JSON.stringify(value) + '\n';
    if (Buffer.byteLength(frame) > FRAME_LIMIT || this.closed) throw failure();
    this.input.write(frame);
  }
  receive(message) {
    if (message?.type === 'transport' && this.pending && !this.exchange) {
      this.exchange = true;
      this.exchangeOnce(message).then(value => {
        this.exchange = false;
        if (!this.closed) this.write(value);
      }).catch(() => this.stop(failure()));
      return;
    }
    if (message?.type !== 'result' || !this.pending || message.id !== this.pending.id || this.exchange) throw failure();
    if (message.ok === true) this.pending.resolve(message.value);
    else this.pending.reject(failure(['EPM_IDENTITY_CHANGED', 'EPM_AUTH_EXCHANGE_UNCERTAIN'].includes(message.error?.code)
      ? message.error.code : undefined, false,
      this.pending.authRequestSent || message.error?.authenticationRequestSent === true));
  }
  async exchangeOnce(message) {
    const result = { type: 'transport-result', id: message.id, ok: false };
    const pending = this.pending;
    const abort = new AbortController();
    const cancel = () => abort.abort();
    pending.signal?.addEventListener('abort', cancel, { once: true });
    const timer = setTimeout(cancel, Math.min(pending.timeoutMs, message.timeoutMs || pending.timeoutMs));
    let response;
    try {
      const url = new URL(message.url);
      if (url.protocol !== 'https:' || url.username || url.password || url.hash
        || !['GET', 'POST'].includes(message.method) || !Number.isInteger(message.maxBytes)
        || message.maxBytes < 1 || message.maxBytes > 512 * 1024) throw failure();
      checkSignal(pending.signal);
      // Python OAuthTransport has already checked the exact origin, URL,
      // method, header set and form fields. This is a single raw transfer.
      response = await withAbort(Promise.resolve().then(() => {
        checkSignal(abort.signal);
        pending.authRequestSent = true;
        if (message.method === 'POST') pending.tokenRequestSent = true;
        return this.transport(url.href, { method: message.method, headers: message.headers,
          body: message.body === null ? undefined : Buffer.from(message.body, 'base64'),
          redirect: 'manual', signal: abort.signal });
      }), abort.signal);
      if (!(response instanceof Response) || response.redirected || response.url && response.url !== url.href) throw failure();
      const body = await boundedBytes(response, message.maxBytes, abort.signal);
      const headers = {};
      for (const name of ['location', 'content-type']) {
        const value = response.headers.get(name);
        if (value !== null) headers[name] = value;
      }
      return { ...result, ok: true, status: response.status, headers, body: body.toString('base64') };
    } catch { if (response?.body) response.body.cancel().catch(() => {}); return result; }
    finally { clearTimeout(timer); pending.signal?.removeEventListener('abort', cancel); }
  }
  call(action, settings, { signal, timeoutMs = 60000 } = {}) {
    const perform = () => new Promise((resolve, reject) => {
      if (this.closed) return reject(failure());
      try { checkSignal(signal); } catch (error) { reject(error); return; }
      const id = ++this.sequence;
      const cleanup = () => { clearTimeout(timer); signal?.removeEventListener('abort', cancel); this.pending = undefined; };
      const cancel = () => this.stop(failure('EPM_REQUEST_CANCELLED', false, this.pending?.authRequestSent === true));
      const timer = setTimeout(() => this.stop(failure('EPM_REQUEST_TIMEOUT', false, this.pending?.authRequestSent === true)), timeoutMs);
      this.pending = { id, signal, timeoutMs, authRequestSent: false,
        resolve: value => { cleanup(); resolve(value); }, reject: error => { cleanup(); reject(error); } };
      signal?.addEventListener('abort', cancel, { once: true });
      try { this.write({ action, id, ...(settings ? { settings } : {}) }); } catch { this.stop(failure()); }
    });
    const result = this.queue.then(perform, perform);
    this.queue = result.catch(() => {});
    return result;
  }
  stop(error = failure()) {
    if (this.closed) return;
    this.closed = true;
    if (this.pending?.authRequestSent) error.authenticationRequestSent = true;
    if (this.pending?.tokenRequestSent) error.authenticationOutcome = 'uncertain';
    this.pending?.reject(error);
    this.input.destroy(); this.output.destroy();
    this.child.kill();
  }
}

/** Authenticate only through the sibling Python Auth provider. */
export async function createAuthenticatedExecutor({ environmentRegistry, environmentId, catalogSha256,
  transport = globalThis.fetch, timeoutMs = 60000, cookiePolicy = 'disabled',
  pythonExecutable = process.platform === 'win32' ? 'python' : 'python3' } = {}) {
  if (typeof environmentRegistry !== 'string' || !isAbsolute(environmentRegistry)
    || typeof catalogSha256 !== 'string' || !/^[a-f0-9]{64}$/.test(catalogSha256)
    || typeof transport !== 'function' || !Number.isFinite(timeoutMs) || timeoutMs <= 0 || timeoutMs > 600000
    || !['disabled', 'memory'].includes(cookiePolicy) || typeof pythonExecutable !== 'string'
    || (!['python', 'python3'].includes(pythonExecutable) && !isAbsolute(pythonExecutable))) throw failure('EPM_CONNECTION_INVALID');
  for (const path of [workerPath, dirname(workerPath), dirname(dirname(workerPath))]) {
    try { if ((await lstat(path)).isSymbolicLink()) throw failure(); } catch { throw failure('EPM_CONNECTION_INVALID'); }
  }
  const worker = new Worker(pythonExecutable, transport);
  let metadata;
  try {
    metadata = await worker.call('initialize', { environmentRegistry, environmentId, catalogSha256, timeoutMs }, { timeoutMs });
    if (!metadata || typeof metadata.identity !== 'string' || !/^auth-[a-f0-9]{64}$/.test(metadata.identity)
      || metadata.catalogSha256 !== catalogSha256 || new URL(metadata.baseUrl).origin !== metadata.baseUrl) throw failure();
  } catch (error) { worker.stop(); throw error; }
  Object.freeze(metadata);
  const jar = createCookieJar();
  let closed = false;
  const active = new Set();
  const executor = {
    identity: metadata.identity, origin: metadata.baseUrl, metadata,
    async validateSession({ signal } = {}) {
      if (closed) throw failure();
      const current = await worker.call('validate', undefined, { signal, timeoutMs });
      if (current?.identity !== metadata.identity) throw failure('EPM_IDENTITY_CHANGED');
      return metadata;
    },
    async request({ url: suppliedUrl, path, method = 'GET', headers: suppliedHeaders, body, signal } = {}) {
      if (closed) throw failure();
      const url = boundUrl(suppliedUrl ?? path, metadata.baseUrl);
      if (typeof method !== 'string' || !/^(GET|HEAD|POST|PUT|PATCH|DELETE|OPTIONS)$/.test(method)) throw failure('EPM_CONNECTION_INVALID');
      const headers = safeHeaders(suppliedHeaders);
      checkSignal(signal);
      const abort = new AbortController(); active.add(abort);
      const cancel = () => abort.abort();
      signal?.addEventListener('abort', cancel, { once: true });
      let timedOut = false, sent = false;
      const timer = setTimeout(() => { timedOut = true; abort.abort(); }, timeoutMs);
      let released = false, streaming = false;
      const cleanup = () => {
        if (released) return;
        released = true; clearTimeout(timer); signal?.removeEventListener('abort', cancel); active.delete(abort);
      };
      try {
        const authorized = await worker.call('authorize', undefined, { signal: abort.signal, timeoutMs });
        if (authorized?.identity !== metadata.identity || typeof authorized.authorization !== 'string'
          || !/^(Basic|Bearer) [^\r\n]+$/.test(authorized.authorization)) throw failure('EPM_IDENTITY_CHANGED');
        checkSignal(abort.signal);
        const scope = createHash('sha256').update(metadata.identity + '\0' + authorized.authorization).digest('hex');
        // OAuth always authenticates EPM transactions with its access token.
        const useCookies = cookiePolicy === 'memory' && authorized.authorization.startsWith('Basic ');
        const cookie = useCookies ? jar.header(scope, url) : undefined;
        headers.set(cookie ? 'Cookie' : 'Authorization', cookie || authorized.authorization);
        const options = { method, headers, body, redirect: 'manual', signal: abort.signal };
        if (body?.getReader || body?.[Symbol.asyncIterator]) options.duplex = 'half';
        const response = await withAbort(Promise.resolve().then(() => {
          checkSignal(abort.signal); sent = true; return transport(url.href, options);
        }), abort.signal);
        if (!(response instanceof Response)) throw failure('EPM_CONNECTION_INVALID', true);
        if (response.redirected || response.status >= 300 && response.status < 400
          || response.url && response.url !== url.href) {
          response.body?.cancel().catch(() => {});
          throw Object.assign(failure('EPM_REDIRECT_BLOCKED', true), { status: response.status });
        }
        if (response.status === 401 || response.status === 403) jar.clear();
        else if (response.ok && useCookies && !abort.signal.aborted) jar.store(scope, url, response.headers);
        checkSignal(abort.signal);
        const safe = new Headers(response.headers);
        for (const name of ['set-cookie', 'set-cookie2', 'authorization', 'proxy-authorization']) safe.delete(name);
        let stream = null;
        if (response.body) {
          streaming = true;
          const reader = response.body.getReader();
          let controller;
          const cancelRead = () => {
            reader.cancel().catch(() => {});
            try { controller?.error(failure(timedOut ? 'EPM_REQUEST_TIMEOUT' : 'EPM_REQUEST_CANCELLED', true)); } catch {}
            cleanup();
          };
          const finish = () => { abort.signal.removeEventListener('abort', cancelRead); cleanup(); };
          stream = new ReadableStream({
            start(value) { controller = value; abort.signal.addEventListener('abort', cancelRead, { once: true }); },
            async pull(value) {
              try {
                const next = await withAbort(reader.read(), abort.signal);
                if (next.done) { finish(); value.close(); reader.releaseLock(); }
                else value.enqueue(next.value);
              } catch { finish(); try { value.error(failure(timedOut ? 'EPM_REQUEST_TIMEOUT' : 'EPM_NETWORK_FAILED', true)); } catch {} }
            },
            cancel(reason) { finish(); return reader.cancel(reason); },
          }, { highWaterMark: 0 });
        }
        const output = new Response(stream, { status: response.status, statusText: response.statusText, headers: safe });
        Object.defineProperty(output, 'url', { value: url.href });
        return output;
      } catch (error) {
        if (abort.signal.aborted) {
          const cancelled = failure(timedOut ? 'EPM_REQUEST_TIMEOUT' : 'EPM_REQUEST_CANCELLED', sent, error?.authenticationRequestSent === true);
          if (error?.authenticationOutcome === 'uncertain') cancelled.authenticationOutcome = 'uncertain';
          throw cancelled;
        }
        if (safeErrors.has(error)) throw error;
        const networkCode = [error?.code, error?.cause?.code].find(code =>
          ['ENOTFOUND', 'EAI_AGAIN', 'ECONNREFUSED', 'ECONNRESET', 'ETIMEDOUT', 'UND_ERR_SOCKET', 'UND_ERR_CONNECT_TIMEOUT'].includes(code));
        throw Object.assign(failure('EPM_NETWORK_FAILED', sent), networkCode ? { networkCode } : {});
      } finally { if (!streaming) cleanup(); }
    },
    close() { if (closed) return; closed = true; for (const abort of active) abort.abort(); active.clear(); jar.clear(); worker.stop(); branded.delete(executor); },
  };
  Object.freeze(executor); branded.add(executor);
  return executor;
}

export function isAuthenticatedExecutor(value) { return branded.has(value); }
