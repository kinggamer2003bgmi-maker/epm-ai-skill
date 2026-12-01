---
name: epm-auth
description: Prepare and manage shared Oracle Cloud EPM authentication sessions for domain skills or authentication-only requests. Supports device-code SSO, Basic, supplied OAuth access tokens, rotating refresh tokens with IDCS discovery, and explicitly selected credential attachments. Does not execute domain operations.
---

# Shared Oracle EPM authentication

Auth owns all credential handling and authentication for [Core](../Core/Core-SKILL.md),
[Platform](../Platform/Platform-SKILL.md), [StrategicModeling](../StrategicModeling/StrategicModeling-SKILL.md),
and future domain skills. It can also handle authentication-only requests from
the [root router](../SKILL.md). Establish the requested domain operation's
availability before initiating authentication.

## Session workflow

1. Reuse a usable private `environment_registry` already established for the
   same target and credentials. A request for a fresh REST call alone does not
   require a fresh session.
2. For setup, replacement credentials, selected uploads, or recovery, read the
   applicable section of the [authentication procedure](references/authentication.md).
   Reuse non-secret details already supplied. A `client_id` plus
   `serviceInstanceID` or EPM `scope` automatically selects Device Code SSO;
   explicit file-based authentication takes precedence. For SSO, request only
   missing SSO configuration and follow the [device-code procedure](references/sso.md),
   without asking for a credential file. When an exact selected file has no
   explicit authentication method, use the private `inspect-basic-config`
   procedure to recognize Basic uploads containing one or more four-field
   environment blocks without reading their contents into chat. Explicit
   OAuth/SSO inputs bypass this inspection.
   For new Basic setup, ask the user to put the
   four fields in the [Basic configuration template](references/authentication.md#basic-configuration-file)
   into a file, repeating the block for each environment, upload it to the
   agent, and start the conversation. Environment names are arbitrary,
   nonempty labels that must be unique within the file. For OAuth
   file-based authentication, request only missing target, client ID where
   applicable, and private credential path or selected file reference.
   No authentication or operation requires the user to provide an application
   type or business process. Auth leaves `business` absent when not supplied.
   Consumers preserve known supplied metadata and use `Planning` only where
   an internal routing value is needed and no value is available. This is a
   configuration default, not product discovery. Do not infer a product from
   a URL or name or require discovery before proceeding. Never ask for a
   password, private device code, access token or refresh token in chat.
3. For a file or attachment, run `scripts/epm_auth.py bootstrap` from `Auth/`.
   It validates every Basic block before creating private session artifacts
   offline. One environment returns an absolute `environment_registry` path;
   multiple environments return a name-to-receipt mapping with a separate
   private session for each. Use `--environment-name` for an exact named
   selection when appropriate; otherwise retain the mapping and ask which
   environment only when the operation's target is ambiguous. Never select
   the first environment by default. For SSO, run `login`, display the returned Oracle
   verification link and short `user_code`, then use `login-poll` for bounded
   polling while the user completes federated sign-in. Auth saves the refresh
   token durably and caches the initial access token before returning the same
   session handle. Keep the private `device_code` inside the helper.
4. Return the selected environment's session handle to the domain. Before a
   validated live request, the domain consumes Auth's [provider contract](references/session-contract.md).
   Core continues with its own operation and approval procedure. Bootstrap's
   `oracle_authentication: "not_checked"` and `request_sent: false` describe
   local preparation; SSO additionally reports token issuance. Neither proves
   EPM access. Auth-only setup sends no EPM probe.

Use Python 3.10 or later. On macOS/Linux verify `python3 --version` and replace
`python` in reference examples with `python3`. For Windows interpreter/runtime
selection use the shared [execution-environment procedure](../Core/references/execution-environment.md);
Auth command paths still resolve from `Auth/`.

## Select the relevant procedure

| Need | Reference |
|---|---|
| Device-code SSO in local Codex or ChatGPT browser | [SSO, user verification, polling and storage](references/sso.md) |
| Basic, supplied access token, or raw refresh token | [Method selection](references/authentication.md#method-selection) and [bootstrap](references/authentication.md#bootstrap-and-session-handoff) |
| Explicit upload, `@file`, or Library credential selection | [Credential attachments](references/authentication.md#uploaded-credential-attachments) |
| Refresh rotation, renewal, caching, locking, or ambiguous exchange | [Refresh lifecycle](references/authentication.md#refresh-token-lifecycle) |
| Authentication rejection or changed credentials | [Recovery](references/authentication.md#failures-and-credential-changes) |
| Runtime integration or authentication implementation changes | [Session contract](references/session-contract.md), [validation boundary](references/authentication.md#session-validation-and-bindings), and [auth schema](references/authentication.schema.json) |
| Platform or Strategic Modeling JavaScript runtime integration | [Node session contract](references/node-session-contract.md) |

## Authentication boundary

Credentials stay in private files or memory inside Auth. Never expose secrets
through chat, model-visible file reads, shell arguments, environment variables,
plans, logs, or returned artifacts. Use only the exact user-selected source;
filenames do not select an authentication method. Keep Basic, supplied access
token, refresh-token, and SSO method selection inside Auth. The returned short
`user_code` is intended for display; the private `device_code` is not.

The domain chooses a permitted transport from the executor context and supplies
it through a bridge. Auth uses that same transport for credential-free IDCS
discovery and its exact validated token exchange. Auth bootstrap and local
binding/approval validation stay offline. Explicit SSO login performs device
authorization and bounded protocol polling; do not treat `authorization_pending`
or `slow_down` as permission to retry a failed business request. A domain may
perform its specified authorized reads while preparing a business proposal.
Refresh renewal happens only before an authorized live request; persist each
replacement refresh token before using its access token. Reuse the authoritative
rotated file, never a stale upload.

Outside the device flow's bounded pending/slow-down polling, stop after an
authentication or exchange failure; never automatically replay a token or domain
request, switch methods, delete coordination state, or change transport. Follow
the recovery procedure for one explicitly requested attempt.
Auth does not grant business-operation approval or Oracle roles. Domain skills
own operation validation and approval, while Oracle enforces account privileges.
