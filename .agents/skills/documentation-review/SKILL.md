---
name: documentation-review
description: >-
  Evaluates README clarity, installation and setup steps, environment variable
  documentation, API references, architecture notes, contribution guides, and
  inline code documentation. Use during repository audits.
---

# Documentation Review Skill

## Objective

Assess whether developers and users can accurately understand, configure, run, and contribute to the repository using its existing documentation.

## Review Areas

1. **README Quality**: Clear project purpose, capabilities, prerequisites, and quickstart.
2. **Setup & Installation Accuracy**: Commands, runtime versions, and paths match actual manifest/config files.
3. **Environment & Configuration**: Required env vars, config schemas, and safe example files (`.env.example`).
4. **API & Usage Documentation**: Public interfaces, CLI flags, endpoints, and examples.
5. **Architecture & Developer Guides**: Design overview, `CONTRIBUTING.md`, troubleshooting notes.
6. **Code Comments & Docstrings**: Public module/function documentation and explanation of non-obvious logic.

## Instructions

1. Cross-check `README.md`, `docs/`, `CONTRIBUTING.md`, and `.env.example` against actual manifests (`package.json`, `pyproject.toml`, `Dockerfile`, CI workflows).
2. Flag broken commands, outdated filenames, or undocumented required environment variables.
3. Evaluate documentation proportionally to project type (do not penalize a small library for lacking enterprise runbooks).
4. Prefix finding IDs with `DOC-` (e.g., `DOC-001`).

## Output Contract

Return JSON conforming to [analysis-result.schema.json](../../../schemas/analysis-result.schema.json) with:

- `skill`: `"documentation-review"`
- `status`: `"completed"` | `"partial"` | `"failed"` | `"not_applicable"`
- `score`: `0-100` documentation score or `null`
- `score_rationale`: Evidence justifying the score
- `findings`: Documentation gaps/inconsistencies (`DOC-001`, ...) with `severity`, `file`, `line`, `evidence`, `description`, `impact`, `recommendation`, `confidence`
- `metrics`: Include `present_docs`, `missing_docs`, `onboarding_readiness`
- `limitations`: External wikis or hosted docs not stored in the repository
- `tools_executed`: Files inspected
