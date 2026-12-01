# Planning host integration

Import `../scripts/epm_planning_core/index.js`. Create a Planning client and an
Auth-backed connection with `createAuthConnection({environmentRegistry,
environmentId?})`. The registry is the generated private Auth session handle;
credentials and Authorization/Cookie headers are never Planning arguments.
The factory computes the current Planning and shared Auth source fingerprint.

Optional `transport(url, fetchOptions)` is a raw HTTP transport supplied to
Auth, with native Response results and abort/redirect controls. It must not
inject authentication, disable TLS checks, follow redirects or replay requests.
Auth performs credential renewal and authenticated requests. Planning preserves
serialized JSON bodies, streaming responses, cancellation and response bounds.

`bindConnection(name, connection, options)` accepts only an Auth-branded executor.
Options contain Planning defaults, supported operation names, bounded timeouts,
and opaque audit references. An optional Planning REST root must share Auth's
HTTPS origin. Custom executor/response overrides are rejected. The runtime binds
identity and target metadata from Auth, rather than caller-supplied credentials.

`createClientLibrary({provider})` supports `getConnection(name)` and optional
`listConnections()`. Results are Auth executors or `{name,connection,options}`.
Static Maps, records and arrays are also supported. A provider module configured
through the launcher must return the same authenticated objects. Name-only
inventory does not cause an authentication or network probe.

Call `refreshConnections()` after the provider's identity/permission state
changes; direct bindings require unbind/rebind. Wait for active operations before
changing bindings. Auth token rotation retains stable credential identity;
manual identity replacement requires a new Auth session and replacement of any
applicable host write approvals, not a new approval for every read.

Use one client/process across questions. Explicit server/application scope is
required for concurrent work. Local `discover`, `describe` and doctor checks do
not invoke Auth or contact a service. Keep the complete sibling package together.
The runtime uses Node plus Auth's Python helper and does not download packages.

Business Concept and association writes and semantic workbook imports use shared Auth
and server authorization for direct user requests, without `confirmWrite` or host
callbacks. Preserve associations, read back changes and honor requested previews.
Other persisted writes require `policy.enableWrites` and trusted
`writeControls.preflight/checkDrift/verify`. Receipts must bind request digest,
identity revision and principal, be unexpired and be consumed once. The library's
`call_planning_rest` fallback remains limited to explicitly allowed GET paths;
the separate catalog adapter follows [Planning REST tasks](planning-rest-workflow.md).
Neither path can bypass an exploration policy denial. Host controls for guarded
writes are separate from authentication, not another conversational confirmation.
