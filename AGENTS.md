# Oracle EPM collaboration guidance

- Route Oracle EPM authentication through `EPM_Agent_Skills/Auth` and keep credentials outside the repository.
- Never print passwords, tokens, authorization headers, session secrets, or binding keys.
- Bootstrap a private local session from the collaborator's own `epm_config.txt`.
- Discover the actual Oracle application name before constructing application-scoped REST paths. The symbolic environment name may differ from the application name.
- Use registered read operations to inspect state before preparing a change.
- Require a narrowly scoped host approval for each write or job execution, including the exact environment, application, operation, payload, and runtime prompts.
- Poll asynchronous Oracle jobs through their documented status endpoint and report the final Oracle status.
- Keep generated registries, credentials, active approval providers, approval markers, and machine-specific request files out of Git.
