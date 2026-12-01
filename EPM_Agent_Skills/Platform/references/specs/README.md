# Planning REST API task index

These 21 YAML files are copied from PBCS `release/26.11` commit
`b39b9d1143517ed213df43d5ecacb275b2a74a69`, directory
`planning/OpenAPIDefinitions`. Use the [endpoint index](endpoint-index.md) to
find a route, then read its YAML operation, request schema and response contract.
The 146 catalog entries are for discovery; they do not grant permissions or
prove the selected server implements an operation.

| Task | Contract |
| --- | --- |
| Create or delete an application | [Create application](epm-pbcs-createapplication-api.yaml), [delete application](epm-pbcs-deleteapplication-api.yaml) |
| Read or update an application, form or dashboard | [Applications](epm-pbcs-applications-api.yaml) |
| Cubes, dimensions and members | [Plan types](epm-pbcs-plantypes-api.yaml), [dimensions](epm-pbcs-dimensions-api.yaml), [member hierarchy](epm-pbcs-dimension-api.yaml) |
| Rules and jobs | [Calculation Manager](epm-pbcs-calcmgr-artifacts-api.yaml), [jobs](epm-pbcs-jobs-api.yaml) |
| Business concepts and semantic context | [Business concepts](epm-pbcs-business-concepts-api.yaml), [semantic foundation](epm-pbcs-semantic-foundation-api.yaml) |
| Other published Planning APIs | Search the [endpoint index](endpoint-index.md) by subject or path. |

Business-data exploration uses only its exposed client-library operations. For
other documented JSON REST tasks, use the [Planning REST workflow](../planning-rest-workflow.md)
and the same shared Auth session. Whole-application deletion is reference only.
Non-JSON routes need an approved host executor; the bundled JSON adapter will
reject them. Do not execute internal or `efsuirest` UI/example links.
