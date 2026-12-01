# Strategic Modeling

This is the Strategic Modeling domain in the `epm-agents-skills` package. Keep it
beside `Auth`, `Core`, and `Platform`. Load the package router or
[domain entry point](StrategicModeling-SKILL.md); the three group guides are supporting documents.
The source remains a release candidate. Model building is reserved.

This candidate builds on the supplied `1.0.0-rc.3` SM distribution. Its
supporting guides declare upstream revision `1.0.0-rc.2`; these are source
revisions, not separate installed skills. The integrated domain keeps the name
`epm-strategic-modeling`, shared Auth, and its existing regression tests. The
upstream root-only trace selection is preserved under this domain name; the
optional `clientSelectedGuide` identifies a guide separately. The bundled
chat-confirmed execution is the `1.0.0-rc.5` change. See
[package provenance](references/manifest.json) for the source and integration
metadata.

Use maintained Node.js and the Python runtime required by
[Auth](../Auth/Auth-SKILL.md). No npm installation is required. For authentication,
follow Auth and reuse its generated private environment registry. Domain setup
accepts that registry; it has no separate credential configuration.

Run offline checks from this folder:

```sh
node scripts/doctor.js
node scripts/verify-package.js
```

The source repository retains tests and release builders; they run before
packaging and are not shipped in the customer archive. The integrated customer
ZIP includes one `epm-agents-skills/` root with the root router and four sibling
domains. It excludes tests, private sessions, credentials, dependency caches,
and macOS metadata.

Start the persistent JSON launcher with the registry returned by Auth:

```sh
node scripts/epm_sm.mjs --environment-registry /absolute/path/to/environments.json --connection-name demo
```

Optional `--environment <id>` selects a record in the Auth registry. Keep the
launcher running between proposal and execution. Show the proposal in chat and
wait for explicit user approval before invoking `sm.execute-proposal` with its
`proposalId` and `confirmedDigest`. No desktop dialog is required.
`--host /absolute/path/to/host.mjs` may supply transport configuration.
`--python /absolute/path/to/python3` selects Auth's interpreter. See
[host integration](references/host-integration.md) for the execution contract.

Send one JSON request per line. Discovery and description work without an Auth
session and do not contact Oracle:

```json
{"id":1,"action":"discover","filter":{"keyword":"compare"}}
{"id":2,"action":"describe","operation":"sm.compare"}
```

Invoke the chosen operation with explicit product, connection alias, application,
and model. The alias selects the configured Auth connection; it cannot replace
its target or opaque credential/session identity. For example:

```json
{"id":3,"action":"invoke","operation":"sm.models","arguments":{"product":"strategic-modeling","server":"demo","application":"EPBCS"}}
```

`EPBCS` is an example application, not an automatic product selection. A useful
starting request is: “Use Strategic Modeling with my Auth connection named demo,
application EPBCS and model Sales US. List scenarios and periods, reuse that
context, and request approval for scenario changes.” Replace the example values
with the selected connection and model.

For optional execution evidence, add top-level `traceMode: "summary"` or
`"detailed"`. The default is `"off"`. Supply
`clientSelectedSkill: "epm-strategic-modeling"` only from actual client selection;
`clientSelectedGuide` may identify `data-exploration`, `scenario-automation`, or
`eps-scenario-automation`. These are client-reported, not verified by REST.

The layout follows Core:

```text
StrategicModeling-SKILL.md Domain router and shared Auth requirement
agents/                   Domain UI metadata
references/               Contracts, mappings, integration and release evidence
scripts/epm_sm.mjs         Persistent JSON launcher
scripts/epm_sm_core/       Shared SM Node runtime and Auth adapter
skills/                   Three supporting guides; reserved model-building folder
package.json              Node module metadata and commands
```

Read-only proposals do not create scenarios. Goal-driven execution requires
explicit chat approval before create/import/calculate/read-back. Direct
creation from an account list uses the same approval boundary, then reads back
scenario metadata without importing or calculating. See [testing](references/testing.md) for behavioral acceptance and
[coverage](references/coverage.json) for enabled and disabled REST operations.
