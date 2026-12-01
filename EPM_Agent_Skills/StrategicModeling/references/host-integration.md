# SM Client Host Integration

Authentication belongs to the sibling [Auth skill](../../Auth/Auth-SKILL.md) and its
[shared session contract](../../Auth/references/session-contract.md). The SM
adapter accepts the generated registry and returns an Auth-issued executor.
All Basic, OAuth, refresh-token, and private-file handling remains in Auth.
The assistant displays an exact proposal and waits for the user's approval in
chat. No desktop dialog or host approval callback is required. A host may supply
transport configuration.

## Discovery and direct embedding

Use `discover({keyword, effect})` for compact summaries, then `describe(name)`
for the selected input schema. Neither operation contacts EPM or establishes
permissions. Unsupported capabilities appear only with `includeUnsupported`.
Load supporting references as needed; the runtime reads contracts and mappings.

From this domain folder:

```js
import { createSmClientLibrary, createSmConnectionProvider } from './scripts/epm_sm_core/index.js';
const provider = createSmConnectionProvider({
  environmentRegistry: '/absolute/path/to/environments.json',
  connectionName: 'demo',
});
const sm = createSmClientLibrary({ provider });
const operations = sm.discover();
const schema = sm.describe('sm.compare');
const answer = await sm.invoke('sm.compare', {
  product: 'strategic-modeling', server: 'demo', application: 'EPBCS', model: 'Sales US',
  accounts: ['Earnings Per Share'], baseline: 'Base', comparison: 'Forecast',
  periods: ['2026', '2027'],
});
await provider.close();
```

The assistant must display the resolved target, scenario plan, account changes,
and tradeoffs, then wait for an explicit user approval in chat. Only after that
reply may it call `sm.execute-proposal` with the retained `proposalId` and
`confirmedDigest`. The digest binds the request to the retained plan; it is not
cryptographic proof of human consent. The assistant enforces that conversational
step, while Auth and the REST service enforce identity and permissions.
Keep one library and provider instance for proposal creation and execution.
A library connection provider must return an executor branded by Auth and bound
to the current SM/Auth catalog. An object with an `execute` function, identity
string, or constructed headers cannot substitute for this executor.

## Optional host extensions

The launcher `scripts/epm_sm.mjs --host /absolute/path/to/host.mjs` accepts a
module whose default export contains only `transport`:

```js
export default {
  transport: async (url, options) => configuredFetch(url, options),
};
```

The raw transport must return a native Response with the observed HTTP status,
use approved TLS/proxy configuration, honor cancellation, avoid redirects and
never retry writes. Shared Auth also uses this transport for any renewal calls.
It is trusted host code; do not change the supplied target, headers or request.
No host option may provide an independent connection, opaque credential/session identity, authentication
callback, or credential source. Never expose request headers in host logs.

## Execution trace

An invoke request may set `traceMode` to `off` (default), `summary`, or `detailed`
outside business arguments. The library takes these options as its third argument;
the JSON launcher takes top-level fields:

```json
{"id":1,"action":"invoke","operation":"sm.context","arguments":{"product":"strategic-modeling","server":"demo","application":"EPBCS","model":"Sales US"},"traceMode":"detailed","clientSelectedSkill":"epm-strategic-modeling","clientSelectedGuide":"data-exploration"}
```

Requested traces show the invoked `sm.*` operation, timings and observed statuses.
Detailed traces include REST operation, method, route template, effect, status and
time. They exclude resolved identifiers, query values, bodies and credentials.
Failures retain sanitized evidence where available. Raw `executionDetails`
remains for compatibility; do not show it conversationally unless requested.

The runtime cannot verify client skill selection. The domain selection and guide
are separately labeled `client-reported`. Neither is authorization evidence.
Only `epm-strategic-modeling` is accepted as `clientSelectedSkill`; upstream's
standalone `sm-modeler` name and the supporting-guide names are not aliases.
Omit the field when the client's actual skill selection is unknown.

## Approval and writes

- `sm.scenario-proposal` and `sm.eps-proposal` perform read-only Goal Seek calls.
- `sm.create-scenario-proposal` resolves an explicit account list and proposes
  an inherited scenario without importing data or calculating.
- Proposals remain in process memory with an opaque `proposalId`.
- `sm.execute-proposal` accepts only that ID, its matching digest, and target
  context. The launcher accepts neither arbitrary import JSON nor an approval boolean.
- The assistant must wait for actual user approval of the exact displayed plan.
  A model-generated claim of consent is insufficient. The runtime cannot inspect
  the chat transcript to prove consent independently.
- Auth-derived identity and origin, application, model, expiry and parent values
  are checked. Replacing a credential or changing the Auth binding invalidates
  execution. Ordinary token renewal must retain the same Auth-derived binding.
- Goal-driven execution creates a new INHERITS scenario, imports reviewed
  intersections, calculates, reads back inputs and the goal, then compares.
- Direct scenario creation calls the create endpoint once and reads back its
  name, parent, inheritance, actuals setting and account list. A missing or
  conflicting read-back is reported as a validation failure.
- Replays, collisions, partial failures or missing read-back stop execution.
  Source scenarios are never written; unchanged inputs remain inherited while
  dependent calculated values may change.
- The mutex is process-local. Another client can change a model between checks;
  no server lock or distributed transaction is claimed. Never retry an uncertain
  write or automatically delete a partial scenario.

Parent values are rechecked after chat review. Approval does not guarantee
weighted combinations converge; report target-validation failures honestly.

## Product boundary and release status

Generated REST calls stay under `/HyperionPlanning/rest/sm/v1`. SM does not call
Planning cube/form routes or Business Concepts. Auth binds the actual origin and
opaque credential/session identity; a connection alias cannot override either. A domain catalog fingerprint
includes the SM contract and runtime plus Auth implementation, so changed code
requires fresh proposals. Restart the library when switching target or session.

Metadata is cached only within an invocation and values are fetched afresh.
Cross-question metadata caching is deferred pending identity-rotation, permission
invalidation and native-host validation. SM remains a release candidate. Live EPM,
chat approval, native-platform and Planning coexistence acceptance remain pending;
offline regression results do not establish them.
