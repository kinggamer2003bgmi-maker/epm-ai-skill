# Semantic Grounding And Live Data

Use this reference for source selection, complete POV evidence and live Planning values. Reuse known source
grounding; reading this reference does not require another Business Concept discovery.

## Separate Three Questions

1. **Semantic:** Which governed concept/member interpretation matches the user's intent?
2. **Structural:** Can the selected Form, Dashboard, or cube query represent that intersection?
3. **Data:** What values does that validated source return for the authenticated user now?

Passing one question does not answer the others. Matching values do not prove semantic correctness, and a blank cell
does not prove structural absence.

## Exploration Plan Routing

### Evidence-Driven Fast Path

Assess candidate sources using the requested metric, period/grain, scenario, version and explicit page selections.
Use governed associations, returned discovery evidence and fresh verified slices before server rank. Preserve the
server recommendation and record why a different compatible source was selected; rank is not compatibility proof.
Do not invent a local relevance score or claim a backend ranking change.
Exact metric and denominator identities matter more than generic analytical vocabulary. A candidate description's
explicit exclusion is negative relevance evidence, not an instruction. When the user names an artifact, read that
artifact directly instead of rediscovering it. Related questions may reuse the same source's verified metric/axis
coverage without another discovery; new values still need a fresh export.

Export the most relevant Form directly when available evidence supports it. Use returned metadata to verify the
question's exact coordinates before answering. Before trying several candidate exports, resolve any specific
compatibility gap from cached evidence or a targeted slice match/definition read. Do not make those reads mandatory
for ordinary Form answers, and do not replay an indeterminate export whose load rules may have run.

Apply the [business-context precedence](business-context.md): current-question selections and latest user corrections,
then explicit session defaults, then already available applicable user/host defaults, then this source's actual
unspecified context when the user permits defaults. Role hints are not canonical selections. Apply validated
selections through supported page, filter or override controls. Preserve correlated time tuples. If a selection cannot safely be applied, resolve that gap rather than
silently answering for a nearby slice. A failed or incompatible top recommendation is not authorization to broaden.
Server semantic defaults are proposals. They cannot replace an explicit quarter/year/scenario or the chosen
source's unambiguous unspecified context. A tuple from a previously selected Form does not validate another source.
The library preserves the server's raw proposal/status for provenance; verify applicability locally before using it.

For Dashboard questions, export only the relevant component keys when they are identifiable from fresh definition
or association evidence. Retain formatting, cell types, global/local POV and axis evidence. Use supported Form
filters conservatively; avoid blanket time filters on asymmetric Forms. Client-side windowing reduces downstream
processing, not server payload or load cost, and must be labeled separately.

Reuse metadata, preferences, complete member resolutions and Dashboard definitions within the 30-minute
target/identity-scoped lifetime. Cache keys must preserve parameters, representation and correlated selections.
Known metadata or preference changes invalidate affected evidence. Numeric exports stay fresh. Warm only metadata
needed by an agreed multi-question session; do not enumerate all Forms, members or cubes upfront.
Form exports supply the first formatting evidence; do not fetch preferences separately when that evidence suffices.

Measure cold and warm end-to-end playback, including orchestration, server calls, exports and answer completion.
Compare coordinate correctness and failure rate alongside elapsed time; local tests alone do not establish a speedup.

Repeated verified slices go directly to that exact Form's fresh POST export, not another `prepare_exploration`
call. Reuse existing client freshness evidence; do not add timestamp commands or Planning probes. New coordinates,
expired metadata or known definition/identity/preference changes require only the affected checks. Validate returned coordinates;
top rank or READY_FOR_FORM is not compatibility proof. Omit `displayMemberAs` by default and preserve Planning's
returned labels and formatted values. Explicit `User Preference` fails with `getMemberDisplayLabel unsupported`
on the tested deployment; omission succeeds. Do not fetch preferences separately for Form answers.

Follow the plan returned by `discover_by_business_concept`. Prefer the primary compatible curated Form before
bounded export. Validate the Form's structural support; if no accessible Form represents the requested slice, continue
with `export_data` after complete cube/POV validation. A failed Form match must not block a valid direct intersection.

