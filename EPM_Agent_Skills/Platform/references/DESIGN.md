# Planning design

`Platform-SKILL.md` selects the data exploration guide. `scripts/epm_planning.js` is the
persistent JSON adapter, and `scripts/epm_planning_core/` contains operation
registration, schemas, Planning transport and business context. API source
references are under `references/specs/`; they describe wire contracts and do
not supply credential setup instructions.

The shared Auth skill owns authentication, renewal and optional memory cookies.
`auth_bridge.js` computes a source fingerprint and creates Auth executors from
private session references. `connection-binding.js` verifies the Auth brand,
HTTPS origin and Planning defaults. It never accepts arbitrary authenticated
callbacks or caller-created header providers.

Planning owns request validation, exact operation paths, serialized payloads,
streaming consumption, cancellation, response limits, domain metadata caches,
POV and write policy. Auth failures stop execution without automatic replay.
A 401 or 403 invalidates domain caches; no status alone proves a specific cause.

Transport access and operation authority are separate. A valid session cannot
approve a business write, broaden a requested data slice or authorize a retry.
Provider refresh increments identity revision; cached results and in-flight
reads cannot populate a later identity's metadata cache.
