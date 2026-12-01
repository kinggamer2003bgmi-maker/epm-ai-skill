# EPM Client Library 0.1.15 Operation Contract

## Invocation And Results

Use the reusable library instance or persistent adapter. On command-capable hosts, start the packaged launcher once
when no instance/session exists; see [local-library-launch.md](local-library-launch.md).
Use `describe(operation)` for a required schema, `discover({keyword,tag,risk})` for compact summaries, or optional
`listOperations()` for the full allowed catalog. Reuse known schemas; none makes a Planning request. Invoke the supported operation:

```js
// epm is the host-provided EPM Client Library instance; scope is already selected by the host/user.
const { data, metrics } = await epm.invoke('list_plan_types', { server, app });
```

`data` contains the operation-specific evidence described in the tables below. `metrics` contains `elapsedMs`,
`cache` (`HIT`, `MISS`, `COALESCED`, or `BYPASSED`) and optional `ageMs` on cache hits. Do not interpret the wrapper
as a Planning grid or claim metrics certify coordinate correctness. Numeric exports are not cached.

Cache control is an optional third invocation argument, not an operation argument:

```js
const { data, metrics } = await epm.invoke('list_plan_types', { server, app }, { cacheMode: 'REFRESH' });
```

Default is `DEFAULT`; use `REFRESH` for an explicitly fresh metadata read, or `BYPASS` to skip cache reuse/storage.
The same business arguments and source/grid contracts apply regardless of cache control.

If the host exposes the optional persistent adapter instead, use newline-delimited request/response objects:

```json
{"id":"schemas","operation":"describe"}
```

`describe` returns `{id, result:{name, version, instructions, operations}}`, not a normal invocation result.
Other requests are `{id, operation, args, options?}` and return `{id, result:{data, metrics}}`. Match replies by ID.
Reuse the host's running adapter, or start it once through the launcher using existing host settings. Do not start
a new process per question or configure authentication here. For narrow schema discovery, the launcher's
`--describe <comma-separated operation names>` returns only requested schemas locally, without a provider lookup.

Collect the complete matching reply before interpreting an operation. A host may return a running-execution handle
or partial output before the library's awaited result arrives. Resume that same host execution until its terminal
result/error; waiting is not another Planning request. Do not resubmit the export or treat missing output as an
empty grid. If completion cannot be collected because of cancellation, a deadline or lost host access, report an
unverified outcome rather than claiming the source has no data. Never finalize a data-unavailable answer while its
required retrieval is still running.

Direct failures throw typed exceptions with a controlled `code`/message and optional `httpStatus`. Adapter failures
return `{id, error:{code, message, httpStatus?}}`, not successful data. Distinguish `EPM_CONNECTION_UNKNOWN`
(no resolved target) from `EPM_PROVIDER_UNAVAILABLE` (host provider failed), `EPM_PLANNING_HTTP_ERROR` (Planning
returned an HTTP error), `EPM_REQUEST_FAILED`/`EPM_REQUEST_TIMEOUT` (transport failure), and
`EPM_OPERATION_UNKNOWN`/`EPM_ARGUMENT_INVALID` (unsupported invocation). Report sanitized details, never credentials.
Known authorization, network, redirect and malformed-response stages use `EPM_CREDENTIAL_UNAVAILABLE`,
`EPM_NETWORK_FAILED`, `EPM_REDIRECT_BLOCKED` and `EPM_RESPONSE_INVALID`, with an observed HTTP status where available.
An opaque executor with an unknown failure stage retains `EPM_REQUEST_FAILED`; do not invent a more specific cause.
`EPM_EXPORT_BOUNDS` rejects an unsafe ad hoc request before Planning. `EPM_OUTPUT_UNSAFE` rejects local output
confinement violations. Authentication belongs to shared Auth. The packaged runtime accepts only Auth-created
executors bound to the selected HTTPS origin. Session recovery follows Auth;
transport controls cannot replace authentication or replay a request.

Diagnostics are optional invocation options: `{timings:true}`, not business arguments or routine prerequisites.
They add bounded stage durations to success metrics or failures. With the adapter, correlate its reply `timingId`
with the timing-only stderr record for receipt/serialization/queue/output-write stages. Host dispatch, receipt and
answer display still need host instrumentation. Durations overlap and must not be summed as end-to-end time.
For export rejections, `requestKind` and controlled `recovery` fields distinguish observed authentication rejection
from an undetermined HTTP 400 cause; neither proves an expired cookie or an unsupported filter. No diagnostic body
or automatic POST replay is used. See the performance reference before collecting timings.

