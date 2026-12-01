export function runtimeCapabilities(runtime = globalThis) {
  const required = {
    structuredClone: typeof runtime.structuredClone === 'function',
    AbortController: typeof runtime.AbortController === 'function',
    'AbortSignal.throwIfAborted': typeof runtime.AbortSignal?.prototype?.throwIfAborted === 'function',
    Headers: typeof runtime.Headers === 'function',
    Response: typeof runtime.Response === 'function',
    ReadableStream: typeof runtime.ReadableStream === 'function',
    TextEncoder: typeof runtime.TextEncoder === 'function',
    TextDecoder: typeof runtime.TextDecoder === 'function',
    'performance.now': typeof runtime.performance?.now === 'function'
  };
  const missing = Object.keys(required).filter(name => !required[name]);
  return { supported: missing.length === 0, required, missing,
    optional: { fetch: typeof runtime.fetch === 'function' } };
}

export function assertRuntimeCapabilities(runtime = globalThis) {
  const capabilities = runtimeCapabilities(runtime);
  if (!capabilities.supported) throw Object.assign(new Error(
    `The host runtime is missing required capabilities: ${capabilities.missing.join(', ')}. Use a compatible runtime; do not change EPM credentials.`
  ), { code: 'EPM_RUNTIME_UNSUPPORTED' });
  return capabilities;
}
