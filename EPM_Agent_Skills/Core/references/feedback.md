# Cloud EPM feedback

Read this reference for requests to create or submit Cloud EPM feedback.
Run commands from `Core/`. Apply the
[approval workflow](approvals.md) to the registered effect.

Treat requests to create, submit, send, or provide Cloud EPM feedback, including
feedback "with a comment," as the environment-level operation
`infra.feedback.submit` in `environment-services-maintenance`, even when the
selected business is Planning. Do not reinterpret feedback as an annotation or
invent a Planning application, form, task, user variable, or other business
object. If surrounding wording remains ambiguous, dispatch with exact
`--group environment-services-maintenance --operation infra.feedback.submit`.
Map the user's comment to `body.configuration.description`; supply a nonempty
`body.configuration.configuration` diagnostics map and a local diagnostics ZIP
whose name is `body.fileName` and whose file binding is `files.attachment`. If
the user requests dummy values or objects, synthesize only those local feedback
inputs, never an unrelated Oracle EPM object.