## Existing REST Connections

Pass the host's requested connection name directly as `server`; the client resolves host bindings on demand.
Do not require presence in a prior `list_servers` result. Optional `use_rest_connection` takes `server` and
optional `app`, selects an existing host/local connection, and returns nonsecret context with `connectionReused`.
It does not store credentials, add a server or probe Planning. A missing shared Auth executor is a process-binding
limitation, not a request for a second EPM setup. Server-creation tools are not ordinary exploration prerequisites.

Use the library's discovered operation schema. The names below are the aligned library's operation names.
Arguments are library operation arguments, not direct REST requests. Most operations accept optional `server` and
`app` for an existing host-managed target. Supply them explicitly when context could be ambiguous. Only use tools
needed for the question; there is no mandatory connection or feature-probe sequence.

## Context And Metadata

| Operation | Relevant arguments | Returned evidence in `data` |
|---|---|---|
| `get_context` | None | `context`: nonsecret task context, not authentication or user POV. |
| `use_context` | `server`, `app`, `planType`, `cube`, `form`, `dashboard` | `context`; does not make a Planning read. Prefer explicit per-call scope for multi-target work. |
| `list_applications` | Optional `server` | `applications`, `contextUsed`; may select the configured default application, which is not proof of user intent. |
| `list_plan_types` | Scope only | `planTypes`; names may be `planTypeName`/`cubeName`. |
| `list_dimensions` | Optional `planType`, `fields` | `dimensions`; selected/context plan type narrows the result. Application-wide results union public cube dimensions and retain `availablePlanTypes`. |
| `get_app_summary` | Optional `fullHierarchyThreshold`, `aliasTable`, `dimensionsToInclude` | Markdown `summary`; orientation only, not the default business-question discovery. |
| `get_objects` | `objectType` or `id` (or typed `query` containing either); optional `nameContains`, `offset`, `limit`, `fields`, `orderBy` | `items`, counts/paging when returned. Limit 1-250. Use `Form` or `Composite Form`; verify a Composite Form is a Dashboard before Dashboard retrieval. |
| `get_user_pov` | Scope only | `userPov`: recent Planning state, a hint rather than intent. |
| `get_substitution_variables` | Optional `name` | `substitutionVariables`. Full list is needed for cube-specific overrides of `ALL`. Do not display credential-like variables; this client has no automatic redactor. |
| `get_user_preferences` | Scope only | `preferences`: effective user display settings, already including application defaults. |
| `get_exploration_context` | Optional `planType`, `parts`, `maxItems` (1-1000) | One grouped operation for requested `planTypes`, `dimensions`, `userPov`, `userPreferences`, `substitutionVariables`; defaults to plan types only. Dimensions require a verified cube. Reuses fresh complete parts from individual reads and overlapping bundles without renewing expiry. Returns per-part results/window/paging, status and current cache/timing stages, including unattempted parts after authentication failure. Failed parts are not cached; no numeric export. |

For `list_dimensions`, always pass the verified `planType` when resolving a cube intersection. To inventory all cubes,
list plan types and request each explicitly; omission may inherit a selected plan type. Do not try to clear context
using an empty string: this client ignores empty navigation values. Switching the application clears dependent
selections, but changing only a plan type need not clear a Form/Dashboard selection. Always verify the actual source.
There is no `sessionId` or `environmentRegistry` argument required by this skill. `cacheMode` belongs only in invocation options, not operation arguments. Discovery optionally
accepts `responseMode:COMPACT|FULL`; COMPACT is the default and removes only duplicate top-level evidence.

## Grounding And Structure

