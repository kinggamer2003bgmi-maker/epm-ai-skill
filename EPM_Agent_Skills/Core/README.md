---
skill_id: "epm-core"
name: "Oracle EPM Infrastructure APIs"
description: "Routes, validates, and executes registered Oracle Cloud EPM infrastructure operations using shared Auth sessions and exact approval for state changes."
runtime_version: "26.11.73"
execution_mode: "hybrid"
inputs:
  - "Private environment_registry path returned by Auth"
  - "Customer request or explicit registered operation and parameters"
  - "Execution and output options"
outputs:
  - "Resolved API contract, diagnostics, result, or downloaded artifact"
  - "Approval request bundle for a registered non-read operation"
depends_on:
  - "Sibling Auth skill and its Python provider"
  - "Python 3.10 or later"
  - "curl 8.5+ at /usr/bin/curl on POSIX for explicitly selected cloud JSON transport"
  - "HTTPS access to the customer-approved Oracle EPM environment"
state_change_policy:
  reads: "Registered reads and the complete staged-download workflow execute after validation."
  non_reads: "Other registered effects require exact explicit approval."
  approval_expiry: "30 minutes"
  approval_use: "One-time and bound to the exact immutable plan and private session"
required_privileges:
  - "Application, predefined, and granular Oracle EPM roles required by the requested operation"
---

# Oracle EPM Infrastructure APIs

Core selects supported REST operations for users, access, files, backups,
reports, and environment settings. It executes them with the Oracle EPM
permissions represented by the session supplied by the shared Auth skill.

Reads and downloads run after validation. Requests that start work or change
Oracle EPM state require exact approval before submission.

## Supported business processes

| Code | Business process |
|---|---|
| `Planning` | Planning |
| `FreeForm` | FreeForm |
| `FCCS` | Financial Consolidation and Close |
| `TRCS` | Tax Reporting |
| `PCMCS` | Profitability and Cost Management |
| `EPCMCS` | Enterprise Profitability and Cost Management |
| `ARCS` | Account Reconciliation |
| `NR` | Narrative Reporting |
| `EDMCS` | Enterprise Data Management |

Availability varies by operation and business process. Your Oracle EPM roles
and permissions determine which requests you can perform.

## APIs covered

The skill supports **11 infrastructure API groups** and **111 operations**.

| Group | Group ID |
|---|---|
| Access Control & Identity Reports | `access-control-identity-reports` |
| Environment, Services & Maintenance | `environment-services-maintenance` |
| Essbase Block Analysis | `essbase-block-analysis` |
| Essbase Data Export | `essbase-data-export` |
| Files, Object Storage & SFTP | `files-object-storage-sftp` |
| Identity & Access Management | `identity-access-management` |
| Migration & Application Snapshots | `migration-application-snapshots` |
| Query Governor Settings | `query-governor-settings` |
| Security Administration | `security-administration` |
| Simulate Concurrent Usage | `simulate-concurrent-usage` |
| User Activity Reports | `user-activity-reports` |

Requests outside these groups are outside the skill's scope.

## Skill packaging

Keep the complete `epm-agent-skills` package together. Its five entry points are:

| Entry point relative to the package | Purpose |
|---|---|
| [`SKILL.md`](../SKILL.md) | Root `epm-agent-skills` router |
| [`Core/Core-SKILL.md`](Core-SKILL.md) | `epm-core` infrastructure operations |
| [`Auth/Auth-SKILL.md`](../Auth/Auth-SKILL.md) | `epm-auth` shared authentication |
| [`Platform/Platform-SKILL.md`](../Platform/Platform-SKILL.md) | `epm-planning` specification standardization, application workflows and data exploration |
| [`StrategicModeling/StrategicModeling-SKILL.md`](../StrategicModeling/StrategicModeling-SKILL.md) | `epm-strategic-modeling` analysis and approved scenario workflows |

