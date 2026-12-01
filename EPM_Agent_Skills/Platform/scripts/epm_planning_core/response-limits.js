import { requestOptions } from './request-context.js';
export async function responseText(response) {
  const maxBytes = requestOptions().maxResponseBytes ?? 32 * 1024 * 1024;
  const fail = () => Object.assign(new Error('Planning response exceeds the configured byte budget.'), { code: 'EPM_RESPONSE_LIMIT' });
  const reader = response.body?.getReader();
  if (!reader) throw Object.assign(new Error('A streaming Planning response is required.'), { code: 'EPM_REQUEST_FAILED' });
  const chunks = [];
  let bytes = 0;
  try {
    if (Number(response.headers.get('content-length')) > maxBytes) throw fail();
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      bytes += value.byteLength;
      if (bytes > maxBytes) throw fail();
      chunks.push(Buffer.from(value));
    }
    requestOptions().trace?.push({ responseBytes: bytes });
    return Buffer.concat(chunks, bytes).toString('utf8');
  } catch (error) { reader.cancel().catch(() => {}); throw error; }
  finally { reader.releaseLock(); }
}
