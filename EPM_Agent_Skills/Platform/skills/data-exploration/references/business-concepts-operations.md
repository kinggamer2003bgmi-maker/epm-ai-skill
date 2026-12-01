# Business Concepts Operations

Use EPM Client Library operations. The [library contract](client-library-contract.md) owns the supported
arguments and result envelopes; use the host-exposed schema when a needed field is unclear. Request only
the operations needed for the question. Source grounding is reusable evidence, not a numeric result.

## Choose An Operation

- `export_semantic_foundation_workbook`: default for exporting, downloading or saving Business Concepts and
  associations to a file, unless another format is explicitly requested. Use the server-generated workbook.
- `list_business_concepts`: read an inventory once. For summaries, use `responseMode:COMPACT` to retain IDs,
  codes, labels, descriptions, source, status and parent IDs without verbose search metadata. Optional
  `nameContains` accepts one literal fragment or up to 20; any fragment may match code or display name,
  case-insensitively. This local filter is not semantic discovery or proof that unmatched concepts are irrelevant.
- `get_business_concept`: read a full definition only for requested or necessary fields missing from available
  evidence, an explicit full-definition request, or a required preservation/conflict read before an update.
  A summary with name, description, status and associations does not need synonyms or example phrases by default.
- `search_business_concepts`: curated keyword or phrase lookup across concept names, descriptions and related terms.
- `resolve_business_concepts`: map natural language to governed concept candidates without retrieving associated data.
- `discover_by_business_concept`: return concepts, associated artifacts/members and source recommendations for an
  unknown business-data source. An explicitly named artifact or fresh applicable source evidence needs no rediscovery.
- `prepare_exploration`: combine the same discovery with optional checks of already resolved Form slices. Use this
  or discovery, not both for the same question.
- `get_business_concept_coverage`: audit Form/Dashboard coverage when requested; derived evidence is not a persisted
  association and coverage is not a prerequisite to answering a question.
- `list_business_concept_associations`: inventory associations with typed concept, relationship, object type/name/path
  and pagination filters. Leave query serialization to the library.

Pass one distinct question per discovery/preparation call. Supply a verified plan type when known; otherwise let
discovery identify candidate cubes. Request only supported arguments. Artifact categories beyond Form/Dashboard
may appear in discovery even though coverage is limited to those two categories. A logical Dashboard result can
refer to an artifact stored as a Composite Form; preserve its returned type and identity.

Reuse the first concept-list result for local selection, formatting and association IDs in the same question.
Do not call the inventory again just to filter its output. Omit `nameContains` when a complete inventory or
meaning-based review is needed; use existing search/discovery for semantic intent. Identify the missing field before
a detail read; if it is required, fetch that concept by its returned code or ID instead of relisting everything. `FULL` remains
the default for existing callers. Compact/filter options change only tool output, not the REST request or
server paging, and add no completed-result cache. Preserve `sourcePaging` when supplied; local counts describe
the returned collection, not a claim of an exhaustive server inventory. Refresh after a relevant change or an
explicit refresh request, not solely to reshape an already available result.

## Export Or Download

For file-export intent, call `export_semantic_foundation_workbook` for the selected target/application directly;
do not first list concepts or associations to reconstruct them locally. This uses the server's POST workbook
export API and includes Business Concepts, associations and Semantic Contexts. Pass an optional requested
workbook filename only when supplied. The returned `fileName` identifies a Planning Outbox file, not a local file.
For a local download, use the available authenticated file-download workflow on that returned filename; in this
package, use Core's file-download workflow. Report export and download completion separately. If export or download
fails or is unavailable, report that limitation rather than silently creating a replacement from JSON.

Explicit JSON, CSV, filtered or other custom output requests retain their requested format and scope; do not
substitute the full workbook. A request to list/show concepts remains a metadata read, and saving a concept or
association change remains a mutation, not a download.

## Interpret Discovery

- `resolvedConcepts` is primary governed grounding; keep lower-confidence `suggestedConcepts` separate.
- Associated `objects` and `members` are governed evidence, not an exhaustive literal member search.
- Preserve IDs, exact types, names, paths, relationships, matched concepts, scores, match strength and completeness.
  Rules, reports, tasks and folders are artifact evidence, not data grids.
- `explorationPlan.recommendations` preserves server ranking. Select a source using metric, period/grain and scenario
  evidence, not rank alone. Export the relevant Form directly and validate its returned coordinates.
- Discovery plans and semantic POV proposals neither retrieve values nor apply selections to a source. Resolve
  metadata or Context Intersection gaps only when the question and export cannot establish the requested slice.
- Returned `formLoadRuleBehavior=LOAD_RULES_CONFIGURED` means a Form export can affect cube data. Preserve rule
  outcomes and prompt requirements; never automatically replay an indeterminate export.

Do not treat weak matches or ambiguous words as conclusive grounding. For example, Working Capital is not the
Working Version member. Navigation evidence, when returned, identifies caller-specific artifact paths and ordered
ancestors, not a verified numeric slice. Collection paging must be complete before claiming an exhaustive inventory.

Concept sources include `CUSTOMER`, `ORACLE`, `PARTNER` and `AI_PROPOSED`; lifecycle values include `DRAFT`,
`APPROVED`, `PUBLISHED` and `DEPRECATED`. Preserve association relationships such as `ASSOCIATED_WITH`,
`REPRESENTS`, `RELEVANT_TO`, `INPUT_TO`, `OUTPUT_FROM` and `EXCLUDES`; exclusions are negative relevance evidence.

## Semantic Context

`get_semantic_foundation_context` returns wrapped fiscal-calendar, plan-type, substitution-variable and scenario-time
evidence. Read the returned value wrappers rather than assuming a top-level member collection. A variable omitted
from semantic evidence does not establish that it is absent from Planning.

`resolve_semantic_pov` proposes selections from the question, explicit selections and time intent. It does not
retrieve values. Keep returned time tuples correlated, preserve source/status metadata, and verify applicability
against the selected source export. Use these operations only for an actual semantic gap or an explicit request;
ordinary Form answers do not need a semantic-context preflight.

## Requested changes

Use create_business_concept, update_business_concept, add_object_business_concept_associations,
merge_member_business_concept_associations or apply_business_concept_governance for explicit changes.
A direct user request is sufficient; no confirmWrite or separate host approval is required. Preview only
when requested. Preserve existing associations, read back changes, and do not replay uncertain writes.
Reuse verification evidence returned by the operation rather than repeating a read-back it already performed.
Additional reads should close an actual evidence gap, not add another approval or validation round.
For semantic workbooks, upload to the repository root without extDirPath, pass the basename to VALIDATE,
inspect diagnostics, then MERGE when requested. Keep Existing sheets intact and edit Proposed sheets.