The eleven `Core/<group>/<group>-skill.md` files are supporting group
guides. The root routes by operation; user administration in a Planning
environment belongs to Core. Planning and StrategicModeling retain their Node.js
runtimes and use the shared Python Auth runtime through Auth's Node executor.
Planning also includes a Python specification standardizer; it needs no Oracle
EPM session. Its Python 3.12+ and Codex CLI requirements are documented
in the Planning guide and do not change Core's Python requirement.
Their supported capability lists and approval rules remain domain-specific.
Every implemented domain uses Auth and its shared session/provider contract.

Include all sibling folders when distributing the package, excluding `.git`,
hidden local files, Python caches, and private runtime credentials/sessions.
Moving or installing Core alone breaks its required Auth dependency. The five
entry points are intentional; do not flatten their files or remove the root
router to fit an older single-entry-point layout.

## Getting started

Start with the [root router](../SKILL.md) or [Core](Core-SKILL.md) and describe the
operation. Reuse a usable Auth session. If one is needed, follow
[Auth](../Auth/Auth-SKILL.md) for the EPM URL and private credential
file or selected attachment. Authentication and operations do not require the
user to supply an application type or business process. Core preserves supplied
known business metadata; where its routing or scoping needs a missing value,
it uses Planning without changing the registry. This is a configuration default,
not product discovery, and does not require a discovery step. A Basic configuration
file can contain several named environments; select the requested environment's
returned session before dispatch. Auth supports Basic, supplied OAuth access tokens,
and rotating refresh tokens. Its
[authentication procedure](../Auth/references/authentication.md) owns the
credential requirements, setup commands, and recovery steps.

Keep Auth's returned `environment_registry` path. Session creation is local
preparation; Oracle checks authentication when a live operation runs.

Example Core requests:

- “List all EPM users.”
- “Get the latest Activity Report summary.”
- “Get the latest access logs.”
- “Download an EPM repository file.”
- “Set the daily maintenance time.”
- “Export Essbase data.”
- “Generate an Essbase block analysis report.”
- “Get Essbase query governor time.”

## Local command-line usage

Use Python 3.10 or later and run these commands from `epm-agent-skills/Core/`.
On macOS/Linux use `python3`; on Windows select the interpreter using the
[execution-environment procedure](references/execution-environment.md).
Auth setup examples run from `epm-agent-skills/Auth/`.

### Submit a request

```bash
python3 scripts/epm_api.py dispatch \
  --query "<YOUR_REQUEST>" \
  --environment-registry "<ABSOLUTE_SESSION_REGISTRY_PATH>" \
  --output "<UNIQUE_ABSOLUTE_RESULT_PATH>"
```

The command returns the result, identifies missing inputs, or presents a
change for approval. Use a new output path for each request. For filters, IDs,
or download destinations, supply a JSON file with `--params`; query text does
not populate parameter values. See [Request parameters](references/operation-routing.md).

### Approve a change

Review the proposed request before approving its exact identifier. Use the
returned bundle and identifier:

```bash
python3 scripts/epm_api.py execute \
  --bundle "<ABSOLUTE_APPROVAL_BUNDLE_PATH>" \
  --approve-request-id "<EXACT_APPROVAL_REQUEST_ID>" \
  --environment-registry "<ABSOLUTE_SESSION_REGISTRY_PATH>"
```

Approval is valid for 30 minutes, works once, and applies only to the exact
request and session. If it expires, prepare a new preview. Permission to
overwrite a local file is separate from approval to change Oracle EPM state.
Browser/cloud transport follows [Core's executor selection](Core-SKILL.md#scope-and-execution).

## Recovery and further help

Core stops after a failed live request and never retries automatically. An
explicit read retry permits one additional attempt. For an uncertain mutation,
check Oracle state before resubmission and follow the
[approval procedure](references/approvals.md).

Reuse a usable session after a non-authentication failure. For authentication
rejection, replacement credentials, or refresh recovery, use
[Auth recovery](../Auth/references/authentication.md#failures-and-credential-changes).
See [runtime and connectivity troubleshooting](references/execution-environment.md)
for local failures and the [session contract](../Auth/references/session-contract.md)
for the integration boundary.
