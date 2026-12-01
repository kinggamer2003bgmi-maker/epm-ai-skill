# Security and isolation contract

Read for non-read operations, security reviews, or architecture changes.

## Contents

- [Live-call invariant](#live-call-invariant)
- [Knowledge isolation](#knowledge-isolation)
- [Environment and credential boundary](#environment-and-credential-boundary)
- [Non-read approval boundary](#non-read-approval-boundary)
- [Transport boundary](#transport-boundary)
- [Request safety](#request-safety)
- [Oracle response classification](#oracle-response-classification)
- [Trust boundary and limitations](#trust-boundary-and-limitations)

## Live-call invariant

Allow a live call only when:

```text
the environment comes from a private immutable generated session registry
AND the target was normalized by the narrow authentication bootstrap command
AND the authentication method and its username or refresh client/credential identity are bound to the environment
AND the credential is the exact private sibling or authoritative refresh file, and the binding key is private
AND the generated session layout, ownership, permissions, and file types validate
AND the catalog integrity manifest is valid
AND the effective business (known supplied metadata, otherwise Planning) is applicable to the selected workbook group
AND the operation, variant, method, path, parameters, and semantic effect are registered
AND the immutable plan binds the environment, catalog, credential identity, and session
AND execution still matches the current environment, catalog, plan, and session
AND every approval-required effect has an unexpired, unused approval for its exact plan and session
AND the matching Basic or Bearer header is constructed only in memory for the validated HTTPS origin
AND EPM redirects remain blocked and Auth enforces its discovery/token-origin boundary
```

Oracle EPM authenticates the account and applies its current application and
granular roles as the final authorization control.
The Planning fallback supplies missing internal routing/scoping metadata only.
It does not modify the private registry or establish the actual remote product,
and it does not require the user to supply a business process or perform product
discovery.

## Knowledge isolation

A normal request may read:

1. `references/group-index.json`;
2. `references/operation-route-index.json` only when needed for routing;
3. one selected `<group>/references/registry/.../operations.json`.

Do not enumerate or read sibling group folders. `lint` without `--group` is the
explicit full-library maintenance exception.

This is deterministic lazy-loading isolation, not an operating-system ACL. For
a hard confidentiality boundary, mount only the selected package or deploy
groups behind a remote executor.

## Environment and credential boundary

Use [Auth](../../Auth/Auth-SKILL.md) to prepare and validate the private session.
Auth owns target normalization, credential files and selected uploads, method
selection, token renewal, and credential identity. Core consumes
its [session/provider contract](../../Auth/references/session-contract.md) and
never accepts raw credentials or caller-built authentication headers.

The immutable plan stores only non-secret session-binding metadata. Use the
random session binding key to bind the environment, authentication method,
credential identity, catalog, plan, and API-required secret references. For Basic
and direct OAuth the binding covers credential state; refresh mode binds its
stable lineage rather than short-lived access-token bytes. Helper-managed
rotation preserves valid approvals. A manual refresh-token replacement requires
bootstrap and new plans/approvals. Do not store
passwords, tokens, binding keys, Authorization headers, or reusable unkeyed
credential hashes in a plan.

## Non-read approval boundary

Classify approval requirements from registered semantic policy, not the HTTP
verb or a user-facing action word. Registered reads, including list and show,
may execute immediately after all other checks pass. The registered staged
download workflow—start, status, binary fetch, and temporary-resource cleanup—is
also approval-exempt. An initial dispatch for any other non-read effect must
make no Oracle request. It creates a private approval bundle and
returns `APPROVAL_REQUIRED` with a unique `approval_request_id`, a human-readable
description, and a redacted request preview. The preview must omit passwords,
tokens, Authorization headers, binding keys, API secrets, and other secret material.
Basic approvals identify the bound username. OAuth approvals state that Oracle
resolves the principal represented by the token; never invent a username from
unverified token claims.

Execution requires explicit user approval of that exact identifier through
`execute` with `--bundle <path>`, `--approve-request-id <id>`, and the exact
`--environment-registry <session-registry.json>`. Approval expires 30 minutes
after bundle creation, is consumable only once, and is cryptographically bound
to the exact immutable plan and generated session. Reject expired, reused,
mismatched, modified, or cross-session bundles and approval identifiers. A new
dispatch must create a new approval request; no flag may bypass this boundary.

Bind the private session directory into the immutable plan and derive the
one-time approval ledger from that binding. The client must not accept a
caller-selected ledger directory. With Python transport, establish TCP and
certificate-verified TLS to the exact origin first (using an approved CONNECT
proxy when explicitly selected). On that same socket, revalidate and atomically
reserve approval before the first EPM HTTP request byte. Close without sending
if validation or reservation fails. A connection failure before reservation
leaves approval unused.

The separately selected curl approved transport has a conservative launch-time
boundary: finish local request/trust/configuration validation, revalidate the
exact approval, then atomically reserve immediately before launching its one
subprocess transfer. Approval must be valid at launch, not after the TLS
handshake. Even a process-start, DNS, proxy, or TLS failure after reservation
consumes approval. It cannot provide Python's post-handshake unused-approval
guarantee. Neither transport may remove a successful reservation. Any ambiguous
transport or response-processing failure
after reservation is conservatively an unknown outcome. An explicit Oracle
HTTP error or registered failed/cancelled response retains its normal
classification, but the approval remains consumed and no mutation is retried
automatically.

The approval boundary governs approval-required remote effects. `--force`
separately controls replacement of a CLI result artifact, while
`params.output.overwrite=true` controls a registered binary download target.
Neither is remote approval, and approval must not imply either overwrite.

## Transport boundary

Require verified HTTPS and send Auth's in-memory authorization only to the
validated EPM origin, with redirects blocked. Auth scopes any discovery and
token exchange independently through the selected permitted transport; see
[Auth transport scope](../../Auth/references/authentication.md#authentication-transport-scope).
Keep authentication values out of exceptions, previews, and response artifacts.
Use only fixed platform trust sources that cannot be selected through process
environment or request input: the CA file or directory compiled into the active
Python/OpenSSL runtime and, on Windows, eligible server-authentication
certificates from the native ROOT and CA stores. On Windows, merge both
available sources into one verified TLS context even when a compiled CA
location exists. This intentionally treats roots trusted for the executing
Windows account, including centrally managed enterprise and TLS-inspection
roots, as trust anchors.
Convert native DER certificates to PEM before loading, tolerate an isolated
malformed store entry, and fail closed unless at least one authorized trust
source loads. Ignore `SSL_CERT_FILE`, `SSL_CERT_DIR`, application-specific CA
variables, `SSLKEYLOGFILE`, and caller-selected CA bundles. Explicitly disable
TLS session-key logging on the credential-bearing context.

The explicitly selected `--use-curl-read-transport` adapter accepts registered
JSON reads through an approved proxy only. A separate
`execute --use-curl-approved-transport` adapter accepts approval-required JSON
mutations and enforces the launch-time reservation boundary above. Both exclude
file inputs and binary outputs. They export the validated fixed
context's trust anchors, including hashed certificates from its recorded
compiled OpenSSL directory that have not yet been loaded, into a private
temporary bundle for curl's native
certificate and hostname verification (TLS 1.2 or newer); it does not reproduce
Python/OpenSSL's extra verification flags. Curl configuration and ambient
proxy/CA/key-log overrides are disabled. Authorization and proxy values pass
only through private subprocess input, never shell commands or argv. Response
limits, redirect blocking, private cleanup, existing classifiers, and no-retry
behavior remain enforced. Bounded JSON responses remain in memory. CLI EPM request
and trust files use a fresh private subdirectory of the validated bound session,
independent of ambient temporary-directory settings, and are cleaned before
response delivery. Auth owns private staging and cleanup for its authentication
requests, as defined in its transport scope.
Known local preparation and cleanup failures report the
stage, allowlisted filesystem operation and error class, and numeric errno,
without paths, raw error messages, or credential values.
EPM curl preparation failure does not reserve approval; cleanup failure after
launch preserves consumed approval and an uncertain mutation outcome. Failure never
switches to another transport.

Direct transport disables environment-discovered HTTP proxies. The proxy
exception is the explicit [trusted proxy transport](trusted-proxy.md) procedure:
for approved browser/cloud egress, `dispatch --use-runtime-proxy` for reads or
`execute --use-runtime-proxy` for separately approved mutations reads current
`https_proxy` (present lowercase takes precedence, even if empty) or `HTTPS_PROXY`
in that process and binds the validated HTTP CONNECT proxy to the plan's exact
registered HTTPS origin. It does not consult system proxy discovery,
`HTTP_PROXY`, `ALL_PROXY`, or ambient `NO_PROXY`. Missing or invalid settings fail
closed. The advanced, mutually exclusive `--trusted-read-proxy-config` instead
loads a private runtime-owned profile for that exact origin and an approved
operator route; it does not discover environment proxies and remains read-only.
Distinct read and mutation profiles reject mismatched origins and semantic
effects. Neither enables negative-wire probes or approval-exempt download
steps that create or delete remote state. Never fall back to direct transport.
Proxy selection changes only the permitted
operation's route; it cannot change its registered target, method, effect, credentials,
TLS verification, redirect handling, or platform permission. Credentials remain
inside the verified HTTPS connection to the bound origin. A proxy performing
TLS inspection with a root trusted by the fixed platform trust store can inspect
that connection, so use only a route explicitly approved for this traffic.

Prefer `--use-runtime-proxy` for platform-provided proxy egress so no manual
profile, copied address, or cached port is needed. For the advanced profile mode,
create or refresh its profile from current approved operator metadata in the
same command invocation as dispatch. Keep the file mode `0600`
inside a runtime-owned `0700` directory; never expose its actual proxy URL or
contents in chat, command arguments, logs, or results. On Windows use equivalent
private ACLs. Do not reuse an expired platform proxy address or fabricate one
after a connection failure. The platform's policy remains authoritative.

For an approval-required Python request, gate the send on the connection object that
performed hostname-verified TLS; do not use a separate DNS, socket, or TLS
preflight. The gate must reserve the one-time approval after the handshake and
before the standard library writes headers or body. This preserves the exact
hostname for DNS, SNI, certificate verification, and custom allowed ports while
avoiding a time-of-check/time-of-use gap.

Authentication recovery belongs to [Auth](../../Auth/references/authentication.md#failures-and-credential-changes).
Never use its read-retry rules for a mutation. When the transport
explicitly reports a pre-submission failure and confirms the approval remains
unused, the user may correct the network context and explicitly execute the same
unexpired bundle again. Any ambiguous post-reservation transport or
response-processing failure is an unknown outcome: verify Oracle state and do
not reuse the consumed approval. A definite Oracle error remains classified but
still consumes the approval and is never retried automatically.

## Request safety

- Classify safety from the registered semantic effect, not the HTTP verb.
- Execute reads and registered download-workflow steps after private session
  validation. For every approval-required effect, require the unexpired, unused
  approval identifier for the exact plan and session before execution.
- Replacing a CLI result requires `--force`; replacing a registered binary
  download target requires `params.output.overwrite=true`, independently of
  remote approval.
- Never retry a non-read operation automatically. Treat post-submission timeouts
  and transport failures as unknown outcomes. A specifically reported
  pre-submission network failure preserves the approval for an explicit retry
  only after the network context is corrected and only while the bundle remains
  valid.
- Never invent `dryRun=true`, status endpoints, versions, or undocumented
  `/internal/` paths.
- Reject unregistered request fields and caller-supplied authentication, host,
  redirect, content-length, content-type, or method-override headers.
- Allow API-required secrets only through `EPM_API_SECRET_*`; never materialize
  registry, credential, binding-key, or TLS variables into an EPM operation field.
  Passwords/access tokens construct EPM Authorization internally; refresh tokens
  are used only in the helper's validated IDCS grant body.
- Bound ordinary JSON/text responses and stream only registered binary
  downloads.
- Keep passwords, tokens, Authorization headers, binding keys, and API secrets out of arguments,
  plans, logs, previews, and responses.

## Oracle response classification

An HTTP 401 indicates an authentication failure at the responding service;
the code alone does not identify that service or establish Oracle credential
evaluation. For a migration operation, inspect only a small bounded
JSON body for Oracle's exact insufficient-privileges envelope: status 5, the
fixed insufficient-privileges diagnostic, null items, and one same-request self
link. Preserve only those allowlisted fields and classify that exact envelope as
an `AuthorizationError`; a numeric status 5 alone, arbitrary text, malformed
JSON, a mismatched link, or any other 401 remains an `AuthenticationError`.
Apply the same strict predicate to a 2xx migration envelope. Keep the denial
nonzero, persist its safe structured response when an output path was requested,
consume any mutation approval normally, and never retry it automatically.

An HTTP 403 may indicate insufficient EPM roles, but the code alone does not
prove successful Oracle authentication or role evaluation. Preserve the safe
HTTP status and transport evidence for generic 401/403 errors while leaving
response origin and Oracle authentication unverified. Do not treat workbook applicability
as a user entitlement or weaken the operation contract to work around an Oracle
denial.

## Trust boundary and limitations

The catalog, immutable plan, API-secret references, Auth session, and executing
OS account form the local trust boundary. Auth documents its
[credential-storage limits](../../Auth/references/authentication.md#trust-limits).
The shared session is not a sandbox against another process running as the same
OS user.

The package does not map a Codex principal to the configured EPM username or OAuth subject and
does not maintain local per-user business, group, operation, or effect grants.
Do not claim those guarantees.

Identity-administration operations can affect a shared domain used by multiple
EPM business processes. Workbook applicability is routing metadata, not
object-level authorization. Use separate identity domains, Oracle roles, or an
external policy gateway when strict cross-business isolation is required.
