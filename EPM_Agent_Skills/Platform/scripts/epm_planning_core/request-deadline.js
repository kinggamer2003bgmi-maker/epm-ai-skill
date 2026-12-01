import { requestOptions, cancelled, throwIfCancelled, remainingMs } from './request-context.js';
export async function requestWithDeadline(execute, timeoutMs = 120000) {
  const caller = requestOptions();
  throwIfCancelled(caller.signal);
  timeoutMs = remainingMs(Math.min(timeoutMs, caller.timeoutMs ?? timeoutMs));
  const controller = new AbortController();
  const error = () => Object.assign(new Error('EPM request deadline exceeded.'), { code: 'EPM_REQUEST_TIMEOUT' });
  let rejectTimeout;
  const timeout = new Promise((_, reject) => { rejectTimeout = reject; });
  // Keep the deadline alive through streaming response consumption, not only headers.
  const abort = () => { controller.abort(); rejectTimeout(caller.signal?.reason?.code === 'EPM_REQUEST_TIMEOUT' ? caller.signal.reason : cancelled()); };
  caller.signal?.addEventListener('abort', abort, { once: true });
  const timer = setTimeout(() => { controller.abort(); rejectTimeout(error()); }, timeoutMs);
  const finish = () => { clearTimeout(timer); caller.signal?.removeEventListener('abort', abort); };
  try {
    const execution = Promise.resolve().then(() => execute(controller.signal));
    execution.then(response => {
      if (controller.signal.aborted && typeof response?.body?.cancel === 'function') return response.body.cancel();
    }).catch(() => {});
    const response = await Promise.race([execution, timeout]);
    if (!response.body?.getReader) { finish(); return response; }
    const reader = response.body.getReader();
    let streamController;
    timeout.catch(reason => { streamController?.error(reason); reader.cancel().catch(() => {}); });
    const body = new ReadableStream({
      start(c) { streamController = c; },
      async pull(c) {
        try {
          const { done, value } = await Promise.race([reader.read(), timeout]);
          if (done) { finish(); c.close(); } else c.enqueue(value);
        } catch (reason) { finish(); try { c.error(reason); } catch {} }
      },
      cancel(reason) { finish(); return reader.cancel(reason); }
    }, { highWaterMark: 0 });
    return new Response(body, { status: response.status, statusText: response.statusText, headers: response.headers });
  } catch (reason) { finish(); throw reason; }
}

// Auth bounds both the selected transport and response stream. Abort it and
// await its classified rejection so token-exchange uncertainty is not replaced
// by a generic Promise.race timeout. The generic helper above remains for
// non-Auth host work whose callbacks may ignore cancellation.
export async function requestWithAuthDeadline(execute, timeoutMs = 120000) {
  const caller = requestOptions();
  throwIfCancelled(caller.signal);
  timeoutMs = remainingMs(Math.min(timeoutMs, caller.timeoutMs ?? timeoutMs));
  const controller = new AbortController();
  let expired = false;
  const abort = () => controller.abort();
  caller.signal?.addEventListener('abort', abort, { once: true });
  const timer = setTimeout(() => { expired = true; controller.abort(); }, timeoutMs);
  let finished = false;
  const finish = () => { if (finished) return; finished = true; clearTimeout(timer); caller.signal?.removeEventListener('abort', abort); };
  const classified = reason => {
    if (expired && reason?.code === 'EPM_REQUEST_CANCELLED') {
      return Object.assign(new Error('Planning request deadline exceeded.'), reason, { code: 'EPM_REQUEST_TIMEOUT' });
    }
    return reason;
  };
  try {
    const response = await execute(controller.signal);
    if (!response?.body?.getReader) { finish(); return response; }
    const reader = response.body.getReader();
    const body = new ReadableStream({
      async pull(c) {
        try {
          const { done, value } = await reader.read();
          if (done) { finish(); c.close(); } else c.enqueue(value);
        } catch (error) { finish(); c.error(classified(error)); }
      },
      cancel(reason) { finish(); return reader.cancel(reason); }
    }, { highWaterMark: 0 });
    return new Response(body, { status: response.status, statusText: response.statusText, headers: response.headers });
  } catch (error) { finish(); throw classified(error); }
}
