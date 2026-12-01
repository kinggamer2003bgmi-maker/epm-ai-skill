# Operation Selection

Use the library's discover() method or the launcher's discover action to obtain
compact operation summaries; filter by keyword or read/write effect as needed.
Use describe() for the selected command's schema, then invoke().
Discovery lists package capabilities, not verified tenant availability or user
authorization. Unsupported capabilities are excluded unless includeUnsupported
is explicitly requested. SM server access checks still apply at execution.

| Need | Command |
|---|---|
| Models / model metadata | sm.models / sm.context |
| Local objective mapping | sm.objective |
| Account trend | sm.trend |
| Scenario comparison | sm.compare |
| Formula and contributors | sm.audit |
| Significant contributions | sm.drivers |
| Changes along calculation paths | sm.variance-drivers |
| Read-only backsolve | sm.goal-seek |
| Reports / data slice | sm.reports / sm.report / sm.data-slice |
| Dimensions, templates, rollups | sm.dimensions / sm.dimension / sm.templates / sm.template / sm.rollups / sm.rollup |

Only when a high-level command cannot answer the request, use listRestOperations() and describe the exact
sm.rest.<OpenAPI operationId>. Path parameters, query and body follow the bundled
[SM OpenAPI](../../../references/strategic-modeling-openapi.yaml); inspect only the relevant
operation if additional contract detail is needed. Generic write invocation is
blocked, even when a mutation appears in the OpenAPI.

Goal Seek targetValue is in the target account's display units, not necessarily
model currency millions. The library scales the target and source independently.
Contribution ratios use raw comparable units; each displayed value retains its
own scale. Show non-additive and recursion boundaries.

Goal Seek NOT_CONVERGED is a valid unsuccessful preview, not an API-format error
or proof of infeasibility. Show no validated adjustment or achieved target.
Use sourceResult only as diagnostic evidence, not as an approved solution.

The variance-driver implementation ranks additive-path accounts by percentage
change. It is not an exhaustive causal decomposition. Report that limitation.