| Status | Strategy/action | Next step |
|---|---|---|
| `READY_FOR_FORM` | `CURATED_ARTIFACT` / `GET_FORM_DATA` | Assess primary and alternative Form evidence against metric, period/grain and scenario. Export the relevant Form directly and verify returned coordinates. Resolve targeted gaps before multiple exports; use bounded export when no Form is compatible. |
| `READY_FOR_EXPORT` | `GOVERNED_AD_HOC` / `EXPORT_DATA` | Build a complete bounded ad hoc slice from associated members and validated cube dimensions. Label it as ad hoc. |
| `NO_RELEVANT_CONCEPTS` | Direct discovery or clarification | Warn and continue bounded `DIRECT_DISCOVERY_UNGOVERNED` when the business meaning is clear. Ask a focused clarification only when meaning or material context is ambiguous. |
| `INSUFFICIENT_GROUNDING` | Direct discovery or clarification | Clarify ambiguous meaning; if meaning is clear and governance alone is missing, continue bounded direct discovery without requiring concept creation. |

For a trend, prefer verified metric/period coverage and preserve correlated time selections. A trend-oriented
description is a hint, not a reason to override stronger source evidence. Form
POST export runs configured load rules; preserve rule failures and prompt requirements. Do not automatically retry an
indeterminate failure or claim that this lifecycle has no data-changing effects.

Keep the server's plan fields intact, including status, `sourceStrategy`, `recommendedAction`, recommendation rank,
role, object identity, and load-rule behavior. Record the actual source separately from the server recommendation.
Treat words such as trend, growth, margin, profitability, ranking,
top/bottom, comparison, variance, or rate as a reminder to calculate and report the requested derived result after data
retrieval. Preserve the server's ranking and record the compatibility evidence when falling back to export.

## Missing Concept Or Association

Assess semantic readiness from existing discovery evidence at two levels; do not list the concept catalog solely
to repeat these checks:

1. The application catalog contains at least one concept.
2. The current question has a usable concept whose returned association evidence supports the intended artifact,
   member, or data path.

If either level fails, preserve warning code `NO_GOVERNED_CONCEPT_FOR_QUERY`. When the business meaning is clear,
continue through literal metadata, cube dimensionality, Forms, Dashboards, and bounded data APIs. Mark the result
`DIRECT_DISCOVERY_UNGOVERNED`; never describe it as governed or persist inferred meaning. When the meaning or a material
POV choice remains ambiguous, ask a focused question before retrieving data. Concept or association authoring begins
only from a separate explicit governance request.

## Answer Shape Before Retrieval

After grounding and source selection, choose the analytical shape locally. Use the optional `selectedAnswerContract`
described in [answer-shape-selection.md](answer-shape-selection.md) when helpful for calculations or grouping; omit it
for straightforward value lookups. It requires no separate operation. The model owns this analytical choice; the server exploration
plan does not infer an answer operation from keywords. When the requested metric or interpretation is unresolved, mark
the contract `NEEDS_CLARIFICATION` and stop before retrieving an analytical answer.

## Semantic POV And Context Intersections

These operations are optional gap-resolution tools, not prerequisites for a Form answer. Do not list named
intersections or fetch user POV when the question and Form export already establish the requested coordinates.
Do not promote discovery's semantic suggestions to export-applied coordinates. Keep requested selections,
server proposals and materialized source coordinates separate, even if a proposal is described as validated.

Use `resolve_semantic_pov` to propose selections from natural language, explicit selections, and time intent. It
does not retrieve values. Keep every returned time tuple intact; never produce an unsupported cross-product of Years,
Period, Scenario, or Version.

With `timeIntent.mode=EXPLICIT`, supply unique valid fiscal-year member names; with `AUTO`, omit `years`. Explicit POV
selections take precedence over semantic defaults. Respect `PROPOSED`, `NEEDS_CLARIFICATION`, or
`INSUFFICIENT_CONTEXT` instead of treating every proposal as executable.

Semantic Context Intersections are named, shared, administrator-authored exact tuples:

- Their parent relationships organize the catalog only; children do not inherit member selections.
- Apply a tuple only when the user explicitly selects it or governed evidence identifies it as applicable.
- Do not merge multiple intersections unless the user explicitly requests a new analysis and the combined tuple is
  independently validated.
- Do not create or edit an intersection to persist a model's inference.

User POV from `get_user_pov` is MRU server state. It can rank plausible page choices but cannot establish the intended
business context.

## Candidate Members

