---
name: epm-strategic-modeling
description: Explore Oracle EPM Strategic Modeling models and use approval-gated scenario workflows. Planning cube/form operations and Core administration belong to their own domains.
---

# Oracle EPM Strategic Modeling

Select the relevant guide:

- [Data exploration](skills/data-exploration/WORKFLOW.md): model values, comparisons, audit, drivers and read-only Goal Seek.
- [Scenario automation](skills/scenario-automation/WORKFLOW.md): inherited scenario proposals and approved execution.
- [EPS alternatives](skills/eps-scenario-automation/WORKFLOW.md): revenue-led, expense-led and balanced strategies.

For direct REST API discovery, use the [Strategic Modeling OpenAPI contract](references/strategic-modeling-openapi.yaml). The Node client is in `scripts/epm_sm_core/`; its launcher is `scripts/epm_sm.mjs`. The YAML is a contract reference, not proof that every endpoint is a skill operation.

Use shared [Auth](../Auth/Auth-SKILL.md) for live access; the SM client accepts only an Auth-issued executor. Before any scenario mutation, follow the selected guide's exact-proposal approval and read-back rules. Model building, Planning handoff, Monte Carlo and scenario update/delete are unavailable. Use the [root router](../SKILL.md) for other domains.
