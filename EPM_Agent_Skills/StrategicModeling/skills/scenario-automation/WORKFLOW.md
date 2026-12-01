# SM Scenario Automation

Reuse explicit SM context and the [domain Auth workflow](../../StrategicModeling-SKILL.md).
Use [Auth](../../../Auth/Auth-SKILL.md) for authentication. Read
[host integration](../../references/host-integration.md) when configuring transport
or keeping a persistent proposal session.
Describe the selected operation before invoking it; do not load unrelated schemas.

For a scenario with an explicit account list and no requested value changes,
resolve the model, parent, unique scenario name and each account. Describe and
invoke `sm.create-scenario-proposal`. It proposes an `INHERITS` scenario with
`useActuals=NEVER` and does not import values or calculate. Show the exact
account IDs and names before approval. After approved execution, report the
scenario metadata read-back; do not claim any financial outcome.

For a goal-driven scenario:

1. Resolve a parent scenario, target account, target period, desired value or
   improvement percentage, selected editable levers, comparison periods and a
   unique scenario name. Do not silently assume Sales US, Base, 2029 or specific
   lever accounts. Audit evidence and user review must inform lever selection.
2. Describe and invoke sm.scenario-proposal. Set strictlyGreater=true when the
   requirement is more than a stated improvement. It is a read-only proposal.
3. Show exact inputs, raw/display units, target, inherited assumptions and
   tradeoffs. Weighted combinations of single-lever solutions are not verified
   combined outcomes. No success claim before calculation and read-back.
4. Ask the user in chat to approve the displayed proposal. Stop this turn and
   wait for their reply. An explicit approval of this exact proposal is required;
   silence, a prior general instruction, or an assistant-generated claim is not
   approval. If several proposals are pending, clarify which one was approved.
   If the user changes any detail, generate a new proposal and review it again.
   After approval, invoke sm.execute-proposal with the retained proposalId,
   unchanged target context and the proposal's confirmedDigest. Keep the same
   launcher process running between these steps.
5. Return create/import/calculate status, input and target read-back validation,
   parent-versus-new-scenario comparison, chart-ready results and tradeoffs.

This workflow imports only approved intersections into newly created scenarios.
Other inputs remain inherited; dependent calculated outputs can change. Never
overwrite Base or another existing scenario. Never automatically retry a write,
delete a partial scenario, or claim success on an incomplete result.

The assistant is responsible for observing the user's chat approval before
sending confirmedDigest. The digest binds execution to the retained plan, but
the runtime cannot independently verify who wrote the chat message. Auth still
enforces the acting user's connection and server permissions. If the process
restarts, the proposal expires, or the source changes, regenerate and review.

Goal Seek alone is read-only. To apply a Goal Seek result, propose a uniquely
named inherited scenario with the selected lever and target, show the exact
change, ask for chat approval, then execute and read back. Do not directly
change the source scenario.

When the user requests an execution trace, set traceMode=summary or detailed
outside the operation arguments. Report only returned steps, including failed
or uncertain writes; never infer completion. Supply clientSelectedSkill=epm-strategic-modeling and
clientSelectedGuide=scenario-automation only when selected, and label them
client-reported.
