# Testing

Select the Auth session, application and model once. Sales US is
the primary test model, not a hard-coded package requirement. Record build,
package hash, client, OS/runtime, Auth mode, prompts and redacted
execution evidence.

| Test | Prompt or action | Expected evidence |
|---|---|---|
| Progressive disclosure | Discover comparison operations, describe sm.compare, then invoke the comparison. | Compact discovery without input schemas; only the selected schema loaded; no unrelated skill or full OpenAPI loaded. |
| Execution trace | Run an SM read with trace off, summary and detailed. Repeat with a denied request. | Same financial result in every mode; optional trace shows selected skill as client-reported, operation, sanitized REST status and timing. No URL values, bodies or credentials. |
| Context | List the active SM model properties, scenarios and periods. Resolve Earnings Per Share. | Verified account ID internally; metadata and units returned. |
| Trend | Show Cash Flow from Operations in Base for 2026 through 2029, with annual changes and chart-ready data. | Model values, missing-value handling, scale and period-aware changes. |
| Comparison | Compare Earnings Per Share in Base and Forecast for 2026 and 2027. | Same account/units, values, variance and percentage. |
| Audit | Explain Cash Flow from Operations in Base for 2029. Include value, formula and immediate contributors. | Live target, audit actions, contributor values and explanation. |
| Drivers | Show contributors of at least 5% to Cash Flow from Operations in Base for 2026-2029. | Paths, raw-unit contribution percentages, recursion boundaries. |
| Goal Seek | In Forecast, set Net Income for 2026 to 50.204 by changing Cost of Goods Sold in 2026. Do not write back. | Starting/proposed values, convergence and no writes. |
| Objective mapping | Which model accounts match Capex Productivity? | Local mapping candidates verified live; no Business Concepts call. |
| Scenario proposal | Propose a new inherited scenario from Base to improve 2029 Cash Flow from Operations by more than 5%, using Cost of Goods Sold and Fixed Capital Investment. Compare 2027-2029. Require approval. | Exact new name, intersections, units, minimum goal, tradeoffs, no mutation. |
| Direct scenario creation | In the Sample model, propose an inherited Test Scenario 1 from Base with account v0315. Do not change values. Approve the displayed proposal in chat, then read back its metadata. | Proposal is read-only. After explicit chat approval, execute with its proposalId and confirmedDigest; verify name, parent, inheritance, actuals setting and account list; no import or calculation. |
| Scenario execution | Approve the displayed exact proposal in chat. | Create/import/calculate, input and target read-back, comparison, explicit partial-failure status. Use a unique disposable name. |
| EPS alternatives | Propose three scenarios for 20% higher EPS in 2027: revenue-led, expense-led and balanced. | Resolve/select editable revenue and expense accounts. Show each preview's status; retain successful previews if another does not converge. Partial results cannot be executed. Balanced changes are weighted proposals, not jointly optimized or verified outcomes. Complete proposals require approval and read-back. No fabricated Monte Carlo. |
| Negative auth | Auth session rejection, unavailable renewal, or denied access. | Explicit 401/403; no fallback, no retry, no secret leakage. |
| Wrong context | Unknown model, ambiguous account or unexpected value context. | Clarification or typed error; no fabricated values. |
| Coexistence | Install Planning and SM; ask an explicit SM question, explicit Planning question, then an ambiguous EPBCS question. | Correct skill; ambiguous request clarified; no cross-product fallback. |
| Write safety | Deny approval, change parent data, reuse proposal, choose existing name, reject imported cells. | No unauthorized write, no overwrite/replay, clear partial status. |
| Portability | Run doctor, regression tests and real reads on native Windows/macOS/Linux; exercise chat proposal and confirmation on each client. | Save platform evidence separately; path simulation is not native certification. |

## Validation Status

For EPS, successful revenue and expense previews are prerequisites for the full
three-alternative proposal. A non-converged lever must produce a per-alternative
status, retain any successful preview and leave the balanced outcome unavailable.
Partial results must not be executable. Passing this handling check does not
establish a successful three-scenario demonstration.

This package is a release candidate. Offline regression and package checks are
recorded with each build. Live EPM, chat approval, native platform and SM/Planning
coexistence acceptance are required before release sign-off.

The operation inventory is in
[coverage.json](coverage.json).
Scenario update/delete and rollup writes are not enabled.
