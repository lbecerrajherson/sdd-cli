# Security and trust model - SDD-CLI 2.0

## Purpose

SDD-CLI reduces accidental and agent-driven workflow bypass and makes important engineering evidence auditable. It is **not** a sandbox, IAM system or cryptographic authorization service.

## Threat model addressed by local guardrails

The adapters attempt to block normal coding-agent tool paths that would:

- directly edit `spec.json`;
- write locked requirements/design/tasks/correctness/contract artifacts out of phase;
- overwrite managed semantic-analysis/review evidence;
- alter `.codex/hooks.json` through the guarded tool path;
- auto-run `sdd spec approve requirements|design|bugfix|quick` from the agent shell;
- bypass phase gates through common shell/PowerShell/Python file-write forms.

Adversarial tests cover POSIX redirection, `cp`, `mv`, PowerShell `Set-Content`, common Python writes, apply-patch style writes, direct state edits and autoapproval attempts.

## Explicit non-goals

A process/user with sufficient repository or OS permissions can potentially:

- uninstall/replace SDD-CLI;
- change hook/adapter files through an unobserved path;
- rewrite Git history;
- alter CI configuration;
- modify the repository using tools not intercepted by a given agent adapter;
- falsely assert `--human-ack` outside the guarded agent path.

Therefore hooks are guardrails, not the final security boundary.

## Human approval

Approvals store the hash of the exact artifact approved. A later edit makes the approval stale.

Interactive approval is preferred. `--human-ack` exists for scripted/non-interactive operation and means: **the operator asserts a human already reviewed the exact current artifact**.

Agent adapters block normal agent attempts to invoke human gate approval. This is auditable workflow enforcement, not cryptographic proof of human presence.

## Semantic analysis and reviews

Semantic-analysis and independent-review artifacts are written through CLI commands and treated as managed integrity artifacts by hooks. Their target hashes/fingerprints prevent reusing an old PASS/APPROVE after the target changes.

Review identity is an audit label; SDD-CLI 2.0 does not authenticate reviewer identity against an external identity provider.

## Research safety

External research is evidence, not automatic truth. SDD-CLI validates evidence structure/freshness but does not certify source authority. Agents/humans must verify provenance, publication status and applicability.

For regulations, security standards and vendor/API behavior, prefer current primary/official sources. Distinguish stable standards from drafts/previews.

## High-assurance deployment recommendations

Combine SDD-CLI with:

- protected branches and mandatory pull requests;
- CODEOWNERS/reviewer separation where appropriate;
- CI quality gates independent of local developer machines;
- secret scanning;
- SAST/dependency/container/IaC security tooling as appropriate;
- least-privilege credentials and isolated environments;
- signed commits/tags/artifacts when required;
- controlled release/deployment permissions;
- backup/rollback and incident response controls;
- project-specific security verification requirements (for web applications, OWASP ASVS can be a useful source when applicable).

NIST SP 800-218 SSDF is a useful general reference for integrating secure-development practices throughout the SDLC instead of treating security as a final-stage test.

## Adapter-specific trust

### Codex

Project-local hooks are subject to Codex's own trust/review workflow. Review changed hooks with `/hooks` before relying on them.

### Claude Code

Claude hooks run commands configured in project settings. Treat repository hook configuration as executable code and review it before trust. Windows can expose a `PowerShell` tool distinct from `Bash`; the SDD adapter matches both.

### OpenCode

The OpenCode adapter installs a local plugin that executes the `sdd` CLI. Review local plugin code/configuration and pin/validate the OpenCode version used by CI/team environments when hook compatibility is critical.

## Reporting security issues

Do not publish secrets, access tokens or private repository material in public reports. Provide a minimal reproduction through the repository's private security-reporting channel when available.
