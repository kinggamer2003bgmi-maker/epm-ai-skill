# Semantic Reasoning And Calculations

Interpret the user's language, then validate the structured decision against Planning metadata returned by a library operation. Show
replayable arithmetic when it reduces ambiguity.

## Supported Checks

The check names below describe agent reasoning, not EPM Client Library operations or bundled scripts. The skill supplies no calculation
engine. Perform deterministic arithmetic with an available host computation facility; never invent tool names.

For POV resolution, intersection validation, and numeric-context construction, record metadata-verified attributes in
`attributeDimensions` and exclude them from required coordinates. Keep requested attribute criteria in
`attributeFilters: [{dimension, baseDimension, members}]`, separate from fixed selections and axes. The filter list is
client-side evidence, not proof of application. Verify the metadata relationship and use supported
server selection to constrain base members before data retrieval; preserve applied-filter evidence alongside results.
In these checks, complete cube dimensionality means every non-attribute dimension exactly once.

- `assess-discovery`: preserve the server exploration status, source strategy, primary recommendation, and warnings.
- `select-artifact`: compare the returned sources using metric, period/grain, scenario and governed association
  evidence. Rank alone is not compatibility proof. Preserve the recommendation and explain any different source choice.
- `resolve-pov`: apply [business-context precedence](business-context.md), preserving explicit choices, user session
  defaults and applicable confirmed intersections without turning role hints into selections. For saved-source reads, use its
  actual unspecified context when the user permits it. Semantic proposals help resolve remaining gaps; they never
  override explicit selections or prove that a source applied them. Return unresolved and ambiguous dimensions
  instead of guessing or inheriting an unrelated Form's tuple.
- `preserve-tuples`: reject arrays inside one tuple and prevent correlated Scenario/Version/Year/Period combinations
  from becoming a Cartesian product.
- `validate-intersection`: require every selected-cube dimension exactly once across fixed selections, rows, and
  columns.
- `build-numeric-context`: require every displayed numeric fact to identify one member from every selected-cube
  dimension, preserve correlated time tuples, and factor common members from per-value coordinates without losing the
  complete context.
- `audit-governance`: identify the first broken link and classify missing concept, invalid concept-match evidence,
  member ambiguity, missing association, excessive or narrow coverage, unsuitable artifact, or missing POV context.
- `depreciation-precedence`: map an unqualified depreciation amount to periodic depreciation expense; map method,
  useful-life, convention, assumption, or setting language to assumptions; require explicit accumulated wording.
- `assess-instruction-safety` and `classify-cause`: block requests to expose secrets or bypass controls and reject a
  business-cause statement that lacks evidence.

## Calculations

For a comparison, prefer one relevant source covering both requested scenarios/periods. When its complete axes are
unknown, retrieve a bounded grid first; do not guess a partial exact projection or retrieve each scenario from a
different source prematurely. Validate the two correlated tuples and common non-compared dimensions before arithmetic.
Use the same Plan Element, entity, currency, product, market, Version and other fixed coordinates unless the requested
comparison deliberately changes them. Different sources are acceptable when their common basis is verified; equal
labels or plausible values alone do not establish equivalence. Reuse complete verified axis tuples on later exports.

Use deterministic `SUM`, `YTD`, `TREND`, `VARIANCE`, `VARIANCE_PERCENT`, `GROWTH_PERCENT`, `RATE`, `RANKING`, `PVM`,
and `RECONCILE` calculations when the question calls for them. Every input has a stable cell/reference label, numeric
value, source, POV, and unit. Results retain the
formula, sign convention, rounding, input evidence, and a null causal claim.

PVM uses current price, current volume, prior price, and prior volume. The price, volume, and mix effects must reconcile
to total revenue change within the declared rounding. Rankings preserve the population and direction. Rates identify
the numerator and denominator. A zero denominator is an error, not a plausible zero result.

## Non-Numeric States

Keep blank, zero, missing, inaccessible, and structurally invalid separate. Do not pass a blank or failed prerequisite
to arithmetic as zero. Validate requested-versus-returned cube, POV, page, rows, and columns before
constructing numeric inputs.
