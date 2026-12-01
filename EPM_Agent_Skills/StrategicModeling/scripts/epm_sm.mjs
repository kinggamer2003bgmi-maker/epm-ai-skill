#!/usr/bin/env node
import { pathToFileURL } from 'node:url';
import { isAbsolute } from 'node:path';
import { createSmClientLibrary, createSmConnectionProvider, SmError } from './epm_sm_core/index.js';

const args = process.argv.slice(2);
const names = new Map([['--environment-registry', 'environmentRegistry'], ['--environment', 'environmentId'],
  ['--connection-name', 'connectionName'], ['--host', 'host'], ['--python', 'pythonExecutable']]);
const options = {};
let valid = args.length % 2 === 0;
for (let i = 0; valid && i < args.length; i += 2) {
  const name = names.get(args[i]);
  if (!name || Object.hasOwn(options, name) || !args[i + 1]) valid = false;
  else options[name] = args[i + 1];
}
valid &&= ['environmentRegistry', 'host', 'pythonExecutable'].every(name => !options[name] || isAbsolute(options[name]));
if (!valid) {
  process.stderr.write('Usage: node epm_sm.mjs [--environment-registry <absolute Auth registry>] [--environment <id>] [--connection-name <name>] [--host <absolute transport module>] [--python <absolute interpreter>]\n');
  process.exitCode = 2;
} else {
  let library, provider;
  try {
    const host = options.host ? (await import(pathToFileURL(options.host).href)).default : {};
    if (!host || typeof host !== 'object' || Object.keys(host).some(key => key !== 'transport')
      || (host.transport !== undefined && typeof host.transport !== 'function')) {
      throw new Error('Host extensions may supply transport only.');
    }
    const { host: hostPath, ...configuration } = options;
    provider = createSmConnectionProvider({ ...configuration, transport: host.transport });
    library = createSmClientLibrary({ provider });
  } catch {
    process.stderr.write('SM_PROVIDER_UNAVAILABLE: Could not configure the shared Auth connection or trusted host extensions.\n');
    process.exitCode = 2;
  }
  if (library) {
    async function request(line) {
      let input;
      try {
        input = JSON.parse(line);
        let result;
        if (input.action === 'discover') result = library.discover(input.filter);
        else if (input.action === 'describe') result = library.describe(input.operation);
        else if (input.action === 'rest-operations') result = library.listRestOperations();
        else if (input.action === 'invoke') result = await library.invoke(input.operation, input.arguments,
          { traceMode: input.traceMode, clientSelectedSkill: input.clientSelectedSkill, clientSelectedGuide: input.clientSelectedGuide });
        else throw new SmError('SM_INVALID_INPUT', 'Use discover, describe, rest-operations, or invoke.');
        const output = JSON.stringify({ id: input.id, ok: true, result });
        if (Buffer.byteLength(output) > 16 * 1024 * 1024) throw new SmError('SM_OUTPUT_LIMIT', 'Result exceeds output budget; narrow the query.');
        process.stdout.write(output + '\n');
      } catch (error) {
        process.stdout.write(JSON.stringify({ id: typeof input?.id === 'string' || typeof input?.id === 'number' ? input.id : null,
          ok: false, error: { code: error instanceof SmError ? error.code : 'SM_INVALID_INPUT',
            message: error instanceof SmError ? error.message : 'Invalid request or execution failure.',
            status: error.status, authCode: error.authCode, requestSent: error.requestSent,
            authenticationRequestSent: error.authenticationRequestSent, authenticationOutcome: error.authenticationOutcome },
          executionDetails: error.executionDetails, executionTrace: error.executionTrace }) + '\n');
      }
    }
    let pending = '';
    process.stdin.setEncoding('utf8');
    for await (const chunk of process.stdin) {
      pending += chunk;
      if (Buffer.byteLength(pending) > 2 * 1024 * 1024) {
        process.stderr.write('SM_INPUT_LIMIT: Input buffer exceeds 2 MiB.\n');
        process.exitCode = 2; break;
      }
      let end;
      while ((end = pending.indexOf('\n')) >= 0) {
        const line = pending.slice(0, end).trim(); pending = pending.slice(end + 1);
        if (line) await request(line);
      }
    }
    if (!process.exitCode && pending.trim()) await request(pending);
    await provider.close().catch(() => {});
  }
}
