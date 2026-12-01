# Node domain integration

Platform and Strategic Modeling keep their JavaScript runtimes. Both consume
the sibling Auth implementation through `Auth/scripts/epm_auth_node.mjs`.
Credential loading, authentication bindings, refresh-token
discovery, device-code SSO, rotation, cache, lock and journal rules remain in
Python Auth. A completed [SSO login](sso.md) supplies the same refresh-based
`environmentRegistry`; Node domains do not handle user verification or device
codes.

## Public interface

```javascript
import { createAuthenticatedExecutor, isAuthenticatedExecutor }
  from '../../Auth/scripts/epm_auth_node.mjs';

const connection = await createAuthenticatedExecutor({
  environmentRegistry, // absolute generated Auth environments.json path
  environmentId,       // optional when the registry contains one environment
  catalogSha256,       // domain-derived SHA-256; 64 lowercase hexadecimal digits
  transport,           // trusted raw (url, fetchOptions) => native Response
  timeoutMs: 60000,
  cookiePolicy: 'disabled', // Basic may use 'memory'; OAuth always sends Bearer
  // pythonExecutable: absolute path to a selected Python 3.10+ interpreter
});
await connection.validateSession(); // local binding check; no token exchange
const response = await connection.request({
  url,                 // or root-relative path; exact bound HTTPS origin only
  method: 'GET', headers, body, signal,
});
connection.close();
```

The factory prepares an offline session binding, including for an SSO-created
session. It does not start sign-in. It returns a frozen executor
with `request`, `validateSession`, `close`, `origin`, `identity`, and `metadata`.
Metadata contains `environmentId`, `baseUrl`, `business`, `catalogSha256`, and
opaque `identity`. Named Basic sessions also include `environmentName`;
`businessDefaulted` is present only as `true` when the fallback is used.
Metadata contains no username, credential paths, tokens,
Authorization headers, refresh state, or binding keys. Each domain computes its
own catalog fingerprint and checks the returned fingerprint at registration.
When the registry has no business metadata, the consumer metadata exposes
`business: "Planning"` and `businessDefaulted: true` for internal compatibility.
A known supplied value is preserved. This fallback does not modify the private
registry and is a configuration assumption, not a discovered environment type.
No authentication or operation requires a business/app-type question or a
product-discovery step before proceeding.
For a multi-environment Basic bootstrap, choose the target by its name in Auth's
`environments` receipt mapping and pass that receipt's `environment_registry`
as `environmentRegistry`. Each returned registry contains one environment;
the optional `environmentId` is the generated internal ID, not the user's label.

`isAuthenticatedExecutor` checks a private in-memory brand. Domains reject
fabricated executors and authenticated external providers at production
registration boundaries; copying a valid executor does not copy its brand.
Trusted host extensions may supply raw transport and domain approval callbacks.
They cannot replace Auth with a `getAuthorization` callback or a preauthenticated
connection. Domain commands accept the generated registry reference, not
independent credential paths or a base-URL override.

The safe identity incorporates the environment, authentication binding and domain
catalog. Auth revalidates the private registry and credential binding before each
live request. Domains also call `validateSession` before serving cached data or
using retained approvals/proposals. Manual credential or target changes invalidate
the binding; routine refresh rotation keeps its stable identity. Validation does
not obtain an access token or make a network request.

## Transport, bodies and cookies

The selected raw transport handles both business requests and OAuth discovery
and token exchange. Python `OAuthTransport` validates each OAuth transfer before
the private callback runs: exact EPM/IDCS origin, method, headers, token form,
response limits and single-transfer rules. It never silently falls back to a
different transport. The callback must preserve verified TLS, abort and manual
redirect behavior and must never independently retry or log private data.

Business serialization stays in the domain. Auth passes the supplied request body
unchanged, including strings, URL-encoded forms, FormData and streams, and does
not force a JSON content type. It returns a streaming native Response and keeps
deadline/cancellation controls through body consumption. Domain response limits,
operation authorization, mutation approval, readback and uncertain-write handling
remain domain responsibilities.

Only the Auth-bound HTTPS origin is accepted. Caller-supplied Authorization,
Proxy-Authorization, Cookie, Cookie2 and Host headers are rejected, irrespective
of case. Business redirects are blocked. Authentication/cookie response headers
are removed before responses reach the domain. Optional Basic cookies live only
in Auth memory and are bound to executor identity, exact origin and current
authentication material. OAuth always sends its current Bearer header, including
when a caller requests `cookiePolicy: 'memory'`; cookies do not replace it.
A 401/403 clears any Basic jar. No request is automatically
replayed, including GET after cookie rejection; no auth-method fallback occurs.
The standalone Planning source's former HTTP bindings and cookie GET retry are
not supported by this integrated Auth workflow.

## Private worker and failures

The facade starts `epm_auth_node.py` with isolated Python (`-I -B`) and an explicit
installed Auth import path. Worker environment variables are limited to runtime
location, platform, home/temp and locale fields; Python/Node injection and TLS
key-log variables are not inherited. No credential value is a command argument
or environment variable. The Python executable may be selected by trusted host
configuration; the default is `python3` on POSIX and `python` on Windows.

On POSIX, bounded protocol frames use dedicated inherited pipes 3 and 4; ordinary
stdin/stdout/stderr are discarded. On Windows the facade uses child-only captured
stdin/stdout pipes because extra Node descriptors are not portable to Python's
CRT. Those private protocol streams are never forwarded to tool output, domain
results, terminals or logs; worker stderr is discarded. The Windows pipe branch
is implemented but requires validation on a Windows host. Domain bodies are never
sent through the worker protocol.

Failures expose fixed safe messages, bounded status/code information and no raw
exception text or transport payloads. `requestSent` describes only the business
request; `authenticationRequestSent` separately describes discovery/token traffic.
`EPM_AUTH_EXCHANGE_UNCERTAIN` or `authenticationOutcome: 'uncertain'` means the
single-use refresh token might have been consumed. Preserve its journal and use
the Auth recovery procedure; do not retry that token. A failed refresh does not
mean a Planning/SM business mutation was sent. Transport cancellation is bounded
even if a host callback ignores its signal, and a cancelled worker is closed.

Offline verification uses `tests/test_node_client.mjs`, `tests/cookies.test.mjs`
and `tests/test_node_bridge.py` plus the existing Auth suites. Tests use
synthetic private sessions and mocked transports; no live Oracle calls are needed.
