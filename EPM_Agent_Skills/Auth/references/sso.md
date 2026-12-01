# Federated SSO with a device code

Read when the user selects SSO, or supplies `client_id` with `serviceInstanceID`
or EPM `scope` without an explicit file-based selection, in local Codex or
ChatGPT browser. File-based
Basic, supplied access tokens, refresh tokens and selected credential attachments
continue to use the offline [authentication procedure](authentication.md).

Device authorization presents an Oracle verification link and a short user code.
The user completes federated login on Oracle's page while the helper polls for
tokens. This flow needs outbound HTTPS and private runtime storage; it needs no
callback URL, inbound listener, hosted callback service or PKCE verifier.

## Oracle client setup

Use an Oracle public client with **Device Code** and **Refresh Token** grants
enabled. Permit the target EPM resource in its token issuance policy. Configure
the EPM service's secondary audience to its base URL and enable **Allow token
refresh**. Request exactly that environment's resource scope plus `offline_access`:

```text
urn:opc:serviceInstanceID=<SERVICE_INSTANCE_ID>urn:opc:resource:consumer::all offline_access
```

When the user supplies only `serviceInstanceID`, build the scope above from that
exact value. When they supply the EPM resource scope, retain it and include
`offline_access` exactly once. If both are supplied, they must identify the same
resource; clarify a mismatch before login. Request only missing SSO inputs.

