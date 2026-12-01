# Performance And Benchmarking

## User-Facing Progress

Use concise commentary around substantive work, particularly when the host displays only a generic command card.
Describe the business action rather than terminal commands, payloads or implementation details. The following are
examples, not fixed messages or extra workflow steps:

| Actual operation/phase | Suitable progress |
|---|---|
| Unknown-source discovery | "I'm finding a relevant Form for your expense question." |
| Fresh selected Form export | "I'm reading the selected Actuals Form for the requested period." |
| Needed Dashboard definition and selected export | "I'm identifying the relevant Dashboard components and retrieving their data." |
| Specific unresolved member search | "I'm resolving which expense member matches your question." |
| Needed structural evidence gap | "I'm checking whether this Form can represent the requested selection." |
| Requested plan-type inventory | "I'm listing the application's plan types." |

Prefer a known source's display name and the user's actual period/scenario where safe and useful. Do not invent
artifact names, say data is verified before examining it, or claim a server request when only reusing evidence.
Group adjacent operations into one update; a short question need not have a separate message for every phase.
Long-running work can receive a brief update about the actual current phase, without fabricated percentages or
ETAs. Progress never justifies an extra Planning request, timing command, retry or local polling delay.

Keep automatic cache-age checks, schema reuse, cookies, credentials and provider/private paths out of routine
progress. Report missing evidence or failures through controlled public messages, not raw diagnostics. The optional
welcome remains a normal conversational response with no library execution; it needs no progress narration.
Host-supported operation titles may be used when available, but do not pass invented title arguments to `invoke`
or assume a command-backed adapter has native operation cards. Commentary supplies the description where the host
keeps its generic command label. Actual connection/profile maintenance remains outside this skill.

## Ordered Question Playback

Keep one library instance and its schemas across the playback. Preserve question order and display each answer
before moving on; do not start multiple lifecycle exports speculatively or batch unrelated discovery questions.
Collect each required operation's matching terminal response before finalizing. If the host yields a running command
or partial output, wait/resume that same execution rather than resubmitting the Planning operation. Host execution
status is not data availability. A deadline/cancellation without usable results is unverified, not an empty source.
Reuse source/association and member evidence, not an earlier question's implied selections. Explicit user selections
take precedence. If the user permits source defaults, the current export supplies missing context: disclose it once
with the answer, without an extra preference, dimension, member or definition read. Source-specific defaults may
differ between questions. Ask only when returned evidence leaves a material ambiguity or conflicts with the request.

An empty Form establishes unavailability only in its checked slice. Another associated Form is worth exporting
only when known evidence shows a particular missing requirement it can satisfy; do not try every association
until a nonempty cell appears. Continue independent questions while awaiting a real clarification.

Use server filters only when supported by that source and selection; never add speculative Account/time filters
as a speed trick. For known exact export labels, `get_form_data.resultSelection` projects selected row/column
header tuples locally, **before** the normal display window. This reduces tool output and model interpretation,
not server evaluation or network payload. Do not repeat an export solely to use this projection: use local selection
on already returned evidence instead. For a later fresh export, a request can include:

```json
{
  "resultSelection": {
    "rowHeaders": [["<exact returned metric header>"]],
    "columnHeaders": [["<year>", "<scenario>", "<period>", "<version>"]]
  }
}
```

Tuples must include every returned header layer in its original order; use `gridInfo` to interpret them.
Matching is literal, case-sensitive and exact, not fuzzy search or alias resolution. All duplicate occurrences
remain; `selection` records original indices, per-tuple matches and pre-window counts. No matches does not mean
zero. Unknown parallel-metadata layouts report `applied:false` and retain the ordinary window; analyze that
returned evidence locally, without refetching. Preserve zero, missing cells, negatives, cell types/formatting,
full POV, and all input facts for comparisons, ratios and rankings. Only use previously verified exhaustive
category tuples for a ranking; do not select a few known rows and claim an overall maximum.
Incomplete tuple lengths report `selection.status:INCOMPLETE_HEADERS` and return the ordinary bounded grid in the
same response. Inspect that grid locally; do not issue another export solely to recover its complete tuples.
When axis order is unknown, omit `resultSelection` on the first read. Preserve complete verified tuples for reuse,
including source display mode; a canonical member name need not equal the actual alias header used for projection.