| Operation | Relevant arguments | Returned evidence in `data` |
|---|---|---|
| `discover_by_business_concept` | `text`; optional `planType`, `locale`, `conceptLimit` (1-20), `limitPerType` (1-100), `objectTypes`, `dimensions`, `responseMode` | `discovery`, `explorationPlan`, `explorationGuidance`, optional `semanticPov`. One distinct business question per call. COMPACT retains the plan and semantic POV once, at top level; candidates, paths and completeness remain unchanged. |
| `prepare_exploration` | Same discovery inputs plus optional `requiredSlices` (1-20), `candidateFormNames` (1-100), `includeDiagnostics`, `responseMode` | Same grounding, plus optional `formSlices.request/result` using already resolved correlated selections. At most two Planning requests, no numeric export or automatic member choice. Replaces discovery plus optional Form-slice checking; do not run both discovery tools for the same question. |
| `resolve_business_concepts` | `text`; optional `locale`, `limit` (1-20) | `resolution`: candidates only, not values. |
| `search_business_concepts` | `text`; optional `locale`, `limit` (1-20) | `result`: curated keyword/phrase matches. |
| `list_business_concepts` | Optional `responseMode` (`COMPACT`/`FULL`, default FULL), `nameContains` (one literal string or 1-20 strings) | `businessConcepts`; opt-in `selection` reports local counts and projected fields. Matching is case-insensitive OR over code/display name, not semantic search. COMPACT retains id, code, displayName, description, source, status and parentId. One unchanged REST read; no result cache. Returned `sourcePaging` describes server paging, not filtered completeness. Reuse the first result within the question rather than relisting to filter or format it. |
| `get_business_concept` | `codeOrId` | Full `businessConcept`; use for required fields absent from available evidence, an explicit full-definition request or a write-preservation read, not routinely after listing. |
| `get_business_concept_coverage` | Optional `objectTypes` (`Form`/`Dashboard`), `limit` (0-1000), `includeUnassociatedReferences`, `referenceLimitPerArtifact` (0-1000) | `result`: read-only coverage audit, not persisted inference. |
| `list_business_concept_associations` | Optional `concept`, `relationship`, `objectType`, `objectName`, `objectPath`, `offset`, `limit` (1-5000) | `associations`, `totalResults`. Use typed filters; the client serializes its query. |
| `get_semantic_foundation_context` | Scope only | `semanticFoundationContext`: wrapped calendar, plan types, substitution variables, scenario time ranges. |
| `resolve_semantic_pov` | `text`; optional `planType`, `formName`, `locale`, `timeIntent`, `pov` | `semanticPov`: proposed selections and correlated time tuples, not data. |
| `list_semantic_context_intersections` | Optional `offset`, `limit` (1-100) | `items` and returned paging evidence. |
| `get_semantic_context_intersection` | `id` (UUID) | `intersection`: exact administrator-authored tuple. |
| `find_forms_by_slices` | `requiredSlices`; optional `preferredSlices`, `candidateFormNames`, `includeDiagnostics`, `headerPreviewLimit` (0-100), `headerPreviewFormLimit` (0-50) | `matches`, `summary`, optional `diagnostics`. Each required slice is an alternative; dimensions within it must coexist. |
| `get_form_definition` | `idOrName`; optional `includeDimensionProperties`, `includeSegmentProperties`, `includeAllProperties` | `formDefinition`: saved structure/options. |

Use only the operation arguments listed above or exposed by the library schema. Discovery does not accept navigation,
suggestion, `objectFields` or `memberFields` controls. Do not invent arguments or assume they were applied when dropped
by an older schema.

## Member Resolution

| Operation | Relevant arguments | Returned evidence in `data` |
|---|---|---|
| `search_members` | Literal `text`, 1-10 `dimensions`; optional `planTypes`, `matchModes`, `searchFields`, `aliasTableNames`, `fields`, `excludeExpensivePropertiesByDefault`, `offset`, `limit` | `members`, `totalResults`, `hasMore`, `resolution`; members carry `matchEvidence`. Application-wide when `planTypes` is omitted, even with an active cube. |
| `evaluate_member_selection` | `dimension`, `memberSelectionString`; optional `planType`, `aliasTableName`, `fields`, `offset`, `limit` | `members`, `totalResults`, `hasMore`, `completeness`, `window.mode:CLIENT`. Requires an explicit/context cube. |
| `get_member` | `dimension`, `member`; optional `depth` (0-5 inline), `fields` | `member`: application-level hierarchy. Verify cube membership separately. |

Read [member-search-and-hierarchy-contract.md](member-search-and-hierarchy-contract.md) for identity/completeness
decisions. The obsolete `suggest_members` tool is absent. Neither search nor selection accepts `q`, and selection
does not accept `expectSingleMember`. No internal member fallback exists. Full hierarchy file export is an explicit
metadata-export request only: `get_member` then accepts `depth:-1`, a relative `outputFile` under `.epm-output/`, and
optional `overwrite:true` when replacing that file is part of the explicit request. Do not ask for the same
confirmation again. Never use unbounded hierarchy output for an ordinary analytical query.

