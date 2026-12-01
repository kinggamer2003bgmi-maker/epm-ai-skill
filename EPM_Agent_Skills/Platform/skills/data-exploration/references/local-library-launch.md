# Local Planning launcher

Run from `epm-agent-skills/Platform`:

```sh
node scripts/run-library.mjs --check
node scripts/run-library.mjs --describe get_form_data,list_plan_types
node scripts/run-library.mjs --registry /absolute/private/session/environments.json --server planning
```

The first two commands perform local discovery only. For execution, reuse the
Auth-generated registry. `--environment` selects one environment in a registry;
`--server` names the Planning binding. Keep the process alive across questions.

`--provider` accepts a trusted module returning Auth-created executors. It is
mutually exclusive with `--registry`. `--config` accepts JSON containing only
`environmentRegistry`, `environmentId`, `server` and `providerModule`; relative
paths resolve against the configuration file. Keep populated configuration out
of releases. There is no external-library or independent-authentication option.

The equivalent environment variables are `EPM_AUTH_REGISTRY`,
`EPM_AUTH_ENVIRONMENT`, `EPM_PLANNING_CONNECTION_NAME` and
`EPM_CLIENT_LIBRARY_PROVIDER`. The launcher always uses the packaged runtime.

Inputs and results are complete newline-delimited JSON records. Correlate by
request ID; preserve one session, cancel explicitly, and never replay uncertain
exports or writes. Runtime launch is not proof of service authentication.
If the host returns a running-execution handle before a reply is complete, resume/collect that same execution.
Wait for the matching complete result/error record; partial or absent output is not an empty Planning grid.
Do not close an active helper or resubmit its export to obtain the pending reply.

Use Auth for session recovery. Use public Planning error codes for operation
failures; do not print provider objects, credentials, private paths or raw
transport diagnostics.
