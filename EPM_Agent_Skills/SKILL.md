---
name: epm-agent-skills
description: Route Oracle Cloud EPM requests to Core infrastructure, Planning requirements standardization and application workflows or data exploration, Strategic Modeling analysis and approved scenarios, or shared authentication. Select by the requested operation, use Auth for authentication, and consult linked guidance for network access and transport failures.
---

# Oracle EPM skill router

Select the domain by the requested operation, then read only its entry point.
No authentication or operation requires the user to provide an application
type or business process. Preserve known supplied business metadata when
available. Where internal routing or applicability needs a business value,
use `Planning` if none was supplied. This is a configuration default, not a
discovered fact about the environment; do not infer a product from its name
or URL or make product discovery a prerequisite. Business metadata does not
select the domain, and Auth leaves it absent when setup does not need it.

| Request | Skill | Availability |
|---|---|---|
| Infrastructure: users, groups, access/security administration, access logs and activity reports, files, migration snapshots, maintenance, outbound mail, feedback, Essbase exports/block analysis, query governor, or concurrent usage | [Core](Core/Core-SKILL.md) (`epm-core`) | Implemented |
| Planning requirements-to-specification conversion, Custom Planning/FreeForm provisioning, application specification export, component inspection/editing, native data imports, or data exploration | [Platform](Platform/Platform-SKILL.md) (`epm-planning`) | Packaged workflows and runtime within the supplied operation contracts |
| Strategic Modeling models, accounts, scenarios, financial analysis, or approved scenario and EPS workflows | [StrategicModeling](StrategicModeling/StrategicModeling-SKILL.md) (`epm-strategic-modeling`) | Implemented; model building remains unavailable |
| Authentication setup, device-code SSO, credential handling, session recovery, Basic, OAuth, or refresh tokens only | [Auth](Auth/Auth-SKILL.md) (`epm-auth`) | Implemented |
| Execution context, network permissions, DNS/proxy/TLS failures, or transport adapter troubleshooting | [Network access and transport](#network-access-and-transport) (`epm-network-transport`) | Supporting reference guidance across domains |

For example, “list users in my Planning environment”, “send EPM mail”, and
“create an Access Control group in Planning” route to Core. Core's offline
resolver determines support and applicable parameters. Do not route those
requests to Planning merely because the target is Planning.
Planning requirements standardization needs no Oracle EPM session. Application
provisioning, application specification export, component
edits and native data imports belong to Planning. A file upload performed as a
contracted native-import step stays with that workflow; standalone repository
file administration belongs to Core.
When a request's operation is unclear, clarify the missing operation; do not
start authentication to decide the domain.

## Shared authentication requirement

Core, Platform, StrategicModeling, and every future domain skill must use
[Auth](Auth/Auth-SKILL.md) for Oracle EPM authentication. Auth owns credential loading, Basic and
OAuth headers, device-code SSO, refresh-token discovery and renewal, selected
credential attachments, private session creation and validation, and in-memory
Basic authentication cookies. Core consumes the shared Python provider; Planning and
StrategicModeling use Auth's Node executor backed by that provider. Domain skills
must not implement a separate credential flow or accept an independently
authenticated host executor.

Reuse an existing usable session for the same target and credentials. Read Auth
when setup, a credential change, or recovery is needed; a routine Core request
with a usable session follows Core's fast path. Pass only private file/session
references between skills, never passwords, tokens, or Authorization values in
chat, arguments, or logs. Auth bootstrap prepares local files offline.
Basic files may contain several named environment blocks; retain Auth's
name-to-session mapping and use the environment named in the request. Ask for
the target only when it is ambiguous, and never default to the first block.
[Device-code SSO](Auth/references/sso.md) presents an Oracle verification link
and a short user code, then polls within the login expiry. It works with local
Codex or browser execution that has the required outbound network access and
private storage. Token issuance does not prove EPM access or approve an operation.
For authentication setup, a supplied `client_id` plus `serviceInstanceID` or EPM
`scope` selects Device Code SSO automatically unless the user explicitly selects
file-based authentication. Follow Auth's [method selection](Auth/references/authentication.md#method-selection).

Check the selected domain's supported capabilities before authentication or
network access. For unavailable capabilities, including Strategic Modeling
model building and its Planning handoff, explain the limitation. Never
substitute a similarly named Core operation or another domain's endpoint for an
unsupported request.

## Network access and transport

Identifier: `epm-network-transport`. Read the relevant reference before the first
live request when execution context or route is unresolved, or when diagnosing
a network or transport failure. Reuse established context for routine requests;
operation selection remains with the domain chosen above.

| Topic | Reference |
|---|---|
| Executor context, network permissions, runtime failures, VPN and DNS | [Network access and execution environment](Core/references/execution-environment.md) |
| Core Python/curl transport, runtime proxy and failure evidence | [Core transport procedure](Core/references/trusted-proxy.md) |
| Authentication traffic and validated EPM/identity destinations | [Auth transport scope](Auth/references/authentication.md#authentication-transport-scope) |
| Planning/Strategic Modeling Node adapters, native Response contract, bodies and cancellation | [Node transport contract](Auth/references/node-session-contract.md#transport-bodies-and-cookies) |
| Domain host transport configuration | [Planning host integration](Platform/references/HOST-INTEGRATION.md) or [Strategic Modeling host integration](StrategicModeling/references/host-integration.md#optional-host-extensions) |

Apply the network-permission guidance across domains; Core command examples and
proxy/curl flags apply only to Core. Use the selected domain's documented
transport interface for both business traffic and Auth-validated authentication
traffic. Route selection does not grant network permission or operation approval.
Keep HTTP and adapter-contract failures distinct from network or policy denial,
and preserve Auth's and the domain's existing no-replay and recovery rules.

## Package and command paths

Keep `Core`, `Auth`, `Platform`, and `StrategicModeling` together beneath this
folder. The root `SKILL.md` is the discoverable router; it loads the four named
domain entry points: `Core/Core-SKILL.md`, `Auth/Auth-SKILL.md`,
`Platform/Platform-SKILL.md`, and
`StrategicModeling/StrategicModeling-SKILL.md`. Core has eleven supporting guides
at `Core/<group>/<group>-skill.md`. Planning and StrategicModeling each have
three active guides at `<domain>/skills/<group>/<group>-skill.md`.
Relative links resolve from the file containing them. Run Core command examples
from `Core/`, Planning examples from `Platform/`, Strategic Modeling examples
from `StrategicModeling/`, and Auth examples from `Auth/`, or use their absolute
script paths. Live domain workflows use Node.js and the Python Auth runtime.
Planning's specification standardizer separately requires Python 3.12+,
its document dependencies and an authenticated Codex CLI for extraction. Codex
CLI login is an extraction-engine dependency, separate from Oracle EPM Auth;
standardization may call Codex for extraction but must not initialize an EPM
session or make EPM requests.
The root router has no command-line dispatcher of its own.

Each domain owns operation selection, authorization and approval rules, request
serialization, execution, and response handling. Auth supplies authentication using
the selected permitted transport; Oracle remains the authority for account and
operation permissions. See the [session contract](Auth/references/session-contract.md)
and [Node session contract](Auth/references/node-session-contract.md) for the
integration boundaries. An authenticated session does not grant approval for
an operation; each domain retains its own approval and no-replay requirements.
