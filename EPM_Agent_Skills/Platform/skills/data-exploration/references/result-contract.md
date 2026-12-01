# Artifact, Intersection, And Data Result Contract

Use one consumer-neutral result envelope. Include only sections relevant to the selected output mode.

HspView is internal-only: retain it in complete coordinates and raw evidence, but omit it and its labels from
user-facing answers, dimension inventories, Context lines and varying-coordinate headings. This explicit hidden
dimension exception supersedes instructions to display every dimension. Do not merge distinct internal intersections.

For data queries, complete intersection/context means all non-attribute cube dimensions. Metadata-identified attribute
dimensions are excluded from per-value `fullContext` and required coordinates. Retain their requested criteria separately
in `attributeFilters` and show verified applied criteria under Filters. A stored filter criterion alone is not evidence
that the server applied it. See `slice-resolution.md` for base-member resolution and filtering requirements.

## Member Display Labels

Presentation labels and member identity are separate. Preserve canonical names, paths and full coordinate evidence
internally; use the best label already present in the selected source or reusable scoped metadata for the answer.

- Honor known Form/component display options before already available effective user preferences. If the known mode
  is Member Name, show names; if Alias or a name/alias combination, use its available resolved label or mapped fields.
- Prefer the source's resolved display label or formatted header. A string header may already be an alias: preserve
  it rather than replacing it with a canonical name from a discovery result. A known explicit option takes precedence
  when the available identity/alias fields permit it to be honored.
- When no display mode is available, use a returned display label, then an available unambiguous alias, then the name.
  Alias evidence must match the dimension, member occurrence and source scope. If several alias tables are returned
  without a selected table, do not choose an arbitrary one. Reuse a verified scoped mapping only while it remains fresh.
- If aliases collide, add canonical name or path only where needed to distinguish the members. Never use a display
  alias as an exact request/projection tuple unless that exact tuple was returned by this source.
- Do not fetch member metadata or user preferences just to improve labels. Do not infer aliases by removing prefixes,
  replacing underscores or copying another Form's labels. Unknown labels fall back to the actual returned name.

These rules cover row/column labels and every visible context member, not just the answer heading. They do not change
raw values, canonical coordinates, hidden-dimension handling or source identity.

## Financial Presentation

Honor explicit local-formatting requests. Otherwise preserve Planning-resolved formatted cell text; for unresolved
fields apply component settings, then Form options, then already available user preferences before the defaults below.
These are display defaults, not claims about Planning precision or accounting compliance. Do not fetch preferences
or additional business data solely for formatting. Apply the same rules to text, tables, charts and SVG labels.

- Use known locale grouping and decimal separators. With no locale evidence, use comma grouping and a decimal point
  consistently as a display fallback. Identify known currencies unambiguously; never invent or convert a currency.
- Use a known currency's minor-unit precision, preferably through an already available locale-aware host formatter;
  not every currency has two decimals. Other amounts and percentages default to two decimal places when unspecified;
  integral counts need no decimals. Respect each cell's unit/type instead of applying currency formatting to all cells.
- For compact displays, use one clearly labeled scale across comparable series or a table column: K for thousands,
  M for millions or B for billions. Retain full amounts in accessible detail or accompanying values. Do not apply
  monetary scaling to percentages or combine incomparable currencies/units in one unlabeled scale.
- Use returned cell/unit metadata to distinguish percentage fractions from already scaled percentages; never infer
  encoding from magnitude. A known fraction of 0.386 displays as 38.60%, not 0.39% or 3,860%. Distinguish relative
  percentage changes from percentage-point differences between rates, using a clear % or pp label.
- Use accounting-style parentheses for negative financial values unless an available setting specifies otherwise.
  Keep zero distinct from missing/unavailable values; use N/A for an unspecified missing-value display, not zero.
  A negative sign alone does not establish whether a business variance is favorable or adverse.
- Calculate with raw values and round only for display. Increase precision when rounding would hide a nonzero amount
  or a material difference. Do not alter shares to force rounded labels to total 100%; explain material rounding
  differences. Keep the source values and context traceable and distinguish fallback formatting from source formatting.

## Output Modes

| Mode | Required result |
|---|---|
| `ARTIFACTS` | Caller-visible associated artifacts with Business Concept evidence. No intersection or data is required. |
| `INTERSECTION_ONLY` | Complete cube-qualified dimensional selections. No data retrieval. |
| `INTERSECTION_WITH_DATA` | Complete intersection, live secured data, source identity, and requested-versus-returned evidence. |

