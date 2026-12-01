# Planning integration validation

The Planning data exploration guide, Node client, shared Auth integration and
published REST contracts are packaged together. YAML coverage does not expand
the executable exploration operation registry automatically.

Run the packaged checks from the Platform folder:

```sh
node scripts/doctor.js
node scripts/verify-release.js
node scripts/run-library.mjs --check
```

Development regressions live outside the customer package, in the source
repository's test assets. Run the applicable tests before packaging.
Regression fixtures use synthetic private Auth sessions and mocked raw
transports. Tests exercise the actual shared Auth brand/session boundary while
retaining domain business behavior, cancellation, streams, bounds and approval
checks. They make no live Oracle requests. Authentication unit tests reside in
Auth; Planning tests cover domain integration and reject independent providers.

A passing offline run does not establish live API support, end-to-end latency,
production write approval controls or platform certification. Record the actual
commands and results when validation is performed; no live acceptance is implied.

