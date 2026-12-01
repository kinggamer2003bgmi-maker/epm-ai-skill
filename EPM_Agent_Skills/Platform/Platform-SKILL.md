---
name: epm-planning
description: Explore Oracle EPM Planning data or execute documented Planning REST tasks using shared EPM Auth. Strategic Modeling and infrastructure requests belong to their own domains.
---

# Oracle EPM Planning

- For business-data questions, read [data exploration](skills/data-exploration/WORKFLOW.md).
- For Business Concept export or download requests, use the [server-generated workbook](skills/data-exploration/references/business-concepts-operations.md#export-or-download), not a locally assembled JSON file, unless the user explicitly requests another format.
- For application or component management, read the [Planning REST workflow](references/planning-rest-workflow.md). Find the operation through the [API task index](references/specs/README.md) and [endpoint index](references/specs/endpoint-index.md), then inspect its YAML schema. The [create application](references/specs/epm-pbcs-createapplication-api.yaml) contract is available for direct REST clients; form, dashboard and application updates are in [applications](references/specs/epm-pbcs-applications-api.yaml).
- For live access, use shared [Auth](../Auth/Auth-SKILL.md). Both workflows require an Auth-issued executor for the selected target. Do not collect credentials or switch authentication methods here.

A complete, explicit user request needs no separate skill-level confirmation exchange. Clarify missing task details
only when necessary; existing host controls and Planning permissions still apply.

YAML coverage does not guarantee runtime support. The generic REST adapter supports cataloged JSON operations;
non-JSON operations remain reference contracts unless the host has a compatible executor.
Business Concept and association writes and semantic workbook imports follow direct user instructions using shared
Auth and server authorization, without `confirmWrite` or host callbacks. Preserve associations, read back changes
and honor requested previews. Other writes retain their existing approval and verification controls.
Never use the REST workflow to bypass an exploration policy denial.

The YAMLs describe REST contracts for direct API clients, including [curl](references/direct-curl.md). They do not make every endpoint an executable skill operation. Application creation and specification standardization are not 26.11 Planning skill workflows. Use [Core](../Core/Core-SKILL.md) for infrastructure administration and the [root router](../SKILL.md) for Strategic Modeling.