For an artifact-oriented question, use `ARTIFACTS`. For a data/intersection question with no explicit output preference,
default to `INTERSECTION_WITH_DATA`. Honor an explicit request for `INTERSECTION_ONLY`. An ambiguous business meaning is
not an output preference: stop before an ambiguous override or ad hoc retrieval and return the alternatives that
require clarification. A relevant Form may first be exported to resolve source-specific row ambiguity; do not
present a numeric answer until the exported context resolves the intended meaning.

EPM Client Library `invoke()` returns `{data, metrics}`. Unwrap `data` for the operation-specific source/grid/evidence
fields below; retain `metrics` separately for truthful cache/timing reporting. The persistent adapter wraps this as
`{id, result:{data, metrics}}` and returns `{id, error:{code, message, httpStatus?}}` on failure.
Only operations whose schemas declare it accept `responseMode:COMPACT|FULL` for discovery. Analytical output modes
below are agent-owned answer shapes; never send the illustrative answer envelope as operation arguments.

Only selected business evidence belongs in an ordinary answer, not the complete tool envelope. Do not copy transport
objects, raw server diagnostics, exception stacks or local implementation/configuration details into the answer.
Artifact rule/component failures use controlled summaries while retaining failure scope, component keys, rule names,
job identifiers and success/partial/failure outcomes. Detailed investigation stays with authorized host diagnostics.
Necessary source paths are Planning artifact paths, not private filesystem paths. Do not create or forward diagnostic
or business-data exports without user authorization. Requested answer charts/SVGs may use already authorized values
on an existing host answer/artifact surface; they do not authorize another destination or unrelated export.
Library metrics are not unsolicited telemetry or business values.

## Envelope

```json
{
  "contractVersion": "1.0",
  "outputMode": "INTERSECTION_WITH_DATA",
  "status": "READY",
  "question": "Show current forecast revenue by period for Sales Region",
  "semanticReadiness": {
    "status": "READY",
    "governed": true,
    "decision": null
  },
  "concepts": [
    {
      "code": "BUSINESS.FINANCIALS.REVENUE",
      "matchStrength": "DIRECT",
      "score": 94
    }
  ],
  "artifacts": [
    {
      "id": "<server-returned-uuid>",
      "objectType": "Form",
      "name": "<server-returned-name>",
      "path": "<server-returned-path>",
      "relationship": "REPRESENTS",
      "concept": "BUSINESS.FINANCIALS.REVENUE",
      "evidenceSource": "BUSINESS_CONCEPT_ASSOCIATION"
    }
  ],
  "intersection": {
    "application": "<validated-application>",
    "cube": "<validated-cube>",
    "dimensions": [
      {
        "dimension": "Entity",
        "selectionType": "FIXED",
        "members": ["Sales Region"],
        "provenance": "USER_EXPLICIT"
      },
      {
        "dimension": "Period",
        "selectionType": "AXIS",
        "members": ["Jan", "Feb", "Mar"],
        "provenance": "SEMANTIC_TIME_CONTEXT"
      }
    ]
  },
  "retrieval": {
    "sourceKind": "FORM",
    "sourceId": "<server-returned-uuid>",
    "sourceName": "<server-returned-name>",
    "retrievalMode": "FORM_EXPORT",
    "sliceEvidence": {
      "requested": {},
      "returned": {}
    }
  },
  "data": {
    "rowCount": 1,
    "columnCount": 3,
    "returnedRows": 1,
    "returnedColumns": 3,
    "clientWindowed": false,
    "grid": "<bounded-server-data>"
  },
  "displayPreferences": {
    "precedence": ["FORM", "USER"],
    "sourceFormattedValueFirst": true,
    "effective": {},
    "fieldSources": {}
  },
  "numericContext": {
    "status": "COMPLETE",
    "cube": "<validated-cube>",
    "cubeDimensions": ["Account", "Entity", "Scenario", "Version", "Years", "Period"],
    "sharedContext": [
      {"dimension": "Account", "member": "Revenue"},
      {"dimension": "Entity", "member": "Sales Region"},
      {"dimension": "Scenario", "member": "Forecast"},
      {"dimension": "Version", "member": "Working"},
      {"dimension": "Years", "member": "FY26"}
    ],
    "varyingDimensions": ["Period"],
    "facts": [
      {
        "reference": "Jan revenue",
        "value": 100,
        "unit": "USD",
        "coordinates": [{"dimension": "Period", "member": "Jan"}],
        "fullContext": ["<all six dimension/member pairs>"],
        "sourceCell": {"row": 0, "column": 0}
      }
    ]
  },
  "ambiguities": [],
  "warnings": []
}
```

