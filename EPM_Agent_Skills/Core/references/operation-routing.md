# Operation routing and inputs

Use this procedure for missing parameters, unmatched or ambiguous wording,
endpoint explanations, and operation browsing. Run commands from `Core/`.

Use offline `resolve` to select a contract before bootstrap, discover its
required inputs, or explain an endpoint:

```bash
python scripts/epm_api.py resolve \
  --query "<USER_INTENT>"
```

`--business` is optional on routing and catalog commands. Use known supplied
business metadata when available; otherwise the internal routing default is
Planning. Do not ask the user for a business process or require product discovery
before an operation. The default is a configuration assumption. Commands using
an Auth registry preserve its supplied business value and apply any fallback
without modifying the registry.

The response supplies the group, operation ID, effect, method, path, variant,
compact `input_contract`, and documentation provenance. Private User Activity Reports
contracts return `documentation_sources` with the compact JSON reference and section IDs;
public `sources` intentionally remain empty. Treat that output as sufficient;
do not read the operation's leaf documentation or browse Oracle documentation
at runtime.

If `input_contract.params_required` is false and no optional inputs are needed,
omit `--params` and do not create an empty parameter file. User-requested optional
inputs, including report date bounds, still require `--params`. Create one JSON
file containing only the needed `path`, `query`, `body`, `headers`, `files`, and
`output` containers.
`--query` selects an operation; it does not extract request parameters from text.
For `plan` and `dispatch`, use either `--query` or `--operation`, never both.
`resolve` requires `--query` and does not accept `--operation`.

## Recover a routing miss

A deterministic miss is not proof that an operation is unsupported. When the
group is known, recover offline while preserving the requested action:

```bash
python scripts/epm_api.py resolve \
  --group "<GROUP>" --query "<USER_INTENT>"
```

If needed, inspect `catalog --group "<GROUP>"` and use
the selected operation's exact summary as `resolve --query` text to obtain its
input contract. Do not infer an exclusion from unmatched wording. Once selected,
dispatch with the exact `--group` and `--operation`, without rereading the leaf.

Creating a `group`, `native group`, `EPM group`, or `Access Control group` uses
the shared operation `infra.identity.groups.add` in `identity-access-management`,
including for Planning. Do not look for a separate Planning-native endpoint.
If surrounding wording remains ambiguous, use exact
`--group identity-access-management --operation infra.identity.groups.add`.
Follow the approval workflow for this non-read operation.

EPM mail and feedback have their own task-triggered procedures linked directly
from `Core-SKILL.md`; they are supported for Planning and must not be replaced with
unrelated connectors or Planning business objects.

Use `route` only when group selection itself is the requested result. Use
`catalog` when the user wants available groups or operations, or for the offline
diagnosis above. Existing callers may use `--business` as an optional known
routing override.
