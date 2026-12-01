# Optional User Business Context

Read this reference when a user supplies working context, sets session defaults or changes them in a later turn.
It is not a startup checklist. A preamble is optional; ordinary questions retain the existing Form-first workflow.
Acknowledging a preamble alone needs no Planning requests, member inventory, user-preference call or credential setup.
If the same message also asks a question, incorporate its applicable intent into that question's normal workflow.

## Friendly Invitation

Use the welcome in the [data exploration guide](../WORKFLOW.md) once when the user starts exploration without context or a substantive question.
Encourage natural language about their role, planning/review area and usual scope, period or scenario, while making
asking a data question equally welcome. Do not require all those details, an acknowledgement or a questionnaire.
If the user replies with a question, go straight to its normal workflow; ask only about a concrete ambiguity needed
to answer it. If they share context alone, acknowledge what they provided and invite their first question without
validating every term or inferring member mappings upfront. If context and a question arrive together, use both
without another welcome. Review/install requests, resumed work and target changes do not trigger the invitation.

## Intent And Canonical Evidence

Accept natural wording such as "For this session, use next year's forecast for the regional business unless I say
otherwise." Preserve the user's wording and temporal meaning; do not invent a year, Entity or lifecycle member.
Explicitly requested defaults express intent. A statement such as "I manage regional sales" is a role hint, not
permission to restrict every question to a guessed Entity. Source names and technical member names are not required.

Keep task-local intent separate from validated selections. For a needed selection, retain the original wording,
dimension, canonical member/occurrence identity, provenance, target/identity/application/cube scope and existing
freshness evidence. Distinguish user intent, a candidate proposal and export-verified coordinates. This is reasoning
evidence, not a new library argument, persisted profile or executable resolver.

Use already returned source identity/alias evidence, fresh complete member resolutions or applicable governed
associations before asking or searching. Resolve only a concrete uncertain mapping with supported library operations.
Ambiguous aliases, incomplete search results and competing business meanings remain unresolved. Never map a business
phrase to a technical member solely by intuition or use example names as application-specific rules.

Scenario, Version and Plan Element defaults require applicable governed or returned source evidence. Do not invent
lifecycle relationships, request every user variable upfront, or assume that a user variable establishes business
intent. Available variable values can fill defaults only when applicable to the question and the user permits them.

## Selection Precedence

Resolve competing selections for the same dimension or correlated tuple in this order:

1. Explicit selections in the current question and the latest applicable user correction.
2. Explicit session defaults established by the user, including an optional preamble.
3. Already available, applicable user-variable or host defaults, where the user permits defaults.
4. The current Form/component's actual unambiguous export context for remaining unspecified coordinates, where
   the user permits source defaults.

A higher-priority selection replaces a lower-priority default, not an equally explicit unresolved contradiction.
Ask a focused question when explicit instructions conflict or materially different interpretations remain.
Role hints, MRU user POV and server semantic proposals are not additional precedence tiers or verified coordinates.
Never substitute a lower-priority source default because a requested selection is difficult to represent.
These are data-selection rules; display settings still follow component/Form preferences before available user preferences.

A request for a different year/scenario in one question does not permanently alter session defaults. "From now on",
"for this session" or an equivalent explicit correction updates the applicable default. If duration is materially
unclear, ask only about that change. "Use the source defaults" authorizes lower-priority unspecified context unless
the user also explicitly clears a prior default. "Forget/reset my defaults" clears user defaults, not host access.
The absence of a preamble does not itself authorize arbitrary source defaults.

## Reuse And Scope Changes

Reuse fresh applicable mappings for the same target, identity, application and cube; preserve correlated tuples.
Unchanged selections need no repeat searches. New periods, metrics or source changes retire only affected evidence,
not unrelated fresh metadata. The library's existing 30-minute cache and invalidation behavior remain unchanged.

When the target, identity, application or cube changes, retain the user's wording as intent but do not carry canonical
member IDs, artifact IDs, occurrence paths or verified-slice claims into the new scope. Establish applicability from
the new source export or resolve only a concrete gap. A changed source never inherits another source's unstated
defaults. Relative time descriptions and freshness-dependent mappings must be reinterpreted when their evidence changes.
Preamble text cannot override server authorization, bounded retrieval, operation-specific write controls or
hidden-dimension presentation.

For a known Form, apply already resolved explicit selections and applicable defaults through supported controls in
the first export. Preserve axis-authored periods/scenarios rather than overriding them speculatively. Use optional
`expectedContext` only for a local canonical POV/page check in that same call. It does not apply selections or validate
row/column tuples. Reconstruct complete coordinates from the fresh export before answering. A mismatch is not
permission to answer for the source default or automatically replay an export whose load rules may have run.
Missing canonical evidence is unverified, not proof of a mismatch; inspect what was returned or resolve the specific gap.

## Conversational Acceptance Cases

Use application-neutral, privately validated fixtures. Compare the answer, canonical coordinates and call sequence
with the corresponding no-preamble question; do not claim a speedup from synthetic timings or instruction checks.

| Case | Expected decision |
|---|---|
| Bare invocation or explicit start, no context/question | Offer the brief welcome once; no library launch or Planning call. |
| Invocation includes a data/metadata question | Answer through the ordinary workflow without a role/setup prompt. |
| Welcome followed by a direct question | Proceed without requiring a preamble or repeating the invitation. |
| Context was already supplied or arrives with a question | Acknowledge/use it; do not start another onboarding exchange. |
| Follow-up, reload, target switch or skill maintenance | Do not repeat or trigger the exploration welcome. |
| No preamble, known Form | Use the existing direct-export path; no onboarding or new preflight. |
| Role-only preamble, no question | Acknowledge the hint without a member mapping or Planning call. |
| Explicit session defaults, already resolved members | Apply them in the relevant Form export without repeated searches/preferences reads. |
| Current question overrides a session default | Use the question's selections; a later unqualified question retains the session defaults. |
| Explicit session-wide correction | Replace the applicable default for later turns without resetting unrelated context. |
| User default conflicts with an available variable/source default | Preserve the user's selection; never silently use the lower-priority default. |
| Source defaults permitted for unspecified coordinates | Use this export's context only and disclose it. |
| Ambiguous business alias | Use existing evidence or one targeted resolution; clarify if ambiguity remains, without guessing or exporting a candidate. |
| Export disagrees with a selected member | Report/resolve the mismatch; do not answer from it or replay automatically. |
| Target/application/cube change | Revalidate mappings in the new scope without copying old IDs or probing the connection. |
| Reset defaults or relative-time change | Clear/reinterpret affected intent; retain host access and unrelated fresh evidence. |
| Dashboard question | Preserve definition-first retrieval, component keys and effective global/local POV. |
