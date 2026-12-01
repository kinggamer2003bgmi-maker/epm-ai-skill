# EPM Planning

The Planning domain provides the EPM Client Library's JavaScript operations and
data exploration workflow. The published Planning REST contracts are indexed in
[references/specs](references/specs/README.md). It uses the sibling [Auth skill](../Auth/Auth-SKILL.md)
for every authenticated request. Keep the complete `epm-agent-skills` tree together.
Node runs Planning; the shared Auth bridge also requires Python 3. There are no
external Node package dependencies. `npm install` is unnecessary.

Local discovery requires no session or network access:

```sh
node scripts/doctor.js
node scripts/run-library.mjs --describe get_form_data,list_plan_types
```

Reuse a private session created by Auth. Start one persistent process:

```sh
node scripts/run-library.mjs --registry /absolute/private/session/environments.json --server planning
```

Send one JSON object per line, for example:

```json
{"id":"q1","operation":"list_plan_types","args":{"server":"planning","app":"Application"}}
```

Replies contain `{id,result:{data,metrics}}` or `{id,error:{code,message,httpStatus?}}`.
Discover with `discover`, inspect schemas with `describe_operation`, and cancel an
active request with `{"id":"stop","operation":"cancel","args":{"id":"q1"}}`.
Cancellation cannot undo execution. Exports and writes are never replayed
implicitly. Match concurrent responses by their request IDs.

Direct JavaScript use:

```js
import { createClientLibrary, createAuthConnection } from './scripts/epm_planning_core/index.js';
const epm = await createClientLibrary();
const connection = await createAuthConnection({ environmentRegistry: sessionRegistry });
epm.bindConnection('planning', connection, { defaultApp: applicationName });
try {
  const result = await epm.invoke('list_plan_types', { server: 'planning', app: applicationName });
} finally {
  epm.close();
  connection.close();
}
```

Only executors created by Auth can be registered. Legacy raw callbacks,
`getAuthorization`, independent credentials and fabricated session metadata are
rejected. Providers may enumerate or resolve existing Auth executors; their
inventory is optional. HTTPS and the Auth-bound origin are required.

Metadata remains isolated by library instance, named connection and identity
revision. Refresh or rebind after a changed target, principal or permissions;
the Planning client invalidates its metadata on 401/403. Numeric exports remain fresh.
Cookie lifecycle and credential renewal belong entirely to Auth.

Forms and ad hoc exports retain bounded retrieval, complete POV and output
limits. Business Concept and association writes and semantic workbook imports follow
direct user instructions using shared Auth and server authorization, without
`confirmWrite` or host callbacks. Preserve associations, read back changes and honor
requested previews. Other persisted writes remain disabled unless trusted host policy enables
review, single-use request/identity-bound approval, drift checks and read-back.
See the [data exploration guide](skills/data-exploration/WORKFLOW.md)
for business workflow and [HOST-INTEGRATION.md](references/HOST-INTEGRATION.md)
for embedding contracts.

The source repository retains tests and release builders. Run them before
packaging; they are not needed in the customer archive. In the extracted archive,
run `node scripts/doctor.js` and `node scripts/verify-release.js`. See
[VALIDATION.md](references/VALIDATION.md) for the evidence boundary. The customer
archive includes the root router and Core, Auth, Platform and StrategicModeling
domains.

The [Planning router](Platform-SKILL.md) separates business-data exploration
from documented [Planning REST tasks](references/planning-rest-workflow.md).
The REST adapter reads the release/26.11 YAML catalog and uses the same private
Auth session as the exploration client. It never accepts independent credentials.
