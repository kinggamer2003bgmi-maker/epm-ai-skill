# Planning release policy

The integrated release includes the root router and Core, Auth, Platform and
StrategicModeling folders. The Platform folder alone is not an independently
runnable distribution. Release manifests,
checksums, entry paths and the dependency inventory must match the integrated
layout; regenerate them after source changes.

Offline checks cover JavaScript syntax, operation/schema regressions, Auth-only
binding, private synthetic sessions, streaming, cancellation, response limits,
identity-sensitive cache invalidation and guarded writes. They do not certify
an Oracle environment, enterprise host, native platform, legal clearance or live
write controls. Source package validation statements predate this integration
and are historical, not evidence for the integrated runtime.

Never include populated session registries, passwords, tokens, private keys,
launch configuration, business exports or caches in a release. Keep raw service
diagnostics and private transport details out of ordinary replies. Pattern scans
are useful checks, not comprehensive secret scanning or publication approval.

Business Concept and association writes and semantic workbook imports use shared Auth
and server authorization for direct user requests, without `confirmWrite` or host
callbacks. Preserve associations, read back changes and honor requested previews.
Other persisted writes stay disabled by default. Enabling them requires trusted
preflight approval, drift checks and read-back verification. No mutation or
export is automatically replayed. Resource limits and requested data scope
remain enforced independently of authentication.