Examples below use the persistent adapter's `id`/`operation`/`args` request envelope. They assume an already selected
host context; add explicit supported `server`/`app` scope for multi-target work. Placeholder scopes are not credentials.
For direct calls, pass the same `args` to `invoke(operation, args)` without the adapter envelope.

```json
{"id":"example-1","operation":"search_members","args":{"text":"Hotel Expense","dimensions":["Account"],"planTypes":["<verified-cube>"],"matchModes":["EXACT","CONTAINS"],"searchFields":["NAME","ALIAS"],"offset":0,"limit":25}}
```

```json
{"id":"example-2","operation":"evaluate_member_selection","args":{"planType":"<verified-cube>","dimension":"Entity","memberSelectionString":"IDescendants(\"Total Entity\")","fields":["id","name","path","parentName"],"offset":0,"limit":25}}
```

## Numeric Retrieval

For `get_form_data.form`, prefer the returned Form ID; its supported exact name is also valid. A library/folder path
is navigation evidence, not a supported Form locator. Reuse the available ID/name without another discovery call.

| Operation | Relevant arguments | Evidence in `data` and restriction |
|---|---|---|
| `get_form_data` | Optional/context `form`; optional `pageMembers`, `filterMembers`, `overrideMembers`, `rulePrompts`, `displayMemberAs`, `memberAliasDelimiter`, `forceStartExpanded`, `fields`, `selectedAnswerContract`, `resultSelection`, `maxRows`, `maxColumns` | POST Form export with configured load rules, `source.kind:FORM`, `source.retrievalMode:FORM_EXPORT`, `sliceEvidence`, grid/window and lifecycle disclosure. `resultSelection` projects exact complete row/column header tuples locally before windowing; original indices, all duplicate matches and unmatched tuples are disclosed. No REST filter or numeric cache. |
| `get_dashboard_definition` | Optional/context `dashboard` (ID or exact name) | `definition`: saved public definition including component `key`, `formOptions`, `form`, visualization/layout. Planning enforces read authorization; a successful read does not establish edit permission. |
| `get_dashboard_data` | Optional/context `dashboard`; optional `components`, `globalPov`, `componentPov`, `componentRulePrompts`, `svOptions`, `selectedAnswerContract`, `maxRows`, `maxColumns` | POST export values by default (`DASHBOARD_EXPORT`), source protocol/status and rule failures. Explicit `svOptions.includeData:false` returns `STRUCTURE_ONLY`, `valuesAvailable:false`. |
| `export_data` | Optional/context `planType`; required `gridRequest`; optional `selectedAnswerContract`, `maxRows`, `maxColumns` | `source.kind:AD_HOC_EXPORT`, returned retrieval provenance, `sliceEvidence`, grid/window. |

`get_form_data.pageMembers` and `filterMembers` are string arrays, not dimension maps. The supported `displayMemberAs`
values are `User Preference`, `Member Name`, `Member Name Then Alias`, `Alias Then Member Name`, `Alias`, and
`AI Friendly`. Omit this optional argument by default so Planning chooses its default display behavior.
Explicit `User Preference` fails on the tested deployment; omission and Member Name succeed. Do not infer that
successful omission proves alias preferences were applied. Use identity-rich analysis labels when needed, but present labels according to Form/component options
then user preferences. Resolve formatting field-by-field; these tools do not assemble `displayPreferences` or
`numericContext` automatically.
Use available resolved labels and scoped aliases for presentation without changing canonical identity or requesting
additional metadata. See `result-contract.md`. Do not assume missing preference fields imply Member Name mode.

Optional `get_form_data.expectedContext` maps explicit canonical POV/page dimensions to member names for a local
check before projection. It is not sent to Planning and does not apply overrides. Set supported `overrideMembers`
or known ordered `pageMembers` before the export when needed. `contextValidation` reports MATCHED, MISMATCH or
UNVERIFIED for those selections only. Row/column tuples and reporting meaning still need validation from the
returned evidence; a missing or alias-only identity cannot prove a mismatch. Do not automatically repeat the export.
Empty member strings and the same literal in both filters and overrides are rejected locally; a cross-member
dimension conflict cannot be inferred without source evidence. HTTP 400 does not identify which contract failed.

For `resultSelection`, an unknown axis order is a reason to omit the projection on the first export. Incomplete tuple
lengths return `selection.applied:false`, `status:INCOMPLETE_HEADERS`, expected lengths and the ordinary bounded grid
in the same response. Inspect that grid locally, not with another export. An exact complete tuple with no match is
reported separately through its empty match indices; it does not establish zero or absence of all source data.

