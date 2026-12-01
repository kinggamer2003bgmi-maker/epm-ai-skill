# SM EPS Scenario Alternatives

Follow [SM Scenario Automation](../scenario-automation/WORKFLOW.md) for context,
approval and mutation handling. Use the [domain Auth workflow](../../StrategicModeling-SKILL.md)
and [Auth](../../../Auth/Auth-SKILL.md) for authentication.

Resolve the exact EPS account, parent, year, target, unique name prefix, editable
revenue lever and expense lever. Ask when EPS or lever choice is ambiguous. Do not
default revenue to a demo-specific account or assume EPS uses model currency scale.

Describe and invoke sm.eps-proposal with those explicit inputs. Review all three
plans with the user. After explicit approval in chat of the exact proposal,
invoke sm.execute-proposal with its proposalId and confirmedDigest.
Compare only calculated and read-back-validated outcomes. Explain the actual
tradeoffs rather than selecting a winner from the proposed values.

For PARTIAL_PREVIEW or NOT_CONVERGED, show each alternative's status. Preserve
successful single-lever previews, but do not describe them as created scenarios.
Show unsuccessful outcomes and balanced EPS as unavailable, not estimated.
Non-convergence does not prove infeasibility. Ask the user how to proceed;
do not switch levers automatically or execute a subset of the requested plans.
These results have no executable proposal ID. Regenerate an exact proposal for
the user's selected scope before requesting approval.

A balanced plan uses weighted single-lever solutions, not a joint optimizer.
Its requested EPS is a target, not a verified combined result; validation follows
approved creation, calculation and read-back.

No Monte Carlo API is implemented. State that limitation; never label a
deterministic comparison a probabilistic simulation. Planning handoff and new
model creation are not implemented by this skill.

For an optional execution trace, follow the scenario skill's trace guidance
and report clientSelectedSkill=epm-strategic-modeling and
clientSelectedGuide=eps-scenario-automation only when selected.
