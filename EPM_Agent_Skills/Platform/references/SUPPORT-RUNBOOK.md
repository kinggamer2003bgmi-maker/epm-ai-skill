# Planning support

Use public error code, HTTP status when present, and a correlation ID only when
needed. Do not publish raw provider objects, session paths, authorization,
cookies, request payloads, business data or response diagnostics.

For missing/invalid sessions, use [Auth](../../Auth/Auth-SKILL.md). Planning does not
repair credentials or accept independent header callbacks. A provider error
means the supplied integration could not return an Auth executor; check binding
and target selection before asking for replacement credentials.

For 401/403, preserve the response classification and invalidate affected
Planning metadata. Do not infer token expiry, cookie expiry or a particular
missing role from status alone. Follow Auth's documented recovery for confirmed
authentication issues. Never replay an uncertain export or write automatically.

Run `node scripts/doctor.js` from Planning for local runtime/schema diagnostics.
The doctor performs no login or service probe. Use explicit operation requests
for connectivity checks only when the user needs that check.