Obtain the client ID and scope from the environment's administrator. Use the
provided exact Oracle IDCS HTTPS origin when available; otherwise the helper can
discover it from the validated EPM landing URL. Never derive the identity domain
from the EPM hostname or copy a tenant/client ID from a conversational example.
The implementation supports public clients; a confidential client's required
client authentication must not be silently omitted. See
[Oracle EPM OAuth setup](https://docs.oracle.com/en/cloud/saas/enterprise-performance-management-common/prest/authentication_oath.html).

Oracle's configured federation and sign-on policy determine the identity provider,
MFA and consent prompts. Existing browser SSO may avoid another password prompt.
The skill never collects the user's password or MFA response. Oracle documents
external identity-provider authentication for the
[device grant](https://docs.oracle.com/en-us/iaas/Content/Identity/api-getstarted/DCGT.htm).

## Start and display sign-in

Reuse a usable session for the same environment and credentials first. For a new
SSO session, run from `Auth/` using Python 3.10+:

```bash
python3 scripts/epm_auth.py login \
  --epm-base-url "<EPM_BASE_URL>" \
  --client-id "<PUBLIC_CLIENT_ID>" \
  --scope "<EPM_RESOURCE_SCOPE> offline_access" \
  --session-root "<ABSOLUTE_PERSISTENT_PRIVATE_DIRECTORY>"
```

`--business` is optional. Omit it when not supplied and complete SSO setup without
asking the user for an application type or business process. Auth leaves that
metadata absent; consumers preserve known supplied metadata and use Planning
where an internal routing value is needed. This default does not claim remote
product discovery. Neither authentication nor an operation requires a business
question or a product-discovery prerequisite.
Add `--idcs-origin "<EXACT_HTTPS_ORACLE_IDCS_ORIGIN>"` when it is supplied.
`--session-root` is required; select private writable storage that persists for
the intended session lifetime. Session, refresh credential, cache, lock and
journal writes must be permitted there. On Windows use an NTFS root with a
current-user-only ACL.

`login` makes the device-authorization request and returns promptly. Its safe
receipt includes `state: "AWAITING_SSO"`, `verification_uri`, `user_code`,
`transaction_directory`, `expires_at`, `interval` and `next_poll_at`.
`oauth_request_sent: true` records authentication traffic;
`request_sent: false` and `epm_request_sent: false` mean no EPM operation was sent.
The private `device_code` is saved inside Auth and never appears in the receipt.

Present the helper-returned `verification_uri` as a clickable Markdown link and
display its `user_code`, for example: “Open **Sign in to Oracle**, enter this
code, and complete sign-in.” Use the actual returned URL/code, not placeholders,
a manually assembled URL or a code from a different transaction. The short
`user_code` is intended for display and user entry; it is distinct from the
private `device_code`. Do not append either code to a URL yourself.

In ChatGPT browser, the user clicks that link, enters the displayed user code,
and signs in on the identity provider's page. They can use the same browser or
another device. No callback needs to return to ChatGPT, and the user need not
paste a redirect URL, password or token into chat. Keep the returned transaction
reference so polling continues the exact same attempt.

## Browser execution and transport

Select the route permitted by the current executor. Local Codex defaults to
direct verified HTTPS. For a browser/cloud runtime that requires the approved
runtime proxy, add `--use-runtime-proxy` to both `login` and `login-poll`:

```bash
python3 scripts/epm_auth.py login-poll \
  --transaction-directory "<RETURNED_TRANSACTION_DIRECTORY>" \
  --max-wait 50 \
  --use-runtime-proxy
```

The transaction records its selected route; polling must use that same route.
The proxy handles validated discovery/device/token transfers through the
existing Auth transport boundary. It does not grant network permission, supply
a corporate VPN route or allow arbitrary destinations. Continue domain requests
through the route selected by that domain's executor procedure.

The browser completing sign-in and the runtime polling Oracle can be on different
computers. The runtime still needs outbound access to Oracle and EPM and a
writable private session root. Do not replace the verification flow with an
inbound listener or ask for a deployment hostname. Local `recover-login` reads
a saved issuance result and does not use a proxy or make a network request.

## Bounded polling and completion

After displaying the sign-in link, poll using the returned private reference:

```bash
python3 scripts/epm_auth.py login-poll \
  --transaction-directory "<RETURNED_TRANSACTION_DIRECTORY>" \
  --max-wait 50
```

`--max-wait` accepts 0 through 55 seconds and defaults to 50. It bounds the
polling window, with a deadline-aware timeout for an in-flight transfer. Continue with the
same transaction while it is pending and unexpired; do not run `login` again
merely because the user is still completing sign-in. The helper enforces the
server's polling interval and persisted next-poll time across calls. An omitted
interval defaults to five seconds; `slow_down` increases the interval by five
seconds. Stop on denial, expiry, an unexpected error or an uncertain token
response. These protocol polling rules follow
[RFC 8628](https://www.rfc-editor.org/rfc/rfc8628.html#section-3.5); they do not
permit automatic replay of a refresh exchange or EPM operation.

On success Auth durably saves the initial refresh token, caches the initial
Bearer access token with its returned expiry, and returns the standard private
`environment_registry`. The success receipt includes `sso_token_issued: true`
and `oauth_request_sent: true`; `oracle_authentication: "not_checked"`,
`epm_request_sent: false` and `request_sent: false` still mean EPM access has not
been checked. Report token issuance and saving separately from EPM validation.
Return that registry to the selected domain's normal operation/approval workflow;
Auth-only login sends no EPM probe.

## Private protocol and request authentication

The helper sends the device request to the validated IDCS origin's
`/oauth2/v1/device`, with `response_type=device_code`, `client_id` and scope.
It privately retains the device code from the response. Polling uses the same
origin's `/oauth2/v1/token` with `grant_type=urn:ietf:params:oauth:grant-type:device_code`,
`client_id` and that device code. The user code is not the token-request credential.
These are Oracle's documented
[device authorization fields](https://docs.oracle.com/en/cloud/paas/identity-cloud/idcsa/op-oauth2-v1-device-post.html).

Verified TLS, exact validated destinations, bounded responses and no automatic
redirect following apply to both endpoints. Only `authorization_pending` and
`slow_down` permit continued scheduled polling. A returned verification URL must
pass the helper's Oracle-origin validation before display. The helper never sends
EPM authorization or cookies during discovery or device authorization.

SSO creates the existing `auth_method=oauth2`, `grant_type=refresh_token` session.
Its first EPM request reuses the cached initial access token while valid. Before
later authorized requests, Auth renews when needed and saves each replacement
refresh token before using the new access token. OAuth requests always send
`Authorization: Bearer <access token>` to the exact registered EPM origin;
cookies cannot substitute for that header. Domain operation validation, required
approval, serialization and uncertain-outcome handling remain with the domain.
An SSO login does not approve a business operation.

## Storage and recovery

Preserve the private transaction directory holding the authoritative refresh
credential and its sidecars, together with the generated session directory and
binding key, under the selected persistent root. Never read the private
transaction, raw device response, issuance journal, token file or cache into model
context. Never put their secret contents in chat, arguments, environment
variables, logs or result artifacts. A missing refresh token or failed durable
save prevents use of the access token for EPM.

If a successful token response was journaled but local publication was interrupted,
recover that saved result without sending another network request:

```bash
python3 scripts/epm_auth.py recover-login \
  --transaction-directory "<RETURNED_TRANSACTION_DIRECTORY>"
```

Recovery uses only a saved issuance result; it cannot recover a response that
never arrived or bypass an uncertain exchange. If the initial access token is
no longer usable but the saved refresh credential is validly formed, recovery
can publish a refresh-only session; the next authorized request obtains its
access token through normal renewal. Preserve the private state and
start fresh SSO when no usable response can be recovered. Do not delete markers,
replay a private device code after an uncertain result, or reimport an older
refresh token. Reauthorization changes credential identity and requires new
plans/approvals where applicable. A failed EPM request is never automatically
replayed after login or renewal.

For local Codex, an explicit persistent private root enables reuse across process
restarts. For browser execution, this works only while the runtime exposes the
same writable private storage. The skill cannot guarantee persistence after a
cloud runtime is destroyed, nor automatically write a rotated token back into a
static upload or Library file. A runtime without durable private storage needs
fresh SSO after storage loss or an organization-provided persistent execution
and storage facility. Saving a refresh token does not prevent Oracle expiry or
revocation. No background renewal job is created; renewal remains on demand.
