# Complete Slice Resolution

## Resolution Order

For an ordinary Form question, discover the relevant Form and export it first, omitting `displayMemberAs`
unless an explicit display mode is requested. Reconstruct and verify the requested slice from its returned metadata.
The resolution steps below fill specific gaps or prepare new ad hoc grids; Form overrides need only targeted
identity/compatibility resolution when unclear, followed by returned-coordinate validation. These are not a mandatory
member/dimension/definition checklist before a Form export. Read definitions only for a structural gap that the
export cannot resolve. Preserve complete non-attribute context before presenting any numeric answer.
The steps below order evidence lookup, not default precedence; user selection precedence is defined in business-context.md.

1. Preserve explicit user values and session defaults using [business-context precedence](business-context.md).
   Resolve canonical mappings only when needed; role hints are not selections.
2. Reuse fresh canonical evidence from direct Business Concept associations, source exports or scoped metadata.
   For explicit technical grids, preserve unambiguous literal names as described in
   [reuse before resolution](member-search-and-hierarchy-contract.md#reuse-before-resolution).
3. Resolve remaining name/alias gaps with `search_members`, explicit dimension/cube scope and returned match evidence.
   Search-based automatic identity selection requires a complete `UNIQUE` assessment. Use `evaluate_member_selection` for known
   expressions, not free-text discovery. Apply the [member contract](member-search-and-hierarchy-contract.md);
   a contains-only hit or incomplete page does not establish uniqueness.
4. Inspect relevant forms for returned POV, axes, descriptions, instructions, and rule ownership.
5. Use an application or form default only when the library returns it, it does not conflict with higher-priority
   user selections, and provenance records it.
   When source defaults are permitted by the user, an unambiguous export is sufficient evidence; do not prompt
   just because that dimension was unstated or import defaults from another Form.
6. Ask the user when multiple materially different interpretations remain.

## Cube and Dimensionality

Classify dimensions using live cube metadata. Attribute dimensions are filters on their associated base dimensions,
not required intersection coordinates. Never infer attribute status from a dimension name. Record metadata-verified
attribute names as `attributeDimensions` in reasoning evidence; omit them from fixed POV, rows, columns, prompts for
missing dimensions and per-cell `fullContext`. Every non-attribute dimension is still required exactly once.

Preserve requested attributes separately as client-side `attributeFilters`, each containing `dimension`,
`baseDimension`, and a nonempty `members` array. Verify the attribute-to-base relationship and member identities from
metadata. This is reasoning/evidence metadata, not an extra `exportdata` request field. Resolve attribute filters through
a verified supported server member-selection/filter contract and use the matching base members in the bounded export.
Combine those constraints with explicit base-member selections; never silently replace or discard either. If the
server cannot apply or resolve the filter reliably, report the limitation before retrieval. Never retrieve unfiltered
data and label it filtered. Show verified applied attributes separately under Filters in the answer.

Rank cubes by coverage of requested concepts, dimensions, members, forms, and process. Do not choose the first result
without verification. Use complete dimensionality from the Form export for ordinary saved-source answers; obtain
only missing cube metadata. A new ad hoc grid needs the complete list, which may already be available and fresh.
Do not reread it merely because the grid is new. Assign each dimension exactly once to fixed
POV, page/local POV, rows, or columns.

A complete intersection fixes one member in every dimension. A chartable slice varies at least one dimension. Typical
choices are Period for trend, Account for financial comparison, Product or Entity for mix, and Version or Scenario for
comparison. Do not allow one dimension on multiple axes or mix members from different cubes.

## Provenance

Record decision sources such as `user`, `businessConcept`, `literalMemberResolution`, `formDefinition`,
`applicationMetadata`, `executionTargetRebind`, and `dataProbe`. Mark inferences explicitly.

## Data Probe

Use a supported bounded library read and report `NON_EMPTY`, `EMPTY_VALID`, `ACCESS_DENIED`, `INVALID`, or `NOT_PROBED`, plus row
and column counts, non-missing cells, returned labels, and context warnings. Do not write data to make a result
non-empty. Apply the skill's load-rule boundary before any lifecycle export.

## Consumer-Neutral Output

Return the cube, complete dimensional selections, provenance, and optional bounded data using
[result-contract.md](result-contract.md). Do not generate a consumer's private datasource serialization. When another
environment will execute the request, re-resolve the cube, dimensions, members, and artifacts there before retrieval.
