# Member Identity Search And Hierarchy Expansion

## Reuse Before Resolution

Complete coordinates do not require one search per member. Reuse canonical identities already supplied by fresh
Form exports, discovery, associations or complete member metadata for the same target, identity, application and
cube. Retain occurrence paths and evidence of cube validity; a display label or semantic proposal alone is not enough.
For an explicit technical grid, submit unambiguous, dimension-qualified literal member names unchanged when the
operation accepts names. This is explicit user selection, not a claim that a new search established uniqueness.
Do not infer that a familiar label is canonical, translate aliases by convention or ignore known conflicting paths.
Search only remaining identity gaps; use selection evaluation only when expansion or selection evidence is needed.
Expired, incomplete or differently scoped evidence cannot settle that gap.
A material ambiguity must be resolved before dispatching an override or ad hoc coordinate. An already relevant
Form can be exported with known valid selections to disambiguate its returned rows.
Validate the export's complete returned coordinates before answering; an export is not a
speculative member-search probe, and a rejection does not authorize blind retries.

## Literal Search

EPM Client Library 0.1.15 `search_members` wraps the public deterministic multi-dimension member search. Send literal `text`
and 1-10 `dimensions`, not a selection expression. Use explicit `planTypes` for one or multiple cubes; omission is
application-wide even with an active cube. The response contains flat canonical `members`, `totalResults`, `hasMore`,
and a `resolution` assessment. Preserve stable IDs, `dimName`, names, paths, cube validity, and `matchEvidence`.

- `matchModes`: `EXACT` and/or `CONTAINS`, case-insensitive; default both.
- `searchFields`: `NAME` and/or `ALIAS`; default both.
- `aliasTableNames`: explicit tables, or omit to use the caller's preferred table. Preserve the evidence's alias table.
- `offset` starts at zero; `limit` is 1-1000, default 25.
- Compact identity fields are default; request expensive filtered-member statistics only when needed.

Exact matches sort first; stable tie order is not evidence that the first result is the intended identity. Name/alias
match evidence establishes the lexical match, not governed business meaning. Concept associations or explicit user
choices establish that meaning. Search does not accept `q`, prefix/fuzzy modes, `memberSelectionString`, singular
`planType`, or `cube`. The removed `suggest_members` tool has no internal fallback.

## Completeness And Identity

| `resolution.status` | Decision |
|---|---|
| `UNIQUE` | Complete first-page evidence contains one candidate with EXACT match evidence. Validate dimension/cube and business intent before selecting it. |
| `AMBIGUOUS` | Multiple candidates in the complete result. Retain distinct IDs/paths; ask when materially different interpretations remain. |
| `CANDIDATE` | One complete CONTAINS-only hit; resolve from independent canonical source evidence or an explicit selection. Ask only if material ambiguity remains; do not relabel the search as UNIQUE. |
| `NO_MATCH` | Complete secured search has no candidate. It is not an authorization error or proof the member exists nowhere. |
| `INCOMPLETE` | Missing/inconsistent counts, remaining pages, or nonzero offset. No uniqueness claim. |

When resolving an identity from search, require `resolution.uniquenessEstablished`, `allCandidatesIncluded`, and
`pagingConsistent` for automatic unique identity acceptance. One item with `hasMore:true` never qualifies. A complete multi-dimension response may contain
one candidate per dimension; distinguish dimension-qualified selections rather than merging identities.
Known dimensions outside the requested plan-type scope can return empty results; do not reinterpret that as an unknown
dimension or silently search another cube.

For additional pages, retain query/scope, offset, counts, evidence, and unique `(dimName,id)` candidates. Nonzero-offset
pages remain `INCOMPLETE` individually. The API/client exposes no stable snapshot token; do not manufacture
`resolution.status:UNIQUE` by combining pages. If a bounded first-page requery can contain the full candidate set, use
its fresh assessment; otherwise report the candidate list and ask for an explicit choice. Stop if counts/order drift,
pages make no progress, or a result cannot be safely bounded.

## Known Selection Expressions

Use `evaluate_member_selection` when an exact-name identity gap or a known Planning expression such as `IDescendants(...)` needs evaluation, with one
verified `dimension` and explicit/context `planType`. Optional inputs are `aliasTableName`, `fields`, `offset`, and
`limit` (1-5000). Offset/limit are local result-window controls, not server pagination fields. Preserve
`window.mode:CLIENT`, `members`, `totalResults`, `hasMore`, and boolean `completeness`.

There is no `expectSingleMember` input or `memberSelectionAssessment` output in this client. For an exact-name
evaluation, require `completeness:true` and exactly one valid candidate before treating it as unique. For a known
set expression, several members are the selected population, not identity ambiguity. A local window cannot establish
population-wide ranking, aggregation, or terminal-descendant completeness. Do not assume only direct children,
unreturned descendants, or missing shared occurrences represent the whole selection.

## Separate Hierarchy Expansion

Search establishes canonical identity; it is not exhaustive hierarchy expansion or a list of shared occurrences.
Use `get_member` for application-level hierarchy metadata, requesting needed identities, paths, children and cube
validity fields. Inline depth is 0-5 (default 2); a depth-limited subtree is not a complete terminal population.
Use available selected-cube membership evidence, fetching only a missing membership fact, and retain distinct shared
occurrence paths. Deduplicate physical-member
values only when the analysis calls for canonical members; do not double-count shared occurrences or arbitrarily
deduplicate an occurrence-based analysis.

For ordinary Form answers, export a relevant Form first and use returned rows and context. For new selections,
the reasoning sequence is governed/user scope, identity search only for unresolved terms, bounded hierarchy/selection
evidence only when needed, then validated data and calculation. A full hierarchy file export is an explicitly requested metadata operation, not an
automatic step in a data question. Follow its discovered output-file contract; never send a full hierarchy into chat.

## Acceptance Scenarios

- Duplicate exact names/aliases in distinct paths retain every candidate. Ask for clarification only when the
  available source evidence leaves a material ambiguity.
- A single item on an incomplete page never resolves uniquely; a complete contains-only item remains a candidate.
- Omitted `planTypes` remains application-wide; explicit one/multiple cube scope is preserved.
- Alias evidence retains matching value, mode, field, and table; default alias table is not guessed.
- Selection windows disclose local truncation, including descendants beyond one level.
- Shared occurrences remain separate from canonical search identities and do not double-count numeric inputs.
- Complete no-match, scope-empty, inaccessible, unsupported, and failed operations remain different states.
