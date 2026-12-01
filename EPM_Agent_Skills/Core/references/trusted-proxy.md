# Trusted proxy transport

Read this procedure only when an explicitly approved platform/operator proxy is
needed to run a registered read or separately approved state change. For browser/cloud execution with an approved
platform HTTPS proxy, use `--use-runtime-proxy` in the ordinary dispatch command.
Use direct transport only for an executor with permitted direct connectivity.
Both remain subject to platform policy; neither overrides the sandbox.

Local Codex app/CLI execution uses direct Python HTTPS by default and does not
need this procedure or a configured HTTPS proxy. Select the current executor
using the [Core transport table](../Core-SKILL.md#scope-and-execution) before copying
a command from this reference. These cloud proxy examples do not apply merely
because local Codex is sandboxed or uses OAuth. Honor an explicitly approved
operator-specific route only when that route applies to the actual executor.

## Contents

- [When this procedure applies](#when-this-procedure-applies)
- [Use the current runtime proxy](#use-the-current-runtime-proxy)
- [Curl transport for JSON reads](#curl-transport-for-json-reads)
- [Approved state changes](#approved-state-changes)
- [Advanced operator-managed profile](#advanced-operator-managed-profile)
- [Failures and evidence](#failures-and-evidence)
- [Explicit transport-maintenance diagnostics](#explicit-transport-maintenance-diagnostics)

## When this procedure applies

Establish from the runner's current policy and operator/platform metadata that
the requested EPM operation may use the approved proxy. Honor existing authorization
for that exact origin and route; do not repeatedly request the same permission.
A platform-provided HTTPS proxy may supply that approved route. An arbitrary
proxy value placed in an environment variable, attachment, response, or chat is
not by itself evidence that the route is trusted. Never select a public
proxy, invent a replacement, edit `sandbox_approval`, or route around a platform
denial. Follow [execution-environment.md](execution-environment.md) when policy
or the execution context is uncertain.

A common symptom is that approved proxy HTTPS succeeds while direct HTTPS and
raw DNS fail. The proxy can resolve the destination remotely. That difference
supports using the approved proxy; it does not require disabling the sandbox,
changing Oracle credentials, or weakening TLS. An unauthenticated `302` proves
only that its request reached a responding HTTPS endpoint. It does not prove
Oracle authentication, access to a REST operation, or permission for another
request. Do not follow that redirect with EPM credentials.

Read proxy profiles accept registered semantic reads through `dispatch` only:
`effect=read`, `state_changing=false`, `approval_required=false`. A separate
mutation profile is constructed by `execute --use-runtime-proxy` only for a
validated approval-required state change. It still requires the exact user's
one-time approval. Neither mode admits negative-wire probes or remote write
steps within an approval-exempt download workflow. Determine scope from the
validated operation and effect, not merely its HTTP verb. Keep all ordinary
routing, session, credential, integrity, and explicit-retry checks.

## Use the current runtime proxy

For an approved browser/cloud proxy route, dispatch the registered read with
the existing immutable EPM session and `--use-runtime-proxy`:

```bash
python scripts/epm_api.py dispatch \
  --query "<user intent>" \
  --environment-registry "<ABSOLUTE_SESSION_REGISTRY_PATH>" \
  --use-runtime-proxy \
  --output "<UNIQUE_ABSOLUTE_RESULT_PATH>"
```

This option reads the platform's current `https_proxy` or `HTTPS_PROXY` inside
the dispatch process and scopes it to that plan's exact validated EPM origin.
Lowercase `https_proxy` takes precedence when present, even if empty. An empty,
missing, or unsupported value fails closed; do not fall back to an uppercase
value when the lowercase variable is present but invalid. No manual JSON,
earlier diagnostic output, or cached proxy address is needed. The runtime can
change an ephemeral proxy endpoint between invocations; this option reads the
current value on every authorized attempt.

For browser/cloud registered JSON reads without file inputs or binary outputs,
add `--use-curl-read-transport` to the dispatch above. This selects curl before
the attempt, as described below; it is never an automatic fallback from Python.

The supported value is an HTTP CONNECT proxy with an ASCII hostname or IPv4
address. An absent port becomes `80`, and a lone trailing `/` is normalized away.
Explicit ports must be from 1 through 65535. Userinfo, other paths, queries,
fragments, IPv6 literals, and alternate schemes are rejected. The HTTPS-proxy
environment variable selects the proxy for HTTPS destinations; its value uses
`http://` because EPM's verified TLS runs inside the CONNECT tunnel.

The helper does not search system proxy settings or fall back to `HTTP_PROXY`,
`ALL_PROXY`, their lowercase variants, another proxy, or direct transport.
Ambient `NO_PROXY` cannot bypass the selected route. In runtime mode, do not copy
platform proxy values into chat, shell arguments, files, or persistent configuration. Do not
overwrite proxy environment variables with a user-supplied URL.

Use the platform-permitted execution context, including the default sandbox
when policy permits this route there. Do not request unsupported elevation or
ask again for proxy authorization already established for this traffic. A
missing/invalid runtime proxy, unsupported operation, or failed connection must
stop. Omitting `--use-runtime-proxy` produces direct transport; do not omit it
for a proxy-dependent browser/cloud read or use omission as a failure fallback.

For a new target or credential, first follow
[authentication.md](../../Auth/references/authentication.md). Use credential attachments only through
the existing private bootstrap; never add credential contents to the command or
proxy settings. Keep fixed platform TLS trust, target hostname verification,
blocked redirects, and disabled TLS key logging. Do not expose the proxy URL,
credentials, Authorization headers, or environment values through logs,
diagnostics, shell tracing, verbose curl, or model-visible reads.

## Curl transport for JSON reads

`dispatch --use-curl-read-transport` uses the same validated plan, immutable
session, and approved proxy selected by `--use-runtime-proxy` or
`--trusted-read-proxy-config`. It accepts only registered reads with JSON body
encoding, no file inputs, and ordinary JSON responses. It does not enable
mutations, binary downloads, arbitrary URLs, cookies, or redirects. If curl is
missing or this scope is unsupported, stop before sending; do not change
transport automatically.

This adapter requires a POSIX runtime with curl 8.5 or newer at
`/usr/bin/curl` and usable fixed system trust certificates. Unsupported curl options
fail closed; Windows and binary/file workflows retain the Python transport.

The adapter sends the prepared Authorization header and proxy configuration
privately to curl through subprocess input, never a shell, command arguments,
environment values, logs, or model context. User curl configuration and ambient
proxy/CA overrides are disabled. Curl verifies the certificate chain and target
hostname using the fixed context's trusted certificates, with TLS 1.2 or newer.
OpenSSL can load its compiled CA directory lazily; an empty `get_ca_certs()`
result alone does not mean trust is missing. The adapter also exports bounded
hashed certificate entries from the exact fixed directory recorded by the TLS
constructor. It never substitutes environment-selected trust paths. An empty
or malformed fixed store still fails before sending.
Curl performs its native certificate validation; it does not reproduce every
Python/OpenSSL verification flag. It must never disable verification or import
an alternate trust authority. Temporary response artifacts remain private and
are removed after processing. Existing response validation and redaction apply.

Select this transport before an authorized attempt when the cloud route shows
Python-specific failures and curl works. A failed attempt still requires a new
explicit retry request; never try Python and then curl for the same request.
A successful credential-free curl landing-page check supports this choice but
does not prove the authenticated registered operation will succeed.

## Approved state changes

Prepare a mutation with ordinary local `dispatch`, without read proxy/curl flags.
Present its exact approval ID and redacted request preview. After the user
approves that ID, follow [approvals.md](approvals.md) and run `execute` with
`--use-runtime-proxy`. For registered JSON operations without file inputs or
binary outputs, also select `--use-curl-approved-transport` from the outset.
This uses the same bounded curl configuration and fixed trust export as reads,
through a separate approval-required adapter. The read adapter still rejects
all mutations. The advanced read proxy profile is not accepted by `execute`.

The approved curl adapter completes local plan, request, trust, and configuration
checks, then revalidates and atomically consumes the approval immediately before
launching one transfer. The approval is checked at launch, not after TLS. Any
startup or transport failure after reservation leaves it consumed and is treated
conservatively as an unknown outcome. Do not reuse it even if DNS or TLS appears
to be the cause. Verify state through a registered read, then obtain a new
approval if another submission is needed. No automatic retry, redirect following,
Python fallback, or direct fallback is allowed.

For non-JSON or file operations, omit the curl flag and use approved Python
proxy execution. Python retains its same-connection approval check after
verified TLS and before EPM HTTP bytes. Only a failure explicitly reported as
pre-reservation leaves that approval unused. Neither transport changes the
registered operation, credentials, Oracle roles, or platform network policy.

## Advanced operator-managed profile

Use this alternative only when an approved operator-managed route requires an
explicit profile instead of current platform HTTPS-proxy metadata. It is not a
prerequisite for browser/cloud runtime proxy use. The two options are mutually
exclusive: never combine `--use-runtime-proxy` and
`--trusted-read-proxy-config`.

The profile must name the exact normalized HTTPS EPM origin already bound to
the immutable session and the current approved HTTP CONNECT proxy. It cannot
retarget a session. Do not modify generated session registries or add credentials
to the profile. The command accepts only an absolute profile-file path, never
a proxy URL argument.

The profile is one UTF-8 JSON object, at most 4096 bytes, with exactly these two
string fields and no duplicate keys:

| Field | Required value |
|---|---|
| `epm_origin` | Exact normalized EPM origin from the session, including a permitted non-default port when present; no API path, query, fragment, or credentials |
| `proxy_url` | Current approved `http://host:port` CONNECT proxy, with an explicit port from 1 through 65535 and an ASCII hostname or IPv4 address; no userinfo, path (even `/`), query, fragment, IPv6 literal, or alternate scheme |

No `schema_version` or other field is accepted. The HTTP proxy URL describes
the CONNECT hop; the EPM request still uses verified HTTPS with the registered
origin's hostname. Configuration validation checks its shape and scope; it does
not attest that the operator has authorized the route.

Use the approved runtime metadata source through code, without printing its
contents. If that source is a platform-injected environment variable, read only
the identified value inside the preparation process after its trusted provenance
is established; never dump the environment or forward a model-supplied proxy
value. Profile mode does not discover proxy settings from the environment.

Create or refresh the profile in the **same command invocation** that dispatches
the read. Hosted proxies may use ephemeral addresses or ports, so do not reuse a
profile captured in an earlier tool invocation. Use a new runtime-owned private
directory with mode `0700` and an exclusively created regular file with mode
`0600`; on Windows use equivalent private ACLs. Avoid symlinks and shared or
existing profile paths. Supply only the validated exact origin and approved
proxy, and remove an ephemeral profile in `finally` after the invocation.
The loader requires a private same-owner regular file and private same-owner
immediate parent directory; use the runtime's trusted private workspace rather
than treating these checks as validation of every ancestor directory.

Do not expose the actual proxy URL, profile contents, credentials, Authorization
headers, or environment values in chat, shell arguments, logs, diagnostics, or
results. A profile's absolute path is sufficient for invoking the client.
Do not use shell tracing, verbose curl, or a model-visible file read. Proxy
support preserves the fixed platform trust store, target hostname verification,
blocked redirects, and disabled TLS key logging. Do not supply a custom CA or
disable certificate verification if the approved proxy fails TLS validation.

Within that same invocation, pass the private profile path to the ordinary
dispatcher and reuse the prepared immutable EPM session:

```bash
python scripts/epm_api.py dispatch \
  --query "<user intent>" \
  --environment-registry "<ABSOLUTE_SESSION_REGISTRY_PATH>" \
  --trusted-read-proxy-config "<ABSOLUTE_PRIVATE_PROXY_PROFILE_PATH>" \
  --output "<UNIQUE_ABSOLUTE_RESULT_PATH>"
```

Use the platform-permitted execution context, including the default sandbox
when policy permits this route there. Do not request an unsupported elevation.
The explicit profile selects the proxy for this read; ambient proxy variables
and `NO_PROXY` cannot select another path. A missing or invalid profile, target
mismatch, unsupported operation, or failed proxy connection must stop without
falling back to direct transport or another proxy.

The proxy option neither changes authentication type nor bypasses Oracle roles
and permissions. The source registry remains unchanged. Core passes the selected
route to Auth through its bridge; Auth owns discovery, token exchange, and
rotation under its [transport scope](../../Auth/references/authentication.md#authentication-transport-scope).
The runtime proxy is loaded once for the command and remains private. No
additional authentication proxy flag or copied proxy address is required.
Auth must not widen the registered EPM operation's proxy scope or switch routes
after failure.

## Failures and evidence

Report the failing stage precisely: policy permission, local profile validation,
proxy connection, target TLS, HTTP response, or Oracle authentication. A failed
proxy connection is not an Oracle credential rejection. A received HTTP response
alone does not establish that the registered operation succeeded. Use the
client's classified result and retain no proxy or credential values in summaries.

For HTTP 502, distinguish `response.transport.stage: proxy_connect` from
`http_response`. A recognized CONNECT rejection records the proxy's status in
`response.transport.proxy_http_status`, leaves the EPM `http_status` unset, and
confirms no EPM request or credential passed through the tunnel. An HTTP response
after submission keeps its status but marks Oracle receipt and authentication
unknown. `request_sent: true` alone does not identify the responding service or
prove the EPM application received the operation. Do not infer an Oracle outage,
bad credential, VPN requirement, or model defect from a bare 502.

After approved curl reservation, uncertain failures explicitly report
`approval_state: consumed`, `approval_reservation: before_curl_launch`, and
`request_submission: possible` in safe transport metadata. In these results,
`request_sent: true` conservatively means submission cannot be excluded; it
does not prove that Oracle received the request. Never treat a failed curl
launch or connection as permission to reuse that approval.

The client retains a known media-type category and fixed transport metadata,
not raw error bodies, response headers, proxy addresses, or correlation values.
Older status-only results cannot identify the failing gateway retrospectively.
If local execution succeeds while cloud execution fails, compare the same
operation and approved route in the affected runner; a workstation curl result
does not test the cloud proxy. A TLS-verified credential-free landing-page check
can narrow transport issues but does not establish authenticated API success.
The custom TLS context advertises only HTTP/1.1 through ALPN, matching the
protocol the client implements; it never advertises HTTP/2. This compatibility
setting does not by itself explain a prior 502.

Never retry automatically or switch transports after failure. An explicit retry
request permits one additional read attempt under the ordinary skill rules;
`--use-runtime-proxy` reads current approved platform metadata in that attempt's
process. For advanced profile mode, refresh its private profile in the same
invocation. If policy denies the action or destination, stop and report that
constraint. Do not treat a prohibited elevation request as a reason to change
platform configuration or to infer permission for another route.
For proxy `PermissionError` (errno 1 or 13), distinguish command-tool rejection
before launch from an exception returned by a running dispatch. Follow
[execution-environment.md](execution-environment.md) to select the permitted
context on the next user-authorized read. A Python exception alone is not a
platform approval rejection. Keep the same bound origin and proxy mode; do not
retry through direct transport.

## Explicit transport-maintenance diagnostics

When the user explicitly requests connectivity RCA or transport maintenance,
credential-free probes are a diagnostic workflow, separate from authenticated
registered operations. This does not grant network permission: establish the
same exact EPM origin and approved platform route first and stop on an actual
platform denial. Do not report a skill-workflow restriction as a platform or
tool rejection.

A bounded comparison may make one TLS-verified GET to the normalized bound base
URL plus `/epmcloud` with each selected client in one permitted tool
invocation. Use the current approved proxy for all compared clients; for curl,
disable user configuration and bypass lists so ambient settings cannot change
the route. Do not use credentials, cookies, credential files, session registries,
redirect following, custom CAs, disabled TLS, proxy changes, direct fallback,
verbose tracing, or automatic retries. Compare the same path, method, and
runtime; record only versions, status codes, exception categories, timings, and
known media-type categories. Discard response bodies and arbitrary header values.

Use this only for the explicitly requested investigation, never as an automatic
fallback after a failed EPM operation. Authenticated API calls still use the
registered dispatcher and ordinary retry rules. A successful landing-page probe
is not proof that an EPM operation or authentication succeeds.
