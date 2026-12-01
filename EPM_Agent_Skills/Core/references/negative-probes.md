# Registered negative-wire probes

Read this reference only for an explicit malformed-request or authorization
test. Run commands from `Core/` using the network context established
under `Core-SKILL.md`. Approval-required probes use the [approval workflow](approvals.md).

Use a negative-wire probe only when a test explicitly requires a malformed or
otherwise contract-invalid request that the ordinary structured operation must
reject locally. Probes are integrity-hashed variants of an existing registered
operation. Each one fixes its method, path, media type, and body in the selected
registry and is selected only through its exact `negative_probe` context value.
Never add or accept a generic raw URL, caller-selected method, caller-selected
media type, arbitrary raw body, redirect toggle, proxy, CA, or Authorization
header.

Run payload-validation probes with a Service Administrator so a privilege
denial does not mask request validation. Use a least-privilege session only for
an explicit authorization test. Redirects remain blocked and a probe never
authorizes a second request. Registered read probes execute during dispatch
unless their fixed wire method is explicitly risk-marked to force approval;
export, import, update, and other non-read probes retain the ordinary exact
one-time approval flow. One request is one probe and every approval-gated probe
has one approval. Stop the
matrix if an expected-invalid mutation is accepted, returns a job link, or has
an ambiguous outcome; reconcile state through registered reads before any
cleanup or additional probe, and never retry automatically.
