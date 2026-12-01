# Dispatch, approvals, and retries

Read this reference for non-read operations, approval-bundle execution, or
uncertain mutation outcomes. Run commands from `Core/` and apply the
live-network rules in `Core-SKILL.md` to every `dispatch` and `execute` invocation. Read the
[security contract](security.md) for a non-read operation.

## Dispatch and approval-gated non-read operations

Prefer `dispatch --query` so routing, session validation, planning, and a read
happen in one process. After an earlier `resolve`, pass its exact `--group` and
`--operation` to dispatch if useful; do not reread the leaf. When dispatch writes
a full result file and returns a compact `presentation`, use that presentation
directly. Do not run `json.tool`, `jq`, or another file-read command merely to
reproduce the same result.

The immutable plan contains only non-secret session-binding metadata, never the
password, token, or Authorization header. Registered reads execute immediately through
`dispatch` after private session validation. This includes list and show
operations. The complete registered download workflow—including staged start,
status, binary fetch, and temporary-resource cleanup—also needs no approval.
Other registered non-read operations never execute during their initial
dispatch. Instead, dispatch stops with `APPROVAL_REQUIRED` and creates a private approval
bundle containing a unique `approval_request_id`, a human-readable description,
and a redacted request preview. Present that exact identifier, description, and
preview to the user. The original request is not itself approval; wait for the
user to explicitly approve that exact identifier.

With `--output`, that result file is the approval bundle. Retain the returned
`approval_bundle_path` (also reported as `written`) for `execute --bundle`;
do not search session or temporary directories to rediscover it.

After that explicit approval, make the first execution attempt with the saved
bundle. In the local Codex app/CLI, use direct transport:

```bash
python scripts/epm_api.py execute \
  --bundle "<ABSOLUTE_APPROVAL_BUNDLE_PATH>" \
  --approve-request-id "<EXACT_APPROVAL_REQUEST_ID>" \
  --environment-registry "<ABSOLUTE_SESSION_REGISTRY_PATH>" \
  --output "<UNIQUE_ABSOLUTE_RESULT_PATH>"
```

In browser Work's cloud executor, add `--use-runtime-proxy`; for registered
JSON operations without file inputs or binary outputs, also add
`--use-curl-approved-transport`. Choose using the Core executor table before
execution. A local Codex sandbox does not require these browser flags.

The read transport flag does not apply to mutations. `execute` needs its own
proxy selection; it does not inherit flags from a previous successful read.
For local Codex direct networking, keep both transport flags omitted. For approved proxy
file/form workflows, omit only `--use-curl-approved-transport` to use the Python
transport. Neither option grants platform network permission or replaces the
exact approval ID. Initial mutation `dispatch` prepares the bundle locally;
omit read proxy/curl flags on that preparation command.

Approval expires 30 minutes after the bundle is created, is one-time, and is
bound to the exact immutable plan and private authentication session. An expired,
reused, mismatched, or cross-session approval fails closed; dispatch again to
create a new approval request rather than weakening the binding. A package
update also changes the bound implementation state: regenerate plans and
approval bundles after installing it, without editing old bundles. Never retry a
state-changing operation automatically, whether it required approval or was an
approval-exempt download step.

Approval reservation depends on the selected transport:

- Python revalidates and reserves after verified TLS, on the same connection,
  before any authenticated EPM HTTP bytes. A specifically reported connection
  failure before reservation leaves approval unused. After correcting the
  network context, the user may explicitly execute that still-unexpired bundle.
- Curl revalidates and atomically reserves after local request/trust preparation,
  immediately before launching its single transfer. Approval must be valid at
  launch; curl does not recheck it after TLS. Once reserved, it stays consumed
  even if process startup, DNS, proxy connection, or TLS fails. Never describe
  such a failure as an unused approval or reuse the bundle. Local validation
  failures before reservation do not consume approval.

Treat
every ambiguous transport or response-processing failure after approval
reservation or possible submission as an unknown outcome and verify Oracle
state before any new attempt. An explicit Oracle HTTP error or registered
failed/cancelled result retains its normal classification, but the approval is
still consumed and the skill must not retry it automatically.

The one-time approval ledger is derived from the session directory already
bound into the plan; never accept or substitute a caller-selected ledger path.

## Read retries

If dispatch reports missing or insecure local credential artifacts,
stop and obtain a usable private credential-file path. After a failed read, do not
retry automatically. Each explicit user request to retry authorizes one
additional read attempt; “try again” and “create a fresh session and retry” are
explicit retry requests. Reuse a valid bound session for a non-authentication
failure unless the user requests a new one. After a credential rejection,
follow [Authentication failures and credential changes](../../Auth/references/authentication.md#failures-and-credential-changes)
before the one retry. Stop after that attempt and report its result.
Never apply this retry rule to a state-changing request.

Treat “fresh REST call” as a new EPM API request, not a demand for new local
credentials. Reuse the bound Auth session unless Auth's recovery or replacement
rules require a new one. Routine Auth-managed refresh rotation retains stable
credential identity, so a compatible unexpired approval remains bound correctly.
Plan and approval preparation do not trigger authentication network requests.

## Local overwrite controls

Approval controls only approval-required Oracle-side effects. Replacing an
existing CLI result file still requires `--force`; replacing a registered
download target requires `params.output.overwrite=true`. Neither local overwrite
control grants remote approval, and remote approval never grants overwrite
permission.
