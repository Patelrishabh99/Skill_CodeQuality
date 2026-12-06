---
name: security-review
description: >-
  Performs defensive static security reviews for hardcoded secrets, injection
  risks, authentication and authorization flaws, unsafe file operations,
  insecure defaults, and dependency vulnerabilities. Use during repository audits.
---

# Security Review Skill

## Objective

Identify security weaknesses and unsafe configuration patterns using strictly defensive static analysis.

## Review Areas

1. **Secrets & Credentials**: Hardcoded API keys, tokens, passwords, private keys, or committed `.env` files.
2. **Authentication & Authorization**: Missing auth middleware, broken object-level checks, weak token validation.
3. **Input Validation & Injection**: SQL injection, command injection (`shell=True`, `eval`, `exec`), XSS, template injection, SSRF.
4. **File & Path Safety**: Path traversal, unvalidated archive extraction, unsafe temp file creation.
5. **Cryptography & Transport**: Weak hashes (MD5/SHA1 for passwords), disabled TLS verification (`verify=False`), predictable randomness.
6. **Configuration & Exposure**: Debug mode enabled in prod config, permissive CORS (`*` with credentials), stack trace leaks.
7. **Dependency Risk**: Known vulnerable lockfile/manifest patterns or unpinned risky dependencies.

## Safety & Redaction Rules

- Perform **strictly defensive static analysis**. Do not run exploits or probe external targets.
- Never send repository code or secrets to external services.
- **Always redact** secret values in `evidence` and `description` (e.g., `API_KEY="sk-***REDACTED***"`).
- Distinguish confirmed vulnerabilities (`is_confirmed: true`) from defense-in-depth concerns (`is_confirmed: false`).
- Prefix finding IDs with `SEC-` (e.g., `SEC-001`).

## Output Contract

Return JSON conforming to [analysis-result.schema.json](../../../schemas/analysis-result.schema.json) with:

- `skill`: `"security-review"`
- `status`: `"completed"` | `"partial"` | `"failed"` | `"not_applicable"`
- `score`: `0-100` security score or `null`
- `score_rationale`: Evidence justifying the score
- `findings`: Array of findings (`SEC-001`, ...) with `category` (e.g., `"Injection"`, `"Secrets"`, `"Auth"`, `"Configuration"`), redacted `evidence`, `severity`, `confidence`, `impact`, `recommendation`
- `limitations`: Checks requiring live runtime or external vulnerability database access
- `tools_executed`: Static checks or audit commands executed
