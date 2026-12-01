# Execution environment and network access

Read this reference for Windows runtime setup, runtime/network-permission
failures, or cloud/VPN/DNS troubleshooting. Once the execution context is
established, the network rules in `Core-SKILL.md` suffice for routine commands.
Run commands from the
`Core/`, the directory containing this domain’s `Core-SKILL.md`.

## Contents

- [Windows runtime](#windows-runtime)
- [macOS and Linux runtime](#macos-and-linux-runtime)
- [Live-network execution](#live-network-execution)
- [Missing runtime or result artifacts](#missing-runtime-or-result-artifacts)
- [Browser Work, VPN, and DNS failures](#browser-work-vpn-and-dns-failures)

## Windows runtime

On Windows, first run `py -3 --version`. If the sandboxed probe does not report
Python 3.10 or later—including `Access is denied`, a missing launcher, or a
selected interpreter that cannot be executed—do not conclude that Python is
absent. Only if the runner supports and permits elevation, retry that exact
probe once with `sandbox_permissions: require_escalated` and a narrow justification for
executing the user-installed Windows Python. This is command-runner metadata,
not shell text. If elevation is unavailable, forbidden, or denied, report that
runtime verification is blocked and stop; do not report Python as unavailable.
If either probe reports Python 3.10 or later, use `py -3` in place of `python`
in every example.
Otherwise apply the same
sandboxed-then-approved procedure to `python --version` and use `python` only
when it reports Python 3.10 or later. When sandboxed discovery fails, only
report Python as unavailable after neither interpreter candidate reports Python
3.10 or later in the approved outside-sandbox context. Do not ask the user to
install, reinstall, or repair Python, or change `PATH`, solely because the
sandboxed probe failed. If an approved outside-sandbox probe succeeds, reuse
the selected interpreter for every later `epm_auth.py`, `epm_basic.py`, or `epm_api.py` command
and run each command in that same outside-sandbox context, scoped to the exact
command, only while the runner continues to permit it. Never request a reusable
generic `py` or `python` rule. Do not treat a missing runtime as an EPM credential
failure.

In PowerShell or Command Prompt, put each multi-line example in this skill
on one line; the trailing `\` continuation is for
POSIX shells only. Auth owns Windows credential and session ACL requirements;
see its [private session boundary](../../Auth/references/authentication.md#session-validation-and-bindings).
For verified HTTPS, the Windows client automatically combines eligible
native ROOT/CA certificates with fixed Python/OpenSSL CA locations. Do not ask
users to configure a custom CA bundle or disable certificate verification.

## macOS and Linux runtime

On macOS/Linux, first run
`python3 --version` and use `python3` only when it reports Python 3.10 or later;
otherwise stop and ask the user to restore a supported runtime.

## Live-network execution

First use the [executor transport table](../Core-SKILL.md#scope-and-execution).
Local Codex app/CLI requests use direct Python HTTPS without proxy/curl flags,
including when the command runs inside a local sandbox. Browser Work cloud
requests use the approved runtime proxy and the applicable curl transport.
Choose from known executor metadata before the first attempt; do not infer a
cloud executor from Linux, OAuth, sandbox restrictions, or model identity.
The proxy flag is an explicit transport choice, not automatic environment
detection. A missing HTTPS proxy is normal for local direct execution.

Run every live `scripts/epm_api.py dispatch` and `scripts/epm_api.py execute`
command in a context the platform permits for the bound Oracle EPM origin.
Determine the allowed context from the runner's current policy and tool
metadata, not from the model, product name, proxy environment variables, or a
local configuration file. Select execution permission and network transport
independently before launching a read:

| Current runner evidence | Command-tool permission |
|---|---|
| Requested networking is permitted in the default context, including a specific permitted proxy route | Use the default context |
| Default networking is restricted and the runner permits requesting elevation for this operation | Request `sandbox_permissions: require_escalated` for the exact command and bound origin before launch |
| Neither context is available, or the action/destination is explicitly denied | Stop and report the constraint |

Distinguish an authoritative, exhaustive destination allowlist from examples or
a partial list of known hosts. A host's absence establishes exclusion only when
the current policy defines that list as exhaustive; otherwise report permission
as unresolved if no other policy evidence settles it. Do not claim an explicit
host denial from omission alone, or treat a partial list as permission to
connect. Actual policy restrictions and tool denials remain binding.

The presence of an HTTPS proxy alone does not establish that the sandbox can
connect to it. Keep the selected proxy mode when requesting permitted elevation;
do not interpret elevation as a request to switch to direct transport. When policy
permits outbound access inside the sandbox, use the default sandbox context;
managed cloud egress can work there without elevated execution. An approved
platform proxy is a network transport, not permission to bypass the sandbox.
For browser/cloud registered reads using approved runtime HTTPS proxy egress,
include `--use-runtime-proxy` on dispatch as shown in the Core fast path. It
loads the current proxy in that process, without a cached address or manual
profile. Approved state changes need `execute --use-runtime-proxy` explicitly;
the read's route is not inherited. For approved JSON changes without files,
also use `--use-curl-approved-transport` as described in
[approvals.md](approvals.md). Read the [trusted-proxy procedure](trusted-proxy.md) for setup or
transport troubleshooting.

Auth uses the same selected transport for its authentication requests. Include
Auth's validated discovery/token destinations in the exact command's network
scope when applicable; see [Auth transport scope](../../Auth/references/authentication.md#authentication-transport-scope).
Authentication bootstrap remains local preparation and follows Auth's private
artifact permissions. A discovery or local artifact failure does not by itself
establish a rejected credential.

On every supported OS, including Linux cloud runners, when the runner requires and supports elevation for
the live command, use `sandbox_permissions: require_escalated` on that exact
invocation with a narrow justification for reaching the bound EPM origin. If a
reusable rule is appropriate, scope it to the EPM script and the specific
`dispatch` or `execute` subcommand; never request blanket Full Access or a
generic Python prefix. In Codex this permission runs the command outside the
sandbox rather than granting network access alone. It is command-runner
metadata, not text to add to the shell command. Do not request elevation when
the platform disallows it, and never edit configuration to claim that an
enforced policy such as `sandbox_approval: false` has changed.

On native Windows, this live-network rule is additive to the runtime rule
above. If runtime discovery selected an approved outside-sandbox interpreter,
apply exact-command escalation to offline `resolve` and `bootstrap` invocations
too; those offline invocations do not claim network access. Live `dispatch` and
`execute` invocations additionally use the bound-origin network justification.
When one command needs both permissions, combine the interpreter and
bound-origin reasons in one narrow justification for that exact command.

Command-runner network permission is separate from the EPM skill's
`approval_request_id`: network permission allows the process to reach the
validated host, while the skill's approval authorizes one exact registered
Oracle-side effect. Neither grants the other. An explicit denial of the action
or destination must stop that action; never retry it through another route.
A rejection of elevation alone does not establish that in-sandbox networking
is denied, but it does not authorize it either. Proceed in the default context
only if actual policy evidence permits the requested action and destination
there; otherwise report the unresolved permission constraint. A prior curl
success establishes reachability for that invocation, not authorization for a
different request. Do not infer permission merely from a DNS error, a browser
network toggle, or an unavailable escalation mechanism.

Distinguish tool rejection before the EPM process starts from an exception
returned by a running Python process. A pre-launch sandbox rejection has sent
no EPM request. If current runner metadata allows narrow elevation for the
exact command and bound origin, invoke that still-pending command once with
`sandbox_permissions: require_escalated`. If a running dispatch reports proxy
`PermissionError` (errno 1 or 13), that read attempt is complete. The exception
alone does not prove an OpenAI policy denial, Oracle rejection, or that request
bytes reached Oracle. Check current tool policy and the failure stage without
printing proxy or credential values. On the next explicit user read or retry,
select the permitted context before dispatch: when the default sandbox blocked
the approved proxy and the runner supports and permits narrow elevation,
request it for that one registered dispatch and EPM origin. Do not repeat a
launched, failed read just to test another context. A prior task succeeding
with elevation is evidence about that task, not a grant for the current task.
An actual tool or policy denial of the action or destination stops the operation.

## Missing runtime or result artifacts

`FileNotFoundError`, including one wrapped in `RemoteError`, is evidence of a
missing local runtime resource or artifact, not an Oracle authentication or
network-policy verdict. The wrapper alone does not identify the missing file
or prove whether an HTTP request was sent. Do not describe it as response
processing unless the reported failure stage establishes that.

Use existing sanitized error metadata to identify the stage: local session or
dependency preparation, process launch, response-artifact collection, or result
writing. If that metadata is absent, keep the stage and remote outcome unknown.
For curl request preparation, `response.transport.operation`, `error_type`, and
`errno` identify the failing local step without exposing a filename. Include
these safe fields when reporting the failure rather than repeating only
"local preparation failed". CLI EPM curl staging uses the validated private session
directory. Auth owns its separate private staging location as described in its
[transport scope](../../Auth/references/authentication.md#authentication-transport-scope). Neither relies on ambient temporary directories. Do not work around failure by changing `TMPDIR`, creating
a public temporary directory, or switching transport. A missing or non-private bound
session directory fails before request submission.
Local checks may verify existence and permissions of the exact known session,
executable, trust, temporary-output, or result-parent paths without reading
credential contents or printing proxy values. Do not search for credentials,
delete refresh coordination files, reset credentials, or bootstrap a replacement
session solely because of this error. Preserve a usable bound session.

An output-file failure after launch may follow an attempted or completed HTTP
request; local failure does not imply that Oracle received nothing. Do not
rerun the live command to obtain a better traceback or test a local repair.
Follow the explicit read-retry rule in `Core-SKILL.md`; for an uncertain mutation,
follow the approval and state-verification procedure before any resubmission.

## Browser Work, VPN, and DNS failures

Browser ChatGPT Work executes commands in a cloud runtime with its own DNS and
network access. It does not inherit the user's computer's VPN connection or
corporate network routes. Local Codex can use that computer's network when the
command runner permits it. If the user confirms that the EPM endpoint requires
VPN/corporate access, explain that the executor needs access to that network:
use local execution on the connected computer or an organization-approved
executor/integration inside the reachable network. A skill update or uploading
credentials cannot provide that connection. Cloud code/shell network settings
are separate from web browsing access and do not establish a corporate VPN.

For a target DNS lookup failure, report that Oracle was not reached and the
credential was not evaluated by that attempt. The error alone does not prove
whether the cause is runner restrictions, DNS availability, a wrong hostname,
or a private network requirement; do not infer this from the domain suffix.
Do not request a new token solely for DNS failure or retry automatically.
Follow the explicit read-retry rule in `Core-SKILL.md` and reuse the prepared
session when appropriate. Raw DNS or direct curl failure does not establish
that approved proxy egress is unavailable: the proxy may resolve the target
remotely. If current evidence shows approved proxy HTTPS succeeds while direct
HTTPS fails, include `--use-runtime-proxy` in the authorized browser/cloud read
attempt. Do not omit the flag on that proxy-dependent path or request unsupported
elevation merely to use permitted proxy egress.
Never substitute an IP address, arbitrary proxy, or disabled TLS verification
to work around a denied or missing network path.