Measure receipt-to-answer and server/library timings separately. The library's subsecond reads do not prove
subsecond answers. The playback total must include startup, tool/model overhead and answer generation, and
identify time spent waiting for the user. Record failures and correctness as well as speed.

For a diagnostic playback, pass invocation option `timings:true` on the existing calls; do not add calls to gather
timings. Success/failure stage durations distinguish provider resolution, operation execution, host/Planning headers,
response consumption/decoding and, safe stage timings when the selected Auth transport exposes them.
Adapter replies carry a random `timingId` linking to a payload-free stderr timing record for receipt, serialization,
output queue and output write. The host separately records dispatch, reply receipt and first/completed answer.
Output written is not output consumed. Stage durations overlap; use actual total boundaries rather than summing
them. Diagnostics are off for normal questions and never justify exposing credentials or raw server errors.

Compare cold and warm runs with the same questions, identity and correctness checks. A verified warm source set
should need only fresh exports, but do not enforce a fixed request count when grounding is missing. Record output
bytes, requests/attempts, failures and complete correlated coordinates, not just elapsed time. Preserve blank/zero,
ranking population, comparison denominator, annual/project-life scope and stock/flow semantics for accumulated balances.

All EPM operations in this edition execute through the host-provided EPM Client Library. Reuse the current chat's library instance,
application, and metadata results when still valid. Do not issue a connectivity probe before every question. Refresh
metadata only when its evidence expires, the user asks, the context changes, a response indicates it is stale, or the applicable library operation
reports an authentication failure.

With EPM Client Library 0.1.15, use `get_exploration_context` when several specified metadata reads are needed together;
request only relevant parts. Use the ordinary single-purpose tool for a simple plan-type list. For one business
question, `prepare_exploration` can perform Business Concept discovery plus an optional Form-slice check using
already resolved correlated selections. It replaces those individual calls rather than adding another gate;
it neither chooses ambiguous members nor exports values. `discover_by_business_concept` remains available.

Discovery defaults to `COMPACT`: plan and semantic POV occur once at top level, while candidate identities, paths,
counts, diagnostics and artifact evidence remain intact. Request `FULL` only for an envelope diagnostic. The existing
optional selectedAnswerContract describes the requested calculation; do not spend an extra call constructing it for
a simple metadata question. JSON text is compact, but raw values and dimensional/formatting evidence are not removed.

Keep the existing host library instance or persistent adapter alive across questions; do not create an instance
or spawn a process per call. When no session exists, start the packaged launcher once using existing host settings,
then retain its terminal session handle. Starting the helper does not require a Planning probe. Auth owns authentication and optional memory session reuse. Planning does not
configure cookie mechanics or replay rejected GETs. Reuse is not permission to
skip server authorization or evidence of numeric caching. Measure performance
on the deployed integrated package; prior source benchmark results are historical.

The library defaults to a bounded thirty-minute metadata cache. Eligible operations are `list_applications`,
`list_plan_types`, `list_dimensions`, `get_user_preferences`, `get_user_pov`, `get_substitution_variables`,
`get_dashboard_definition`, `get_form_definition`, `search_members`, `evaluate_member_selection`, and
`get_exploration_context` (successful parts only), `discover_by_business_concept`, and `prepare_exploration`.
Other operations, including numeric exports, are not cached.
Expiry checks are local JavaScript; do not launch a timestamp command, probe Planning, or narrate a cache-age check.
The runtime's Auth identity/binding checks are not Planning connectivity probes. They protect cache reuse and
request submission; do not repeat them with agent-issued tests or remove them as conversational overhead.
Concurrent identical eligible reads can coalesce. Known writes invalidate metadata before and after execution.
Host identity/permission changes require host refresh/rebinding and invalidation before evidence can be reused.

