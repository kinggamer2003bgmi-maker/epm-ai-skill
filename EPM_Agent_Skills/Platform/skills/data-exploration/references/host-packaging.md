# Integrated packaging

This guide is part of `epm-agent-skills/Platform`, with the runtime under
`scripts/epm_planning_core`, a persistent adapter under `scripts` and domain
references. Development tests remain outside the customer archive.
The domain entry point is `Platform/Platform-SKILL.md`; this guide
is a supporting workflow, not an independently installed skill.

Keep sibling Auth beside `Platform`. Node runs Planning and Auth's Node interface;
Auth's private helper also requires Python 3. No external Node packages are
installed. Runtime capability checks are local and do not contact Planning.

Use the Auth session contract for authentication. Embeddings may configure raw
HTTP transport and domain write policy; they cannot replace Auth credential
handling or fabricate authenticated executors. HTTPS target/origin binding,
streaming, cancellation and no automatic replay remain mandatory.

Regenerate file manifests/checksums after moving or changing sources. Offline
validation does not establish live-tenant, enterprise-host or native-platform
acceptance. See the domain release policy and validation notes.
