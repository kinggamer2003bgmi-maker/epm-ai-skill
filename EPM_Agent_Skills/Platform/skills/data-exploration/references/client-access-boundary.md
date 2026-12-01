# Planning access boundary

Select a named Planning connection backed by the shared [Auth skill](../../../../Auth/Auth-SKILL.md).
Use existing target context when unambiguous. A missing session follows Auth's
procedure; Planning never accepts credential values or arbitrary executor handles.

Business context (`server`, `app`, cube, Form and POV) stays in Planning.
Authentication identity and session lifecycle stay in Auth. Keep target-specific
metadata separate and invalidate it after identity or permission changes.
A local `use_context` does not authenticate or change server preferences.

Use one client or persistent adapter across questions. Local discovery and
schema inspection require neither credentials nor network access. A live
operation validates the private Auth binding before reading cached business
metadata and again before submission. Failed authentication cannot authorize a
business operation or an automatic replay.

Read the domain [host integration contract](../../../references/HOST-INTEGRATION.md)
for provider and streaming integration. Do not expose credentials, private paths,
headers, cookies or raw server diagnostics in business answers.
