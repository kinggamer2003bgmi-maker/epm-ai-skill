# Oracle EPM authentication boundary

Read for session setup, credential uploads/file annotations or rotation, authentication failures,
or authentication implementation changes. Run authentication commands from `Auth/`, the directory containing `Auth/Auth-SKILL.md`.

## Contents

- [Target and session inputs](#target-and-session-inputs)
- [Method selection](#method-selection)
- [Basic configuration file](#basic-configuration-file)
- [Device-code SSO](sso.md)
- [Private credential contract](#private-credential-contract)
- [Uploaded credential attachments](#uploaded-credential-attachments)
- [Bootstrap and session handoff](#bootstrap-and-session-handoff)
- [Refresh-token lifecycle](#refresh-token-lifecycle)
- [Failures and credential changes](#failures-and-credential-changes)
- [Session validation and bindings](#session-validation-and-bindings)
- [Authentication limitations](#authentication-limitations)
- [Authentication transport scope](#authentication-transport-scope)
- [Trust limits](#trust-limits)

## Target and session inputs

Reuse non-secret values already present in the conversation and apply
[method selection](#method-selection) before requesting credentials. Ask only
for the selected method's missing inputs. Do not ask the user for an application
type or business process for authentication or an operation. `--business` is
optional for every bootstrap method and SSO login; Auth omits it from the
session when not supplied because authentication does not need a product type.
Consumers preserve known supplied metadata and use `Planning` when their
internal routing or applicability logic needs a business value and none is
available. This fallback is a configuration assumption, not remote discovery;
it does not alter the private registry. Do not infer a product from the EPM URL
or environment name, require product discovery, or defer an operation solely
because business metadata is absent.
For Basic, use the [four-field configuration file](#basic-configuration-file),
which supplies the EPM URL, environment name, username, and password together.
For OAuth file authentication, resolve an explicitly selected file annotation before
asking for another attachment; request a missing EPM base URL or the client ID
for refresh authentication. For SSO, use the configured public client and
[device-code procedure](sso.md), without requesting a credential file.
Never ask for a password, token or private
`device_code` in chat; display only the returned verification link and short
`user_code`. File-based refresh authentication discovers IDCS automatically from the normalized EPM base
URL plus `/epmcloud` and its validated redirect chain; do not ask the user to derive its
URL. Basic and supplied access-token authentication do not perform discovery.
Never ask for an environment ID, derived endpoint, cookie, or authentication header. Never derive an identity domain from the URL.

Accepted targets are recognized EPM-named subdomains of `oraclecloud.com` on
HTTPS port 443, recognized EPM-named subdomains of `ocs.oc-test.com` on any valid
HTTPS port, and label-bound `oraclevcn.com` subdomains on any valid HTTPS port.
Bootstrap removes a trailing `/epmcloud` landing path and explicit `:443`; it
preserves other valid ports for OCS test and VCN targets. Do not broaden the
allowed host families using chat or process-environment values.

## Method selection

Select [Device Code SSO](sso.md) automatically when the user supplies `client_id`
and either `serviceInstanceID` or an EPM resource `scope`, even without saying
"SSO". An explicit file-based method or selected credential file/attachment
takes precedence; preserve the file modes below. If only part of the SSO
configuration is supplied without a file-based selection, ask for the missing
SSO inputs rather than a password or token file. Reuse an existing usable session
for the same target and credentials before starting another login.

For inferred or explicit SSO, follow [device-code SSO](sso.md). It creates a
refresh-based session after user verification and bounded token polling. This
separate network login saves the initial refresh and access tokens privately;
file and attachment bootstrap modes below remain offline. Do not switch methods
after a failure unless the user requests it.

For Basic, pass the selected four-field file to `--basic-config-attachment`, or
use `--basic-config-file` for an ordinary private path. The helper reads its
configuration and password privately; do not extract the fields into model context.

When the user selects a file without naming an authentication method, use the
[private Basic inspection command](#basic-configuration-file) before requesting
a URL or username. A valid four-field file selects Basic by its explicit labels;
the user need not separately say "Basic". Explicit OAuth, token, client-ID, or
SSO inputs bypass this Basic inspection and keep the existing method selection.

For OAuth file-based authentication, use `scripts/epm_auth.py bootstrap` with the EPM URL and
credential-file metadata. For one unlabeled raw private file, pass `--credential-file`;
for an explicitly supplied upload or selected file annotation, use `--credential-attachment` as described
below. A username selects Basic, a client ID selects OAuth refresh authentication,
and neither selects a supplied OAuth access token. The helper validates credential
content privately before creating a session. Never infer the method from a filename, extension, or parent
directory, or ask for a username simply because a file is not named "token".
Extensionless credential files follow the same rules as files with extensions.

Respect an explicit password/Basic description: use the Basic configuration
file workflow instead of treating that file as OAuth. Existing callers that
already provide a raw password file and username remain compatible; do not
request that older format for new Basic setup. Respect an explicit refresh-token
description: request the client ID for a raw file rather than treating it as an access
token. Explicit token/OAuth inputs must not be combined with a username or
password file. Within `bootstrap`, a client ID is accepted only with a
refresh-token source, including a generic credential file or selected attachment
used as that source. If inputs conflict or multiple files
have no clear selection, clarify and pass only the chosen method's inputs.
Content alone cannot reliably distinguish an opaque token from a password;
syntactic validation is not proof of type, token authenticity, or authorization.
Keep all content inspection inside the private helper, never in model context.

Direct OAuth uses the supplied access token as `Authorization: Bearer <token>`
and needs no client ID. Refresh OAuth takes the raw refresh token from its file
and the client ID from chat, exchanges them for an access token, and persists
each replacement refresh token. Neither mode requires an EPM username, password,
or interactive login. Accept opaque access tokens and JWTs. Oracle verifies user
context, resource, scope, expiry, and roles; do not decode claims to invent an
Oracle username.

[Oracle OAuth documentation](https://docs.oracle.com/en/cloud/saas/enterprise-performance-management-common/prest/authentication_oath.html)
describes access-token use, the refresh-token request, and saving each replacement
refresh token. The token must be issued for the target EPM resource. The supported
exchange uses the public-client form in
[Oracle's refresh grant documentation](https://docs.oracle.com/en-us/iaas/Content/Identity/api-getstarted/RefreshGT.htm):
`grant_type=refresh_token`, `client_id`, and `refresh_token`, without a client secret. [Oracle Basic documentation](https://docs.oracle.com/en/cloud/saas/enterprise-performance-management-common/prest/authentication_overview.html)
describes username/password authentication.

## Basic configuration file

For Basic Auth, tell the user: **Put this content in a file, upload it to the
agent and start the conversation.**

```text
EPM Environment URL: <url>
EPM Environment Name: <name>
Username: <username>
Password: <password>
```

Use the four labels exactly as shown, one per line; replace the placeholders in
the file. The [single-environment example](../examples/basic-config.example.txt)
contains the same template. Repeat the complete block for each environment:

```text
EPM Environment URL: <url>
EPM Environment Name: epm1
Username: <username>
Password: <password>

EPM Environment URL: <url2>
EPM Environment Name: epm2
Username: <username2>
Password: <password2>
```

The [multiple-environment example](../examples/basic-config-multiple.example.txt)
can be extended with more blocks. Blank lines between complete blocks are
optional. Each block must contain all four fields before the next block starts.
Names can be arbitrary labels such as `epm`, `epm1`, `epm2`, or `Finance Test`.
They must be nonempty and unique after trimming surrounding whitespace;
comparison and later selection are case-sensitive. A name is not an application
type or an internal environment ID. The helper validates all blocks before
creating any sessions, including when selecting just one environment. Incomplete
blocks and duplicate names fail with safe errors that do not include passwords.
Do not request application type, business process, a separate username, or a separate password
file. Never ask the user to paste the completed file into chat.

Resolve the selected file using the [attachment procedure](#uploaded-credential-attachments)
and keep its contents inside the helper. If the selected file has no explicit
authentication method, inspect it offline using its exact runtime path:

```bash
python scripts/epm_auth.py inspect-basic-config \
  --basic-config-attachment "<ABSOLUTE_RUNTIME_BASIC_CONFIG_PATH>"
```

This requires no business routing and returns only validated non-secret
metadata for a recognized Basic file: `environment_count` and an `environments`
mapping keyed by the supplied names, with each environment's URL, name, and
username. A single environment also retains the existing top-level metadata
fields. Use that metadata without asking the user to repeat it. A recognizable
malformed Basic configuration remains a Basic validation error; request a corrected
four-field file without exposing its contents. If the helper returns
`basic_config_detected: false`, continue the existing raw-file method selection.
This offline classification is not a retry or fallback after authentication.
Never inspect explicit OAuth/SSO sources through this Basic-only command.

Create the Basic session or sessions directly:

```bash
python scripts/epm_auth.py bootstrap \
  --basic-config-attachment "<ABSOLUTE_RUNTIME_BASIC_CONFIG_PATH>"
```

For an explicitly supplied ordinary private local file, use
`--basic-config-file "<ABSOLUTE_PRIVATE_BASIC_CONFIG_PATH>"` instead in either
command. For one environment, bootstrap returns the existing single-session
receipt and selects that environment automatically. For multiple environments,
it creates a separate private session per block and returns
`state: "SESSIONS_CREATED"`, `environment_count`, an `environments` mapping from
names to individual session receipts, and `environment_selection_required: true`. Preserve this
mapping so subsequent requests use the right credentials.

When setup is requested for only one environment, add
`--environment-name "<EXACT_ENVIRONMENT_NAME>"` to create only that environment's
session. If the user asks to set up all environments and names one for a later
operation, create all sessions and retain that named target for the operation.
Selection uses the trimmed, case-sensitive name. Without this selector,
a multi-environment file never silently selects its first block. If the request
does not establish a target, ask which environment to use before a domain request.

The optional `--business` argument remains compatible with callers that already
have a trusted routing value. For a multi-environment file, it requires an
explicit `--environment-name` so one value cannot be applied to potentially
different products. Omit it when unresolved; this never blocks authentication
setup. Keep parsing inside the helper, and return only safe receipts and session
handles.

## Private credential contract

Never request or use secret values pasted in chat. Bootstrap accepts a private-file
path or the runtime path of an explicitly supplied credential attachment or selected file annotation; later
domain commands accept only the returned environment registry as the session
handle. SSO login takes non-secret client configuration; its polling and local
recovery commands take the returned private transaction-directory reference. Passwords, tokens, headers, and binding keys must stay out of
command arguments, environment variables, plans, approvals, logs, and results.
The short SSO `user_code` and validated verification URL are intended for display; the private `device_code` and raw
authorization/token responses remain inside Auth.

For `--basic-config-file`, `--credential-file`, `--password-file`, `--access-token-file`,
and `--refresh-token-file`, require an
absolute path to a bounded, nonempty, private regular file. Open it without
following symlinks and validate metadata from the open descriptor.
On POSIX require the current owner and no group or other access. On Windows use
NTFS with an ACL limited to the current user. A refresh-token source and its
parent directory must also be same-owner, writable, and not writable by group or
other users to support atomic token replacement and adjacent cache/lock files.

For Basic, preserve the exact `username` or `identitydomain.username`; never
derive a domain from the URL. Raw password-file trailing whitespace and line
endings are removed, preserving the existing behavior.

For a raw access- or refresh-token file, require one token with an optional final LF
or CRLF. Reject a `Bearer ` prefix, JSON wrapper, embedded line endings, and
whitespace inside the token. Access tokens must follow Bearer-token syntax;
refresh tokens may contain visible ASCII opaque-token characters, including
`%`, `&`, and `:`, which the helper safely form-encodes for IDCS. Validation is
syntactic; do not require JWT structure or locally claim the token is authorized.

All modes preserve the target and file controls in
[Session validation and bindings](#session-validation-and-bindings), and the
[TLS/transport boundary](#authentication-transport-scope). Bootstrap creates a new private session containing:

- `environments.json`: normalized origin, optional known `business`, and `auth_method`;
  Basic configuration sessions also preserve `environment_name`. Only
  Basic includes a username. Refresh OAuth also records `grant_type`, `client_id`,
  the authoritative refresh-file path, and its stable credential identity;
- `password.secret` for Basic or `access-token.secret` for direct OAuth;
- a durable `refresh-token.secret` only when a refresh credential was imported
  from an attachment; direct refresh sources remain at their supplied path; and
- a random private `binding.key`.

Create session files exclusively. Never store a token, password, or constructed
header in the registry. Keep its refresh source path in the private registry
because future exchanges must update that same authoritative file. Windows sessions default to
`%LOCALAPPDATA%\OracleEPM`. SSO creates a durable refresh credential and
seeds its access-token cache under an explicit persistent session root; see
[SSO storage](sso.md#storage-and-recovery). Keep the existing ownership and
private-file checks.

## Uploaded credential attachments

This procedure accepts newly uploaded credentials and explicitly selected
`@file` annotations or Library files, including extensionless files.
Selection supplies the credential source for this task; it does not change the
authentication method or grant network access. A displayed mention alone is
not evidence that the file is missing: inspect its runtime-provided binding.

1. Resolve the selected file from the current message's attachment/annotation
   metadata or the platform's supported file-reference resolver. Preserve its
   exact file identity; a label such as `@file` is not a filesystem path.
   If more than one credential file is bound and the user's selection is
   ambiguous, ask which file to use without opening their contents.
2. Use the exact readable absolute path exposed for that file. If metadata
   instead supplies a file ID or handle, use an available, permitted tool that
   materializes that exact file into the runtime and returns a local path
   without exposing its contents. Use only the returned path. Do not invent a
   resolver, download URL, or upload location. A reference to an ordinary local
   private file uses `--basic-config-file` for Basic configuration or
   `--credential-file` for existing raw-file modes, with strict ownership checks.
3. For a Basic configuration upload or materialized Library file, pass that
   path to `--basic-config-attachment`. For existing raw-token attachment
   modes, pass it to `--credential-attachment`. Do not reject it solely because it came
   from a file annotation rather than a fresh upload, or because the platform
   owns the source. Never print, preview, retrieve text snippets, or read its
   contents into model context; bootstrap handles the bytes privately.

Do not search the filesystem or Library by filename, choose an unrelated saved
credential, or reconstruct a secret from a text extraction. A cloud execution
workspace cannot read a local Mac path such as `/Users/...`. If only literal
`@file` text is present with no bound file, or no permitted way exists to
materialize the bound file privately, explain that exact limitation and request
an attachment or accessible private path. Ask only after checking the exposed
reference metadata/capabilities. Do not ask the user to change cloud ownership
or repeat an already usable attachment. A skill cannot grant missing platform
file access.

For Basic, use the [configuration-file command](#basic-configuration-file).
Pass a selected raw-token attachment directly to its dedicated bootstrap option:

```bash
python scripts/epm_auth.py bootstrap \
  --epm-base-url "<EPM_BASE_URL>" \
  --credential-attachment "<ABSOLUTE_RUNTIME_CREDENTIAL_PATH>"
```

Use neither username nor client ID for an access-token attachment. Add
`--client-id "<CLIENT_ID_FROM_CHAT>"` for a refresh-token attachment. Existing
raw-password callers may still add `--username "<USERNAME>"` for compatibility.
This option is mutually exclusive with every other
credential-file option. Use it only for
an upload or runtime file annotation explicitly selected by the user, never as a silent fallback after
an ordinary private path fails its ownership or permissions checks.

The importer accepts a readable, bounded, nonempty regular runtime attachment without
requiring its source owner or permissions to match the runtime. It rejects
symlinks and privately copies the bytes to a runtime-owned file (`0600` in a
`0700` directory on POSIX). On Windows, it uses the existing session-root flow
and inherited ACLs; that NTFS root must already have the current-user-only ACL
required above. The copy passes through the unchanged bootstrap checks. The intermediate copy is removed
on success or failure; the source file is not modified. No secret content
is printed. For refresh mode, the session retains a writable `refresh-token.secret`
and uses it for all rotations. The original upload becomes stale after the first
exchange: reuse the returned session and never import that original token again.
For reuse across restarts, choose a persistent private directory with
`--session-root "<ABSOLUTE_PRIVATE_SESSION_ROOT>"`; the default POSIX temporary
session location can be removed by the OS. Preserve the registry, binding key,
authoritative refresh file, and adjacent sidecars together. Import success
establishes neither token validity nor Oracle authorization.

## Bootstrap and session handoff

For Basic, use the [four-field configuration file](#basic-configuration-file).
For an unlabeled raw file with any name, use the generic input. With neither username
nor client ID it is an access token; add `--username "<USERNAME>"` for Basic or
`--client-id "<CLIENT_ID_FROM_CHAT>"` for a refresh token:

```bash
python scripts/epm_auth.py bootstrap \
  --epm-base-url "<EPM_BASE_URL>" \
  --credential-file "<ABSOLUTE_PRIVATE_CREDENTIAL_FILE>"
```

The following explicit inputs remain supported. None requires `--business`.
Existing callers may supply a known value from trusted environment/task context.
Auth leaves an omitted value absent; consumers use the Planning fallback only
where an internal business value is needed.

Basic configuration upload:

```bash
python scripts/epm_auth.py bootstrap \
  --basic-config-attachment "<ABSOLUTE_RUNTIME_BASIC_CONFIG_PATH>"
```

OAuth 2 with a supplied access token:

```bash
python scripts/epm_auth.py bootstrap \
  --epm-base-url "<EPM_BASE_URL>" \
  --access-token-file "<ABSOLUTE_PRIVATE_TOKEN_FILE>"
```

OAuth 2 with refresh-token rotation:

```bash
python scripts/epm_auth.py bootstrap \
  --epm-base-url "<EPM_BASE_URL>" \
  --client-id "<CLIENT_ID_FROM_CHAT>" \
  --refresh-token-file "<ABSOLUTE_WRITABLE_PRIVATE_REFRESH_TOKEN_FILE>"
```

`--token-file` aliases `--access-token-file`. The helper infers the method;
optional `--auth-method basic|oauth2` must match the inputs.
Pass exactly one of `--basic-config-file`, `--basic-config-attachment`,
`--credential-file`, `--credential-attachment`,
`--password-file`, `--access-token-file`, or `--refresh-token-file`.
A filename never overrides these inputs. Both OAuth modes use `auth_method=oauth2`;
refresh mode also uses `grant_type=refresh_token`.
`scripts/epm_basic.py bootstrap` remains compatible for existing Basic callers.

Bootstrap makes no network request and returns no secret values. Its success
confirms local session creation; Oracle checks authentication on the registered
request. The returned `oracle_authentication: "not_checked"` and
`request_sent: false` describe bootstrap only. Say "local credential session
created", not "authenticated session", until a remote response supports that
claim. Return the selected environment's absolute registry path as the session handle to the domain
skill. For Core requests, follow [Core's fast path](../../Core/Core-SKILL.md#ordinary-request-fast-path)
from `Core/`; Auth does not dispatch a domain operation on its own.

For a multi-environment Basic file, keep the returned name-to-receipt mapping
and select a target as described in [Basic configuration file](#basic-configuration-file).
Never pass a different environment's session merely because it was returned first.
Missing business metadata does not block authentication or an operation.
Consumers use supplied known metadata when available, otherwise the Planning
fallback where routing or applicability needs a value.

The domain validates its operation, plan, and any required approval before
requesting a live authentication header. Auth loads only the bound method's
private credential and key, using the exact authoritative path and sidecars for
refresh credentials. It never consults another session or ambient credentials.
Normal refresh rotation preserves the stable credential identity and existing
approvals; manual credential replacement requires fresh bootstrap, plans, and
approvals. See the [session contract](session-contract.md).

Existing private sessions retain their current data layout. Catalog changes
invalidate saved plans and approvals; prepare new plans through the domain skill.

## Refresh-token lifecycle

The helper performs the following only when a registered request is ready for
live execution, after local validation and any required approval checks. Bootstrap
and local planning/approval validation do not send authentication requests.
Explicit SSO login separately performs device authorization and bounded polling.
Its first EPM request reuses the cached initial access token while usable.

1. Lock the authoritative refresh-file path across cooperating processes and
   reuse an unexpired cached access token when it is outside the renewal margin.
   The cache is bound to the EPM origin, client ID, and credential identity.
2. When an exchange is needed and no validated IDCS origin is cached, send a
   credential-free HTTPS GET to the normalized EPM base URL plus `/epmcloud`.
   Follow only bounded, validated same-origin redirects until the redirect
   identifies a validated IDCS origin.
   Never send EPM credentials, cookies, or a refresh token during discovery, and
   never guess the identity domain from the EPM hostname.
3. When renewal is due, read the latest token from that path and post the
   URL-encoded form `grant_type=refresh_token`, `client_id`, and `refresh_token`
   to the discovered origin's `/oauth2/v1/token`. Keep the body and raw response
   inside the helper. The token POST requires verified HTTPS and never follows
   redirects.
4. Persist every returned valid replacement `refresh_token` atomically before
   using the new access token. Require a usable Bearer access token and a positive
   `expires_in`; cache the access token with its expiry. A malformed response or
   failed persistence stops execution rather than using a possibly consumed token.
5. Before each outgoing EPM request, renew once when
   `now >= expires_at - min(60 seconds, 0.10 * expires_in)`. For a 3,600-second
   lifetime, the renewal threshold is 3,540 seconds after issuance. TTL comes from
   the response, not a decoded JWT or an assumed fixed lifetime.

The helper maintains private adjacent `<refresh-file>.oauth-cache.json`,
`<refresh-file>.oauth-inflight.json`, and `<refresh-file>.oauth-lock` artifacts.
The cache contains credentials and must never be read into model context. Do not
hand-edit or delete sidecars to bypass a stopped exchange. A process lock and
in-flight marker guard a single-use token against concurrent or ambiguous reuse;
independent scripts or separate copies of the same token are not coordinated.
Give those callers independent refresh tokens or one shared supported token store.

Browser proxy/curl transport preserves this sequence. It scopes discovery GETs
to the exact bound EPM origin, validates each redirect privately, and scopes
the token POST to the exact discovered/cached Oracle IDCS origin at
`/oauth2/v1/token`. No EPM Authorization header or cookie is sent during discovery
or token exchange. Curl uses fixed verified TLS and bounded responses. Trust
files use a fresh private subdirectory of the validated authoritative refresh
file's parent, revalidated before each transfer, without ambient staging fallback.
The token form passes through private subprocess input, never a temporary file.
Curl does not retry or follow redirects automatically. Cleanup failures are
reported safely without discarding a usable token response or preventing durable
rotation. The rotation journal is durable before the token POST. After an
uncertain exchange, retain the journal and never replay the token, even if the
EPM API was not reached.

A failure marked `transport.stage: oauth2_discovery` reports the safe HTTP
status when one was received. Local staging failures identify
`failure_source: local_runtime`, the preparation operation, and an exception
category and errno when available. Transport failures expose only safe error
categories, never raw messages, file paths, or redirect query strings.
A 502 or a response without a usable redirect
does not establish that Oracle identity is misconfigured or credentials are
revoked. Discovery may have sent credential-free GETs, but token exchange and
the EPM API call have not begun. Preserve the session after such a failure;
do not reimport an older refresh attachment to retry. A later explicit attempt
uses the latest durable credential state and the correctly selected route.

If a replacement token was journaled before a local persistence interruption,
the helper can finish that rotation locally without replaying the old token.
Keep the journal intact for recovery. A response with a usable replacement but
invalid access-token metadata still saves that replacement before stopping;
reuse the session for the next explicitly requested attempt when the helper
confirms the new token was saved safely.

No timer or background job runs while a session is idle. The next authorized
request checks TTL and renews on demand; a refresh token that has itself expired
requires fresh SSO or a fresh token file through the selected authentication
flow. There is no refresh-and-retry of a failed EPM request.
An exchange failure stops the current request. A retained in-flight marker after
an ambiguous exchange blocks later reuse because IDCS may already have consumed
the old token. Follow recovery below rather than rerunning the exchange.

## Failures and credential changes

If the initial target DNS lookup fails (for example, `Temporary failure in name
resolution`), that attempt did not reach Oracle or evaluate the credential.
Do not treat it as a rejected token or request another upload solely for that
error. DNS errors alone do not distinguish a temporary resolver failure,
incorrect hostname, runtime network restrictions, a direct/proxy transport
mismatch, or a private network target. If approved proxy HTTPS succeeds while
direct HTTPS or raw DNS fails, the proxy can resolve the target remotely. Use
`--use-runtime-proxy` on an authorized browser/cloud read attempt rather than
assuming a VPN is missing. See [Core transport procedure](../../Core/references/trusted-proxy.md).

Browser Work uses a cloud executor's DNS and network, independent of the user's
Mac/Windows browser and VPN. If independent evidence confirms the endpoint
requires corporate/VPN access, local Codex on the connected computer can have a
network path that cloud Work
does not. Use an executor with that access or an organization-approved
integration; the skill cannot add VPN connectivity. Cloud code/shell internet
access is a separate workspace setting and does not supply a corporate route.
See [OpenAI's execution and network guidance](https://learn.chatgpt.com/docs/enterprise/chatgpt-work-overview).
Do not automatically retry. An explicit retry of the registered read uses the
existing usable session unless the user requested a new one; a DNS failure by
itself does not call for credential rotation or a fresh bootstrap.

Report credential rejection without automatically retrying or switching
methods. For Basic troubleshooting beyond an explicitly requested attempt,
verify the exact EPM URL and username, confirm the account is allowed to use
password-based REST access, and confirm its required EPM roles and private
configuration-file setup. Accounts requiring MFA for Basic REST access cannot use
that flow; do not attempt an interactive browser workaround. For OAuth,
a 401 may mean an expired or invalid token, missing user context, or the wrong
EPM resource. In direct access-token mode, obtain a fresh access token outside
the skill when needed. In refresh mode, TTL renewal occurs before a request;
a rejected EPM request is never automatically replayed.

For refresh-grant rejection, a missing replacement token, or an unresolved
in-flight exchange, stop. Report sanitized error metadata without the response
body or tokens. If a usable replacement was durably saved, preserve it and reuse
the session only for a new explicitly requested attempt. An ambiguous exchange may have consumed the token even if no
response arrived; do not resend that token, re-import an old upload, or clear
its marker to force reuse. If no usable replacement can be recovered locally,
complete fresh device-code SSO for an SSO session, or obtain a fresh valid
refresh token in a private file and bootstrap again for a file-based session. For routine session continuation, use the latest durable
file or existing registry. A manually replaced source token creates a new
credential identity on bootstrap and requires new plans and approvals.

For Basic and direct access-token mode, each explicit user request to retry a
read authorizes one fresh-session attempt after a credential rejection, using
the previously supplied exact EPM URL, optional known business, selected source
path, and Basic username when applicable. Preserve the selected environment name
when the source contains multiple Basic blocks. Dispatch
once with the new returned registry and a new result path. The source path and
timestamp may be unchanged; do not require proof that credentials or account
state changed, or compare secrets to decide whether that retry is allowed.
Stop after the attempt. An ordinary missing or insecure source file requires a
usable private credential-file path. For an explicitly supplied upload or selected file annotation, follow
[Uploaded credential attachments](#uploaded-credential-attachments) and preserve
its source type when creating a new session; never reuse the deleted intermediate
copy. File import failures occur before Oracle authentication.

Preserve the exact migration insufficient-privileges envelope classification
and safe-response allowlist in [Core security contract](../../Core/references/security.md). A generic 401 reports
an authentication failure, but does not establish which service responded or
whether Oracle evaluated the supplied credential. A generic 403 likewise does
not prove successful Oracle authentication or a particular role denial. Retain
the sanitized status and transport evidence; do not claim a password/token was
wrong, expired, or revoked from the HTTP code alone. Neither status justifies
weakening the contract. Never automatically retry a state-changing request;
check Oracle state after an uncertain submission outcome.

Manual credential replacement or a changed client ID requires a new session,
plan, and approval where applicable. Routine helper-managed refresh rotation
retains the stable credential identity, so the existing session and unexpired
approval remain usable. Do not hand-edit generated registries, keys, or token
sidecars. Only the helper updates the authoritative refresh token and cache.

## Session validation and bindings

Do not ask the user to invent an `environment_id` or supply an application type.
Basic bootstrap accepts the four-field configuration file through
`--basic-config-file` or `--basic-config-attachment`. The environment name labels
the environment, is retained as `environment_name`, and does not replace the
generated internal ID. Other bootstrap
modes accept the EPM base URL and a private credential-file path or an
explicitly supplied upload or selected runtime file annotation. `--credential-file` or
`--credential-attachment` plus username selects Basic, plus client ID selects
OAuth refresh authentication, and alone selects an OAuth access token after
private syntax validation. Filenames do not select
the method. Content alone cannot prove whether an opaque string is a password or
token; explicit method/file-purpose inputs take precedence and conflicts fail
closed. Never expose file contents to the model to classify them.
Direct OAuth uses a supplied access token; refresh OAuth uses a supplied
refresh-token file and chat-provided client ID to obtain access tokens. Neither
requires an EPM username, password, or browser login. Multiple credential
sources must be resolved to one before bootstrap. A single Basic configuration
file can contain multiple complete environment blocks. Bootstrap validates all
blocks first, then generates an opaque internal ID and a separate one-entry
private registry inside a same-owner `0700` session directory for each selected
environment. Choose the correct returned session by environment name before
dispatch; dispatch auto-selects the single record within that session. Optional
business metadata may remain absent in the private registry; consumer routing
uses Planning where a value is needed.

A direct private source credential file must be an absolute-path, same-owner regular file with
no group or other access. For refresh mode, require a writable private source
file and writable same-owner parent directory without group or other write
access for atomic replacement and adjacent sidecars. Open it without following symlinks, validate metadata
from the open descriptor, apply a strict size bound, read it without logging,
and close it. Do not accept a password or token value through chat, a command argument,
an environment variable, standard input to dispatch, or a URL.

The explicit `--basic-config-attachment` and `--credential-attachment` boundaries permit importing a user-supplied
upload or materialized Library file whose owner or permissions differ from the
execution user. The caller must resolve the user's selected attachment or file
annotation from runtime-provided metadata, not filename search or credential
inspection. Any materialization must preserve the selected file identity and
keep its contents out of model context. A name-only mention is not a bound file.
It must not use this option to bypass rejection of an
ordinary private path. The importer still requires an absolute, readable,
bounded, nonempty regular file without following symlinks. It creates a
runtime-owned private intermediate copy, then invokes the same private-file and
credential validators as direct bootstrap. The intermediate file and directory
are removed on success or failure; the source upload is unchanged. Refresh
imports retain a durable private `refresh-token.secret` in the generated session;
subsequent exchanges rotate that file, and the original upload becomes stale.
No secret values
pass through model context, arguments, logs, or results. See
[Uploaded credential attachments](#uploaded-credential-attachments)
for the cloud workflow. Direct private-file and generated-session checks remain
unchanged.

On Windows, POSIX ownership and mode bits are unavailable. Store the credential
file on NTFS with an ACL limited to the current user, and use the default
`%LOCALAPPDATA%\OracleEPM` root (or an equivalently private NTFS
`--session-root`) for generated sessions. Do not use FAT/exFAT volumes for
session or credential artifacts.

Bootstrap copies a Basic password or direct access token into a newly created
private sibling file and creates a separate random private binding key. It must
not overwrite an existing session path. Use `password.secret` for Basic and
`access-token.secret` for direct OAuth. Direct refresh-file mode instead binds
the authoritative supplied path so each exchange updates the original file;
attachments use the durable session copy. Refresh bootstrap initializes or
validates its private sidecar state locally without consuming the token.

The private registry contains normalized base URL and authentication method,
plus `business` only when known. Basic configuration sessions preserve
`environment_name`; only Basic includes a username. Refresh OAuth additionally records
`grant_type=refresh_token`, `client_id`, authoritative `refresh_token_file`, and
stable `credential_id`. Never include token bytes, passwords, binding keys, or
constructed Authorization headers in the registry. Raw token files must contain only
token text with an optional final line ending; reject a Bearer prefix, JSON, or
embedded whitespace.

Keep only the returned registry path as the session handle. Planning, dispatch,
and execution accept that path and validate its exact sibling files and, in
refresh mode, the bound authoritative source and adjacent sidecars. Revalidate
ownership, private permissions, directory, regular-file type, and expected
identity. Linked, permissive, malformed, or manually replaced credentials fail
closed without consulting ambient state.

Only authentication setup (`bootstrap` or SSO `login`) may accept an EPM URL
or client configuration; domain commands accept the generated registry. Basic
username and supplied refresh-file path remain bootstrap inputs. It allows recognized
EPM-named subdomains of `oraclecloud.com` on HTTPS port 443, recognized
EPM-named subdomains of `ocs.oc-test.com` on any valid HTTPS port, and
label-bound subdomains of `oraclevcn.com` on any valid HTTPS port. It normalizes
a trailing `/epmcloud` and explicit `:443` away. For OCS test and VCN targets,
it preserves any other valid port in the bound origin; Oracle Cloud targets
remain 443-only. It rejects embedded credentials,
queries, fragments, encoded or other paths, unsupported ports, DNS-family
lookalikes, IP literals, and other hosts. Never let chat input or process
environment alter the target-host policy, TLS behavior, redirect policy, HTTP
method, or constructed `Authorization` header.

Every live generated environment must register:

- the exact normalized EPM base URL;
- the selected authentication method; and
- the exact supplied EPM username for Basic only; or
- the supplied client ID, refresh-file path, grant type, and stable credential
  identity for refresh OAuth.

The canonical EPM business process is optional session metadata. Domains retain
a known supplied value and use Planning when internal routing or applicability
needs a value that is absent. The fallback does not mutate the registry or claim
the environment was discovered to be Planning. No business/app-type question or
product-discovery prerequisite is needed. A supplied value must still be valid,
and changing routing metadata requires new domain plans and approvals where
applicable.

Bootstrap validates the target and local session boundary only. It does not send
an EPM operation, validate the credential remotely, or prove that a deployment
administrator pre-approved the chosen pod. Oracle verifies the credentials on
the first request. Use a persistent administrator-curated target registry or an
external policy gateway when target pre-approval is required.

`oraclevcn.com` and `ocs.oc-test.com` are shared DNS families. The suffix and
valid-port rules validate target shape, not tenancy or pod ownership.
Deployments requiring that stronger guarantee must allowlist exact hosts or
enforce an egress policy.


## Authentication limitations

Oracle states that REST requests cannot use Basic Authentication for users who
are configured to require MFA for Basic access. Fail clearly; do not attempt a
browser, cookie, manual-header, or other fallback. An appropriate Oracle EPM
account configuration is a prerequisite. OAuth needs either a pre-issued access
token, a valid refresh token plus client ID for the selected EPM resource, or
a [device-code SSO](sso.md) login. SSO requires an Oracle public client with
Device Code and Refresh Token grants enabled, the exact allowed EPM resource
scope plus `offline_access`, and resource configuration permitting refresh.
Confidential-client authentication is outside this implementation.

Refresh exchange serializes access with a private file lock and in-flight marker.
Persist each valid replacement refresh token atomically before allowing an EPM
request to use the returned access token. Cache expiry comes from `expires_in`,
with renewal before the next request once remaining TTL reaches the smaller of
60 seconds and 10% of the lifetime. Never consume refresh tokens while merely
planning or preparing an approval bundle. No idle refresh task is created.

A failed or ambiguous exchange never retries automatically. Retain the in-flight
marker if token consumption is uncertain and block reuse; a missing replacement
refresh token, malformed response, or persistence failure also stops execution.
Do not clear markers or bootstrap from a stale attachment to force another
exchange. Recovery requires a fresh valid token and new session when the latest
token cannot be used safely. This authentication step never authorizes replaying
a failed EPM request. See [Refresh-token lifecycle](#refresh-token-lifecycle).


## Authentication transport scope

Require verified HTTPS for every authentication method. Construct the matching
Basic or Bearer header only after the target and plan validate,
and send it only to the exact registered origin. Block redirects so a response
cannot cause credentials to be forwarded to another origin. Refresh mode adds
a separate authentication boundary: credential-free discovery from the normalized
approved EPM base URL plus `/epmcloud` follows bounded validated same-origin
redirects until one identifies a validated IDCS origin. Basic and supplied
access-token modes never perform discovery. Only
the discovered or SSO-bound validated IDCS origin receives the refresh-grant POST at
`/oauth2/v1/token`. Device SSO additionally permits its exact validated
authorization and polling requests as specified in [SSO](sso.md); it does not
open an inbound listener. Never forward EPM authorization or cookies during discovery;
never follow a redirect from the token POST. Token exchange and discovery use
the same explicitly selected direct or approved proxy/curl route as the EPM
request. Direct remains the local Codex default. The separate OAuth adapter
retains the original EPM proxy binding and narrows each request to either a
credential-free GET on that EPM origin or the exact validated IDCS token form
POST. It does not widen the EPM operation proxy's target scope. These destinations
must be allowed by the execution context; transport flags do not grant network
permission. Never expose the
header in exceptions, debug output, request previews, or response artifacts.
The domain supplies the transport selected from the current executor context.
Local Codex uses direct verified HTTPS; browser Work cloud execution uses the
explicit approved runtime proxy/curl route. The same selection applies to
Auth's credential-free discovery and exact validated token POST. The bridge
passes transport callbacks; Auth never widens their destination scope or chooses
a different route after failure. See the domain's transport procedure for
platform permission and TLS configuration.

For local refresh-token bootstrap, account for writes to the authoritative
file's adjacent lock, cache, and rotation journal. A private file may lie outside
the command sandbox's writable roots. When current policy permits it, select
narrow permission for the exact bootstrap/session operation and those paths
before launch. A lock permission error does not prove a token is revoked or a
lock stale. Preserve the sidecars; never delete them or copy the token to bypass
coordination. Bootstrap remains offline.

## Trust limits

The registry, generated or authoritative credential file, refresh sidecars,
binding key, catalog, and executing OS account form the local trust boundary. A same-user process that can read the
generated credential can bypass this CLI and call Oracle directly. Strong
containment requires a separate OS account, privileged helper, or remote
executor. File permissions protect credentials and token caches at rest; the package does
not claim hardware-backed or operating-system-keychain storage. A persistent
private root protects reuse only while that storage exists. An ephemeral cloud
runtime can discard the entire session; a static upload or Library file is not
a writable rotating token store. See [SSO storage](sso.md#storage-and-recovery).


Private files protect against other OS users, not a process running as the same
OS user. The package does not map Codex principals to Oracle identities or grant
local per-user roles. Oracle remains authoritative for authorization; workbook
applicability is routing metadata.
