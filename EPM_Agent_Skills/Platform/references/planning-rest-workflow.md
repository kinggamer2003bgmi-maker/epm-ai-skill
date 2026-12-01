# Planning REST tasks

Use this workflow for a Planning API question or application/component task that
is outside business-data exploration. Keep the exploration skill's library-only
path for financial data questions.

1. Find the operation in the [API task index](specs/README.md) and
   [endpoint index](specs/endpoint-index.md). Read its YAML path, method,
   parameters, request and response schemas. Resolve target identities; never
   use example application or member names as defaults.
2. Use the selected target's existing [Auth session](../../Auth/Auth-SKILL.md).
   Both Planning workflows must use the same Auth identity and mechanism.
   Do not create another credential source, copy a token into a command, or
   call an internal/UI route as a substitute.
3. Follow an explicit user request without a separate skill confirmation. GETs,
   cataloged Form/Dashboard exports, member search/selection, semantic POV and
   Form-slice discovery need no additional approval callback. Business Concept,
   association and semantic workbook operations also use shared Auth and server
   authorization directly. Show previews only when requested; other non-GET
   catalog operations retain their existing host controls.
4. Execute the cataloged JSON operation via `scripts/run-planning-rest.mjs`.
   The adapter uses Auth's executor, rejects changed YAML hashes and prevents
   automatic replay. Check HTTP status and the returned business outcome. Reuse
   verification already performed by the operation; do not repeat its read-back.
   Read additional state only for a remaining contract requirement, an explicit
   verification request or an uncertain outcome that needs reconciliation.

For a saved form PATCH, first read its definition and include the complete
`gridDefinition` in the reviewed payload, even for a rule-only change. Preserve
the POV, page, row and column axes. The adapter rejects incomplete axes before
PATCH and checks them again by read-back. An `UNVERIFIED` result may mean the
write occurred; inspect the form before considering another change.

Offline discovery needs no session:

```sh
node scripts/run-planning-rest.mjs --discover formdefinitions
node scripts/run-planning-rest.mjs --describe epm-pbcs-createapplication-api:POST:/applications
```

For live requests, the host supplies `EPM_AUTH_REGISTRY` and, if needed,
`EPM_AUTH_ENVIRONMENT` and `EPM_AUTH_PYTHON`, exactly as for the Planning
exploration launcher. `--request` reads an absolute JSON request-file path.
Set `server` to the HTTPS target URL bound to that Auth session. For non-GET
operations outside the retrieval and governance exceptions above,
the host also supplies an absolute `EPM_PLANNING_REST_APPROVAL_PROVIDER` module
with `approvePlanningRest(request)` and `verifyPlanningRest(request,result)`.
The adapter never accepts an alternate HTTP executor from this module.

YAML contracts may document non-JSON requests, response streams, or routes not
present on a particular build. They remain discoverable reference material,
not evidence that this JSON adapter or live server supports them. On an
uncertain write outcome, reconcile target state before any further action.

Customers can also call documented public REST APIs directly with
[curl](direct-curl.md). That is an independent REST-client path, not an Auth
session export or a fallback when a skill operation is denied.

## Semantic Foundation workbook round trip

Export through the semantic workbook API and download with Core. Upload edited workbooks to the repository root: omit `extDirPath`, including `inbox`. Confirm the listing shows the bare filename, then pass that basename to the import API. Preserve Existing sheets as the comparison baseline and edit only Proposed sheets. Run VALIDATE, inspect diagnostics, then MERGE when requested. REPLACE retains the server-required confirmReplace field and must be explicitly requested. A 404 can indicate a misplaced file; do not automatically replay the request.