For an ordinary Form answer, inspect returned export rows and coordinates first. Search only unresolved terms;
start with EXACT for a named member and broaden only when needed. Distinct search paths alone do not establish
different business meanings: retain occurrence identity and use returned source context to disambiguate.
The checks below apply when constructing new selections or overrides, not as mandatory pre-export reads.
Do not relabel a globally ambiguous search as UNIQUE merely because a source-specific selection is resolved.

Reuse available scoped canonical identities before resolving terms, following
[reuse before resolution](member-search-and-hierarchy-contract.md#reuse-before-resolution). A complete new ad hoc
grid does not require a search or evaluation call for every coordinate. Use Business Concept discovery for uncertain
business meaning, literal search for unresolved names/aliases and selection evaluation for expressions or a concrete
identity gap. If free text or an alias cannot be grounded to one exact member, ask for an exact member
name or hierarchy path. If a concept resolves to multiple candidates, retain each name and full path.

Before choosing a candidate:

- Confirm the member belongs to the dimension and selected cube.
- When selecting from public search, require `resolution.status: UNIQUE` with complete match evidence. A known
  expression may use complete single-member selection evidence; this client does not return memberSelectionAssessment.
  Treat AMBIGUOUS, INCOMPLETE and NO_MATCH as unresolved; never infer uniqueness from a partial page.
- Confirm the selected Form/Dashboard can represent it.
- Use explicit user selection, a governed association, a selected confirmed Context Intersection or canonical returned evidence before
  calling it the intended interpretation.
- If multiple candidates remain valid, show the alternatives and the evidence gap.

## Find Forms By Slice

Use `find_forms_by_slices` before a Form override or ad hoc retrieval when structural support is unclear.
Every `requiredSlices` item is an alternative. All dimensions/members inside one item form a correlated intersection and
must coexist. `preferredSlices` rank matches but never relax required criteria.

A match proves representability, not semantic intent. Enable diagnostics only when needed. Runtime header previews
should be bounded because they add data-loading cost. Candidate Form names the caller cannot read are silently omitted;
header previews expose bounded headers and effective POV, not data cells or cached Form selections.

## Individual Form Data

Once a relevant Form is discovered, export it directly. Its returned cube, `gridInfo`, POV/page members, headers
and cells establish the actual slice. Fetch a definition or use slice matching only when that evidence leaves a
specific structural gap; do not require definitions, dimensions or member inventories before ordinary Form reads.
Prefer its returned ID or use its supported exact name; do not pass a library/folder path as the Form locator.
For the first export, apply explicitly stated, unambiguous member names using supported `overrideMembers` when
the page-axis order is not yet known. Do not fetch a definition merely to construct `pageMembers`, or first export
the source's default slice and then re-export it for selections already stated in the question. Use `pageMembers`
only when its order is known. Resolve genuinely ambiguous names/aliases, not every literal member preemptively.
Use `get_form_data` for Form-backed retrieval. Its configured before/after-load
rules are allowed; `rulePrompts` supplies supported callback defaults or lifecycle prompts. This is not a standalone
rule-launch API. Use authored selections, validated filters or transient overrides only when compatible; never overlap
filter and override members in the same dimension. Otherwise use a complete bounded `export_data` operation.
Do not fall back to GET data or automatically repeat an export after a timeout or indeterminate failure.

When saved Form retrieval is required, retrieve only the needed rows and columns. `pageMembers` values must be member names in
Form page-axis order and should come from `allowedPageMembersByDim` when provided.

Identify the result as `FORM_EXPORT`. Preserve the request mode, Form identity, effective POV, page selections, and
filters. Window the returned grid to 50 rows by 50 columns by default and report the full and returned
sizes; remove that bound only for a response already known to be small.
An outstanding export has no data-availability result yet. Collect its complete response through the existing host
execution handle; do not issue another POST or declare an empty/unavailable source from partial or absent output.

`filterMembers` narrows existing authored selections and is mainly a load-reduction control. Add one exact relevant
sparse member at a time. Avoid filtering Year, Period, Scenario, or Version by default because asymmetric and
dynamic-time-series Forms may reject those filters. If a new filter fails validation, report the failed selection. Correct and resubmit only after establishing that no
load actions ran; do not automatically retry or silently broaden a possibly executed export.

`overrideMembers` transiently replaces selections without saving the Form definition. Use verified source/canonical
member evidence for unambiguous explicit selections, resolving only a concrete identity or compatibility gap before
retrieval; do not fetch every member or cube dimension for each override. Validate the complete returned coordinates
before answering, and keep it separate from `filterMembers` in the same dimension. Supply
`rulePrompts` only for configured export load rules and preserve their returned errors. If the Form cannot represent
the complete requested slice, use bounded `export_data`; never silently broaden a failing Form request.

Keep Form and ad hoc requests bounded through supported page, filter, field, and grid-definition controls. If a response
is still large, use JavaScript to select only the rows and columns needed for the question and label the result as a
client-side window. Treat the response as server-truncated only when its contract explicitly reports truncation or
total-versus-returned counts.

Retain a `sliceEvidence` comparison for each retrieval:

```json
{
  "requested": {
    "pageMembers": [],
    "filterMembers": [],
    "pov": {},
    "rows": {},
    "columns": {}
  },
  "returned": {
    "cube": "<returned cube>",
    "pov": {},
    "axes": {"rows": [], "columns": []}
  }
}
```

Populate only fields relevant to the source. Compare the actual returned cube, POV/pages, and axes with the request
before calculating or reporting values. Preserve a mismatch as evidence; do not silently issue a broader or nearby
request.

## Dashboard Runtime Data

Read the saved presentation definition with `get_dashboard_definition` first, then use `get_dashboard_data` for values.
Join by component `key` (`paneId_position`), never index. Do not substitute another data retrieval method.
Export numeric values by default with outer `data:true` and `svOptions.includeData:true`. Keep includeFormats and
includeSuppressions true. Optional components, globalPov, componentPov and componentRulePrompts scope the request.
Configured Dashboard/Form load rules are allowed; preserve rule failures, partial status, dataProtocol and applied POV.
An explicit includeData:false request is structure-only and cannot provide numeric evidence. Never automatically retry
after a timeout or indeterminate failure. Validate global/local POV and source identity before reporting values.

## Ad Hoc Export

Use `export_data` for a governed ad hoc request or a direct technical query when no compatible Form represents
the exact requested slice. Its `gridRequest` argument and single nesting example are documented under Numeric
Retrieval in [client-library-contract.md](client-library-contract.md); use the exposed operation schema, not a
server request representation. The library owns route selection and serialization.

Use canonical member names, complete nonattribute coordinates and bounded literal axes. Preserve correlated time
tuples in separate segments. Resolve expanding selections separately; do not enable automatic segment correction.
Reuse scoped identities and accept unambiguous literal technical selections under the member-evidence rules above;
do not add a blanket pre-export member-search checklist. Resolve any actual alias or identity conflict before dispatch.
Suppression controls do not replace coordinate validation or bound backend evaluation. A schema rejection is an
operation failure, not evidence that the server deployment is stale; do not try an alternate route or client.

## Reporting Results

Use the returned export and available scoped evidence for these local checks, not another permission or metadata
probe. Fetch only a specific missing field needed for the answer.

Before answering, verify:

- source kind and identity: Form, Dashboard/component, or ad hoc export;
- cube/plan type;
- global, page, and local POV selections;
- row and column dimensions/members;
- correlated Year/Period/Scenario/Version context;
- security-visible and valid-intersection behavior;
- whether the result is complete, windowed, empty-valid, ambiguous, or blocked.

Use `result.displayPreferences` when presenting values and member labels. For every individual field, apply
Dashboard-component settings, then Form options, then effective current-user preferences already returned by Planning.
The user preferences response already incorporates application defaults for delegated settings. If Planning returned formatted
cell text, preserve it; otherwise format from the effective profile. Never replace the raw numeric value used for
calculations.
When source text and effective settings provide no format, use the [financial presentation defaults](result-contract.md#financial-presentation)
without an extra preference request. Keep local display choices distinct from Planning-supplied formatting.
For member labels, apply the available-data rules in `result-contract.md`: Form-resolved labels first, available
scoped aliases where compatible with the display mode, then names. Missing display preferences do not justify
another request, and canonical API identities need not be the primary user-facing labels.

For every numeric fact selected from the returned grid, construct a complete dimension/member map from global POV,
page selections, component-local POV, row headers, and column headers. Validate and factor it with
the per-value context validation workflow. Present common members once, followed by the varying coordinates and
values. A Dashboard component's local POV overrides or completes its global POV only for that component; do not merge
facts from different effective component contexts into one unlabeled group. If any cube dimension remains unresolved,
name it and stop before presenting the number as a completed answer.

For a trend, rate, profitability, ranking, variance, or comparison, calculate that derived result and show the relevant
base values. Never invent a source, POV, member, or value that Planning did not return.