When no concept or association governs the current question, set `semanticReadiness.status` to
`NO_GOVERNED_CONCEPT_FOR_QUERY`, `governed` to `false`, and direct semantic evidence provenance to
`DIRECT_DISCOVERY_UNGOVERNED`. Continue only when the business meaning is clear; otherwise return the unresolved
alternatives. Do not represent a missing concept as an empty data result or silently persist inferred governance.

## Artifact Rules

- Preserve exact server object type, stable ID, name, path, relationship, and matched concept.
- `Dashboard` is a logical discovery bucket; retain `Composite Form` when that is the returned underlying type.
- Business Concept association evidence and direct metadata discovery are different provenance values. Do not label an
  unassociated literal search result as governed.
- Rules, Rulesets, Templates, Reports, Tasks, folders, and similar artifacts are valid results but are not grid data
  sources. Never execute an artifact merely because it was discovered.

## Intersection Rules

- Include the validated application and cube.
- Cover every cube dimension exactly once. A dimension may be `FIXED` or `AXIS`, but not both.
- Preserve ordered members and correlated time tuples. Never replace a missing member with a nearby aggregate.
- Include provenance for user selections, Business Concept evidence, literal resolution, semantic context, Form
  definition, application metadata, or target-environment rebinding.
- `READY` requires a verified cube, complete dimensionality, and resolved members. Use `DRAFT` for useful unresolved
  alternatives and `BLOCKED` for invalid dimensionality, access failure, or incompatible context.

## Data Rules

- Require the completed matching operation response before classifying data availability. A running execution or
  partial output is not `EMPTY_VALID` or source unavailability. Collect that same execution; after cancellation or
  a deadline, report an unverified outcome without replaying the export or inventing missing values.
- Retrieve from a validated Form export, Dashboard data operation, or bounded cube
  export. Do not force a non-data artifact into a data request.
- Preserve source kind, identity, retrieval mode, and effective request mode.
- Compare `sliceEvidence.requested` with `sliceEvidence.returned` before calculations or presentation.
- Report `NON_EMPTY`, `EMPTY_VALID`, `ACCESS_DENIED`, `INVALID`, or `NOT_PROBED` as appropriate.
- Keep data bounded and disclose client windowing. Do not claim server truncation without server evidence.
- Never include credentials, authenticated URLs, or environment-specific private serialization.

## Numeric Context Rules

`numericContext` is required whenever the answer displays a numeric value retrieved from a Form, Dashboard component,
or ad hoc cube intersection, or a value derived from those inputs.

- Use the export's complete cube/axis dimension evidence (fetch only a specifically missing piece) and assign exactly one member from every dimension to every
  source fact. Validate the full context before presenting values and factor shared members only when no ambiguity is introduced.
- `sharedContext` contains dimension/member pairs common to every displayed fact. `coordinates` contains only the
  dimensions that vary for that fact. Their union must reconstruct `fullContext`, which always contains every cube
  dimension exactly once.
- Put exact source-cell identity, source artifact or Dashboard component, retrieval mode, and unit on each fact or its
  enclosing context group. For Dashboard results, merge global POV with component-local POV and keep components with
  different effective contexts in separate groups.
- Preserve validated correlated time tuples. Do not display a value whose Scenario, Version, Years, and Period members
  form an unsupported cross-product.
- A derived value retains its formula and the complete numeric context of every input. State which dimensions vary or
  are aggregated; never imply that a derived result came from one physical cell.
- Keep the raw numeric `value` for calculations. Unless local reformatting was explicitly requested, use a
  Planning-returned formatted cell value when present; otherwise
  produce `displayValue` from preferences already available in the export or scoped cache. Ordinary Form exports
  omit `displayMemberAs` and use server-returned labels without separate preference reads. An explicit requested
  mode passes through; explicit `User Preference` fails on the tested deployment. Surface the failure without retrying.
  For other sources or explicit local reformatting, resolve every field from component settings, then Form/artifact
  options, then already available effective user preferences, which include application defaults for delegated fields.
  If these provide no format, use the Financial Presentation defaults above without claiming source precision.
  Record whether displayed text came from the source cell, the effective profile or a local presentation fallback.
- If any cube dimension is unresolved, set the analytical result to `DRAFT` or `BLOCKED` and name the missing
  dimensions. Do not display the numeric value as a completed answer.

For user-facing presentation, lead with the business answer and use the [visual-answer decision](../WORKFLOW.md#visual-answers)
for trend, comparison, ranking or composition intent. When supported, render the appropriate chart in the same response;
a table is not a required substitute. Follow with source and cube, then one compact `Context` line for shared members.
Represent varying dimensions, values and units in chart axes, series/point labels and accessible point data, or in
table columns when a table is requested or needed as a fallback. Keep every point plus its shared context traceable
to the full intersection. For one scalar value, text and the Context line may contain all necessary evidence.
