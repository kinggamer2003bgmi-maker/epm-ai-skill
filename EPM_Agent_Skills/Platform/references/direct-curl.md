# Direct Planning REST with curl

The published [YAML contracts](specs/README.md) can be used without the Planning
skill runtime. Select a public method and path from the
[endpoint index](specs/endpoint-index.md), confirm the request schema and server
version in its YAML, then use an authorized Planning identity for that target.
This is a separate REST-client path; it does not extract credentials from, or
reuse, a private shared-Auth session. Skill-driven execution continues to use
[shared Auth](../../Auth/Auth-SKILL.md).

Keep the target URL and credential source explicit. For Basic authentication,
put `user = "<username>:<password>"` in a private curl configuration file,
owned by the user and readable only by that user. For an OAuth access token,
use `header = "Authorization: Bearer <access-token>"` in that private file.
Do not put credentials in the command line, skill files, YAML, output, or a
repository. Refresh expired tokens through the customer's approved identity
flow; do not silently switch accounts or authentication methods.

```sh
curl --fail-with-body --silent --show-error --proto '=https' \
  --config "$PRIVATE_CURL_CONFIG" \
  "$EPM_BASE_URL/HyperionPlanning/rest/v3/applications"
```

Set `EPM_BASE_URL` to the selected environment's HTTPS origin, without a trailing
slash or service path, and set
`PRIVATE_CURL_CONFIG` to the absolute path of the private config file. For
other endpoints, use the exact method, path, parameters, headers and JSON body
defined by that endpoint's YAML. Avoid redirects, inspect HTTP status and
response context, and never infer success from an error body. Use the explicit
request's target and payload; clarify only missing details rather than asking
for the same confirmation again. Use the returned business outcome and reuse
available verification evidence. Read back only when requested or required by
the operation's preservation/verification contract. Host controls still apply;
curl cannot bypass an exploration policy denial or missing authorization.
