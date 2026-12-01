# Analytical Answer-Shape Selection

Select an analytical shape locally when calculations, ranking or grouping need it. A straightforward value lookup
needs no explicit `selectedAnswerContract`. This is optional client-side reasoning metadata, not another tool call
or a Planning REST request field.

## Contract

```json
{
  "operation": "COMPARISON",
  "selectionBasis": "EXAMPLE_ADAPTED",
  "exampleId": "period_comparison",
  "rationale": "The user asked for both absolute and percentage year-over-year change."
}
```

`selectionBasis` values:

| Value | Requirement |
|---|---|
| `EXAMPLE_USED` | Supply `exampleId`. |
| `EXAMPLE_ADAPTED` | Supply `exampleId` and `rationale`. |
| `NEW_SHAPE` | Supply `rationale`. |
| `NEEDS_CLARIFICATION` | Supply `rationale`, ask the targeted question, and stop before analytical retrieval. |

The contract may define calculations, grouping, ranking, and presentation. It cannot supply or override a real metric,
member, hierarchy path, source artifact, cube, POV selection, time range, or correlated semantic tuple. Resolve those
only from the user's explicit choices and live Planning evidence. Split materially different parts of a compound
question into explicit subcontracts.

Every shape that displays numeric facts uses the complete-context presentation from
[result-contract.md](result-contract.md). Put the business answer first. Factor members common to all facts into one
compact Context line and represent varying dimensions through chart coordinates, optional table columns or short
value labels. HspView stays internal-only.
For [visual intent](../WORKFLOW.md#visual-answers), render the appropriate supported chart in the answer and use
axes, series and point labels for the varying dimensions; a table is optional, not the default replacement.
Do not omit dimensions from the
underlying `fullContext`, even when they are visually factored out. Split Dashboard components or result groups when
their effective POVs differ.

## Illustrative Shapes

These are patterns, not a closed taxonomy.

### Single Ranking

```json
{"operation":"RANK","rankBy":"<metric>","rankDimension":"<group>","period":"<period>","direction":"DESCENDING","limit":5}
```

### Period Comparison

```json
{"operation":"COMPARISON","metric":"<metric>","periods":["<baseline>","<comparison>"],"calculations":["absolute change","percent change"]}
```

### Delta Ranking

```json
{"operation":"DELTA_RANK","metric":"<metric>","rankDimension":"<group>","periods":["<baseline>","<comparison>"],"direction":"DESCENDING","calculation":"absolute change"}
```

### Trend

```json
{"operation":"TREND","metric":"<metric>","periods":["<period 1>","<period n>"],"calculations":["period values","annualized growth rate"]}
```

### Partitioned Ranking With Comparison

```json
{"operation":"COMPOSITE","subcontracts":[{"operation":"PARTITIONED_RANK","partitionBy":"<group dimension>","rankDimension":"<category dimension>","period":"<current period>","direction":"DESCENDING","limit":5},{"operation":"COMPARISON","periods":["<current period>","<prior period>"],"calculations":["absolute change","percent change"],"applyTo":"ranked items"}]}
```

### Contribution Analysis

```json
{"operation":"CONTRIBUTION","metric":"<metric>","contributionDimension":"<category>","periods":["<baseline>","<comparison>"],"calculation":"absolute change"}
```

## Retrieval Rule

When a contract is useful, attach it to the skill's evidence record for the first analytical retrieval. Compare the requested
shape with the returned grid before calculating. EPM Client Library 0.1.15 `get_form_data`, `get_dashboard_data`, and
`export_data` accept this optional contract directly as `selectedAnswerContract`; pass a complete contract with the same retrieval. The
illustrative shapes above require the appropriate `selectionBasis` and its fields before invocation. Direct technical
metadata reads need no answer contract. A `NEEDS_CLARIFICATION` contract blocks retrieval in the client.

A shape cannot repair an invalid POV or turn structurally valid data
into canonical semantic evidence. Answer with one consolidated result rather than one semantic answer and a second raw
data answer.
