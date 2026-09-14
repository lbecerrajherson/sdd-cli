# Security and trust model

## What SDD hooks are for

The Codex adapter adds local guardrails that reduce accidental workflow bypasses. It blocks direct writes to protected SDD state, locked phase artifacts, project hook configuration, and agent attempts to execute human approval commands.

## What SDD hooks are not

Hooks are not a complete enforcement or authorization boundary. A sufficiently privileged process can change files outside the observed hook path, uninstall the CLI, alter repository history, or change policy files. Current Codex documentation likewise describes tool hooks as useful guardrails rather than a complete enforcement boundary.

For strong organizational assurance, combine sdd-cli with:

- OS/repository permissions;
- protected branches and mandatory pull-request review;
- CI quality gates;
- signed commits/tags where required;
- secret scanning and dependency/security tooling;
- least-privilege service credentials;
- independent production deployment controls.

## Human approvals

Interactive approval is the default. Non-interactive approval requires `--human-ack`, which means “a human already reviewed and approved this exact artifact.” The Codex hook blocks agent commands that invoke `sdd spec approve`.

This is an auditable workflow convention, not cryptographic human-presence attestation.

## Reporting

If you discover a security issue, do not publish secrets, exploit tokens, or private repository material in a public issue. Share a minimal reproduction with the project maintainer through the repository's private reporting channel when available.