Discovery/preparation cache keys include the exact question and arguments, target, application, resolved cube and
host binding revision. Reuse is not proof that the first recommendation fits the question. Use `REFRESH` after a
known external concept or association change; unknown external changes remain bounded by the metadata TTL.

Requested metadata bundles reuse complete secured plan types, dimensions, user POV, preferences and substitution
variables from individual reads and overlapping bundles. Only missing or expired parts reach Planning, with at most
two reads concurrently and deterministic requested part order. Changing maxItems or part order does not renew expiry
or force fresh reads. Failed parts are not cached; successful parts can survive a non-authentication failure.
An authentication failure invalidates metadata and stops queued reads; already-running reads cannot refill that cache.
Bundle stages report current per-part cache outcomes. Use outer invocation metrics for total request counts;
HIT means all requested parts were cached, while mixed fresh/cached reads report MISS. Numeric exports remain fresh.

Use returned `metrics.cache` for claims: `HIT` reuses cached metadata with optional `ageMs`; `COALESCED` shares an
in-flight read, not an aged cache entry; `MISS` executes an eligible read; `BYPASSED` identifies a noncached operation.
`cacheMode` is a third invocation option (`DEFAULT`, `REFRESH`, `BYPASS`), never an operation argument.
For eligible reads explicitly using `BYPASS`, metrics can still say `MISS`; the invocation option specifies that no
cache reuse/storage was permitted. Do not infer numeric caching from metadata metrics or repeat an operation to
collect cache evidence. Keep normal answers free of cache diagnostics unless the user asks.

Retain complete verified member identities/paths and exact Form-slice evidence in the chat for the same trusted
target/identity/application/cube. Use client freshness evidence, or a trustworthy local metadata retrieval timestamp
with a maximum 30-minute lifetime. Unknown freshness, expired metadata or a known definition/preference/identity
change requires affected metadata to be refreshed. This reuse is agent metadata evidence, not a claimed client
numeric cache. Do not repeat ten member searches for already verified unchanged selections. One literal can search
multiple relevant dimensions; the search schema does not accept an array of unrelated literals.
Complete new grids do not imply complete new searches. Reuse scoped canonical identities, submit unambiguous literal
technical selections unchanged and resolve only actual identity gaps, as defined in the member contract. Do not add
discovery solely to reduce search count when the technical request already has sufficient grounding. For concept
summaries, use returned fields and associations; fetch a full definition only for a required missing field or an
explicit detail request. Do not impose a fixed call budget that would skip necessary ambiguity or preservation checks.

For non-Form questions, warm only relevant preferences and selected cube metadata with a supported `get_exploration_context` parts bundle
when a multi-question session benefits; ordinary questions do not require it. After exact Form slice verification,
call that Form directly and validate fresh returned coordinates. A top `prepare_exploration` recommendation is not
proof of compatibility. Omit `displayMemberAs` for default Form labels; the tested deployment accepts omission but
rejects explicit `User Preference` with `getMemberDisplayLabel unsupported`. A discovered
Form can be exported directly; its metadata and cells establish the slice. Do not fetch definitions, dimensions,
members or preferences unless the export leaves a specific evidence gap. Preserve server-formatted values and raw
numbers separately. Client 0.1.15 preserves omission rather than inserting `User Preference`.

For the next playback, record each question from receipt through completed answer, including tool/model overhead,
metadata warm-up, matching, fresh export and calculations. Separate cold/warm metadata runs and include setup in
the cold total. Record call counts, coordinate correctness and failures alongside elapsed time. Treat every numeric
export as fresh in this library; do not claim a speedup from request
timings alone. Repeated POST exports can run configured load rules, so use an approved test target for playback.

When comparing implementations, use the same user question, EPM target, authenticated role, and result-quality rubric.
Report elapsed time, library operation calls, result completeness, dimensional-context accuracy, and caveats. Never place real
environment names, credentials, or expected business values in distributed benchmark fixtures.
