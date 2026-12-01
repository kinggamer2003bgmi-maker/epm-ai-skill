# Shared authentication session contract

Read when integrating or changing a domain runtime. Auth is a sibling skill,
not a credential configuration embedded in Core. Keep all sibling directories
together. Auth does not import Core; a domain supplies its transport through a
bridge and retains operation/approval decisions.

## Public session handle

Run `Auth/scripts/epm_auth.py bootstrap` relative to the package root, or
`scripts/epm_auth.py bootstrap` from `Auth/`. The Basic compatibility entry point
is `Auth/scripts/epm_basic.py bootstrap`. Setup is offline and returns the
absolute `environment_registry` path inside a newly generated private session.
Neither bootstrap nor SSO login requires a `business` value. A Basic file may
contain one or more complete URL/name/username/password blocks. All blocks are
validated before any sessions are created. Without a selector, a multi-environment
file creates a separate private session per environment and returns
`state: "SESSIONS_CREATED"`, an `environments` mapping from names to individual
receipts, and `environment_selection_required: true`. An exact
`--environment-name` selects one block; the single-environment receipt stays
compatible. Names are nonempty, unique after trimming, and case-sensitive.
Choose the named target's receipt before handing a registry to a domain.

The registry keeps the existing `schema_version: "1.0"` and `environments`
structure. Its selected record contains normalized `base_url`, optional known
`business`, Basic configuration `environment_name`, and Auth metadata
(`auth_method`, Basic `username`, and refresh
grant/client/source/identity fields). Passwords,
tokens, Authorization headers, and binding keys are never registry values.
The [Auth schema](authentication.schema.json) defines authentication properties;
[Core's registry schema](../../Core/references/environment-registry.schema.json)
composes its `$defs.authentication` with environment routing properties and
rejects unevaluated fields. These schemas document the data contract; runtime
validation still checks private-file ownership, layout, type, and bindings.

Domain commands accept the generated registry path, not independent
credential paths, host overrides, or constructed headers. Existing generated
sessions keep their layout and can be reused when otherwise valid. A catalog
change invalidates saved plans/approvals; prepare those again through the domain.
Offline bootstrap means `oracle_authentication: "not_checked"` and
`request_sent: false`. The separate [device-code SSO](sso.md) commands obtain
IDCS tokens and return the same refresh-session layout. Their receipts distinguish
authentication traffic from EPM traffic; token issuance does not prove EPM access
or authorize an operation.

## Python provider

The public module is `Auth/scripts/epm_auth_core/provider.py`:

```python
session_credential_files(registry_path, environment_id, environment)
# -> (credential_path, binding_path)

resolve_session(
    *, registry_path, environment_id, environment, catalog_sha256,
    timeout=60.0, transport_factory=None,
)
# -> AuthorizationResult
```

The domain validates its selected operation, environment target, applicable
business constraints, and catalog before executing it. Missing business metadata
does not prevent session resolution or require a user question or discovery
step. Auth leaves omitted business metadata absent in the private registry.
Consumers preserve a known supplied value and use Planning where internal
routing or applicability needs a value that is missing. Core applies this
fallback in memory; the Node bridge reports `business: "Planning"` with
`businessDefaulted: true`. Neither mutates the registry or claims remote product
discovery.
`session_credential_files` validates the
generated private session layout and resolves fixed credential/binding paths;
it is an internal integration helper, not permission for callers to inspect
credential contents. `resolve_session` loads the correct private-file
credential through Auth, binds it to the session/environment/catalog, and
returns an in-memory `AuthorizationResult`. SSO-created sessions use the same
`auth_method=oauth2`, `grant_type=refresh_token` provider path; the device grant
is the initial issuance protocol, not a domain session grant type.

`AuthorizationResult` contains `subject`, `context`, private
`authorization_header` and `binding_secret`, and optional deferred
`header_provider` / `transport_header_provider` callbacks. Secret members are
excluded from its representation; do not serialize or log the result object.
Basic and supplied access-token authorization are prepared in memory. SSO
sessions begin with their initial access token cached after durable refresh-token
persistence. Refresh
exchange is deferred until a header provider is invoked for a validated live
request. Local binding resolution, local plan/approval validation and diagnostics
do not invoke it. A domain's authorized remote reads during business-proposal
preparation are live requests and use the same authentication path.

`credentials.py` owns `bind_basic`, `bind_oauth`, `bind_refresh`, authentication
field validation, credential validation, and private authentication bindings.
`provider.py` owns session resolution; domain skills must use these shared
implementations instead of copying them.

## Core adapter and transport

`Core/scripts/epm_api_core/auth_bridge.py` locates the sibling Auth runtime and
adapts its errors to Core's existing error model. It translates both immediate
and deferred provider failures so request-sent evidence and safe response
metadata survive. `Core/scripts/epm_api_core/authz.py` keeps environment business/group scope and
operation authorization; it delegates authentication fields and bindings to Auth.

Core supplies a `transport_factory` to Auth. The factory constructs Auth's
`OAuthTransport` with backend callbacks for the selected fixed TLS context,
validated bound-origin proxy, private curl staging, single transfer, and bounded
response parsing. Auth owns credential-free discovery, the allowed IDCS origin,
and token-exchange rules. A callback must not expand the selected transport's
scope, disable TLS verification, follow token POST redirects, or retry a request.
Auth does not import Core to obtain those services.

Platform and Strategic Modeling use the shared [Node session contract](node-session-contract.md).
Its opaque executor calls this same Python provider through private pipes and
supplies the selected Node transport as a single-transfer OAuth callback. The
domain validates the Auth brand, catalog and session identity; no Node domain
loads credentials or constructs authentication headers.

The domain validates its plan and required approval before a live header request.
The existing transport then controls the exact operation submission and approval
consumption. An Auth refresh request cannot authorize a business operation or
replay a failed one. Auth errors stop execution with safe diagnostics.

## Lifetime and recovery

Reuse the session for the same target and credentials. Auth manages the current
authoritative refresh file and its private cache, lock, and journal; routine
rotation retains the stable credential identity and compatible unexpired
approvals. A manual credential replacement or changed target/authentication
identity requires fresh authentication setup and new plans/approvals where
applicable. For SSO, reauthorization creates a new session; local issuance recovery
publishes an already saved response without resending a device/token request.
Never hand-edit registries, binding keys, cache files, or in-flight markers.
Keep the SSO transaction credential directory and generated session directory
together on persistent private storage. Cloud runtime replacement can discard
that storage; do not claim that static uploads retain helper-managed rotation.

Auth handles credential setup, renewal, and recovery under its
[authentication procedure](authentication.md#failures-and-credential-changes).
The domain owns operation retries, approval expiry, and uncertain mutation
outcomes. A generic HTTP 401/403 is not proof that Oracle evaluated a particular
credential or role; preserve the domain's safe error classification.

No network call is needed to validate this interface. Offline tests should
exercise each authentication mode, private-file rejection, deferred renewal,
rotation identity, and preservation of approval/request-sent semantics with
mock transport callbacks. SSO tests additionally exercise device-response
validation, bounded pending/slow-down polling, denial/expiry, private device-code
handling and durable initial saving. Never use live customer credentials in tests.
