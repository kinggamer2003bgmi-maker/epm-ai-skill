# Functional Contract

This workflow uses the EPM Client Library as its only Planning execution interface; it does not issue REST requests
directly. Shared Auth supplies authenticated Planning executors. Use the packaged instance/adapter, or start the packaged
launcher with existing host launch settings when local command execution is available. The launcher changes no
Planning operation implementation, authentication source or exploration workflow.

## Requirements

- Reuse known operation schemas. Use compact `discover` or one-operation `describe` when needed; the full
  catalog is optional, not a prerequisite. Match user intent to a supported operation and JSON schema;
  never infer availability from an underlying API description. EPM Client Library 0.1.15 invocation, inputs and
  results are documented in the library contract. Use `data` as evidence and keep `metrics` separate.
- Keep all server reads, data retrieval, and any supported writes inside library operation calls. The library owns
  server routes, HTTP methods and serialization; skill references describe operation arguments and evidence.
- Use application and plan-type context explicitly. Preserve requested and returned dimensions, members, axes, and
  POV evidence.
- Accept optional user business context without a mandatory preamble, onboarding or metadata warm-up. Preserve
  explicit session defaults separately from role hints and canonical evidence; use the precedence and scoped reuse
  rules in [business-context.md](business-context.md). Fresh exports still establish the actual numeric intersection.
- On an explicit exploration start with no context/question, give the brief welcome once without library execution.
  A direct question skips it; context-only input needs a short acknowledgement, not a mandatory setup exchange.
- Give brief, truthful business-focused progress around substantive operation groups without extra calls or
  cache-check narration. Host-owned command captions are not a skill-controlled UI feature.
- At response composition, follow [visual intent](../WORKFLOW.md#visual-answers): render supported trend/ranking
  charts from retrieved data without asking the user to specify a chart again. Host rendering is optional.
- Follow Form-first discovery for data questions, then use a bounded ad hoc/intersection operation only when the Form
  cannot represent the exact slice.
- Resolve complete cube-qualified intersections, pagination, ambiguity, attribute filters, formatting preferences,
  and per-value dimensional context as defined in the linked workflow references.
- Use the public literal member search for NAME/ALIAS discovery and a separate expression evaluator for selections.
  Dashboard numeric retrieval uses its POST export after definition retrieval, matching components by
  `paneId_position`. Structure-only export is optional and cannot substantiate numeric answers.
- Default to exploration. Business Concept and association writes and semantic workbook imports follow direct user
  instructions using shared Auth and server authorization, without `confirmWrite` or host callbacks. Preserve
  associations, read back changes and honor requested previews. Other writes retain their existing controls.
- Configured load rules are allowed through POST exports. Never launch standalone rules or Groovy.
  Never perform unbounded exports.
- Explain unavailable Planning capabilities precisely. Do not replace an absent Planning library operation with
  direct REST, browser access, another skill or an undocumented tool. This does not prevent using an available
  host visualization tool to present already retrieved, authorized data.

## Integrated Package

The domain entry is `epm-planning`. This guide and the Node runtime ship with
shared Auth. Keep sibling directories together. Planning owns operation and
business workflow; Auth owns credentials, renewal and session state.

## References

The [library contract](client-library-contract.md) documents the aligned client's supported inputs and evidence. The
host-discovered schema remains the execution authority. If it does not expose a required operation or evidence field,
state that limitation instead of assuming parity. This guide supplies reasoning instructions and an adapter launcher;
the bundled runtime implements metadata caching and operation-specific controls. The guide itself does not provide
a calculation engine or an automatic preference/context transformer. For writes that require host controls, a plain
`confirmWrite` flag is not equivalent to reviewed preflight, drift checking and read-back verification.