Keep the default 50-by-50 window. Form `maxRows`/`maxColumns` accept 0-5000; Dashboard and ad hoc bounds accept
1-5000. Form zero disables only the display window and is appropriate only for a verified small population.
Ad hoc requests require explicit literal row/column axes and literal POV selections. The library counts segment
Cartesian products before execution, enforces the requested row/column bounds and a 250000-cell request ceiling,
and rejects expanding expressions, variables, ranges, wildcards, automatic segment correction and incomplete axes.
Resolve selections separately or use a compatible saved Form; expression-like literal names need a Form rather than
an invented quoting rule. `requestBounds` records the explicit request population. It does not prove a server-enforced
evaluation or time cap. Form/Dashboard display windows remain client-side; bound their supported filters separately.

```json
{"id":"example-3","operation":"get_form_data","args":{"form":"<verified-form>","pageMembers":[],"filterMembers":[],"maxRows":50,"maxColumns":50,"selectedAnswerContract":{"operation":"TREND","selectionBasis":"NEW_SHAPE","rationale":"The question requests ordered period values."}}}
```

```json
{"id":"example-4","operation":"get_dashboard_definition","args":{"dashboard":"<verified-dashboard>"}}
```

```json
{"id":"example-5","operation":"get_dashboard_data","args":{"dashboard":"<verified-dashboard>"}}
```

Numeric data is the default; use `svOptions.includeData:false` only for explicit structure-only retrieval.
Preserve returned formats and suppression evidence. Optional POV maps and component keys scope the
export; callback prompts are allowed for configured load rules. Match definition/export by `key` (`paneId_position`),
not index. Preserve applied POV, dataProtocol, component status and dashboardRuleFailures. Do not automatically retry
Form/Dashboard exports after a timeout or indeterminate failure; do not use GET data as fallback.

`export_data.gridRequest` contains an axis-based `gridDefinition`; POV members are flat and aligned to dimensions.
Each row/column segment contains one member list per axis dimension, cross-joined inside that segment. Keep
correlated time tuples in separate segments. Use real member names, not aliases. The library argument schema uses
`formatPercetageAsPercent`; preserve that spelling when supplying it.

```json
{"id":"example-6","operation":"export_data","args":{"planType":"<verified-cube>","gridRequest":{"gridDefinition":{"povAxisDefinition":{"dimensions":["Scenario","Version"],"members":["Forecast","Working"]},"rowAxisDefinition":{"dimensions":["Entity"],"segments":[[["Sales Region"]]]},"columnAxisDefinition":{"dimensions":["Years","Period"],"segments":[[["FY26"],["Jan","Feb","Mar"]]]},"suppressMissingRows":true,"suppressMissingColumns":true},"exportPlanningData":true,"formatPercetageAsPercent":true},"maxRows":50,"maxColumns":50,"selectedAnswerContract":{"operation":"TREND","selectionBasis":"NEW_SHAPE","rationale":"Return validated period values for the requested trend."}}}
```

This example illustrates nesting, not a complete real cube. Assign every verified nonattribute dimension exactly
once before retrieval. Optional suppression flags do not replace slice validation. The library owns route selection;
do not send the grid directly or substitute another operation after a rejection. Form/Dashboard exports use their
own operation arguments and lifecycle behavior.

## Other Exposed Operations

Prefer first-class library operations. Optional host-approved generic reads are disabled by default; use one only
when its discovered schema and host policy explicitly support the exact bounded operation. This is not permission
to call HTTP directly or evade missing arguments, rule exclusions or authorization. Typed exceptions or adapter
`error` responses are failures even if the adapter exchange completed;
preserve sanitized server error details. A returned business status indicating failure or partial success must also
be honored; a successful invocation wrapper is not proof that every component or write succeeded.

Business Concept governance and semantic workbook imports follow direct user instructions through shared Auth
and server authorization. Preserve unrelated associations and use returned read-back/verification evidence without
repeating checks the operation already performed. Fetch additional state only for a remaining evidence gap. For Form-authoring,
data-import and other writes, the existing host approval, drift and verification controls still apply.
Semantic workbook export creates a server Outbox file and requires administrator access; it is not a feature probe. Workbook `VALIDATE`
reads an existing Inbox file without mutation; `MERGE`/`REPLACE` are not read-only.
