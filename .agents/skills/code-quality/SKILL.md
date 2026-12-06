---
name: code-quality
description: >-
  Reviews source code for maintainability, readability, cyclomatic complexity,
  duplication, naming conventions, error handling, separation of concerns, and
  adherence to project coding standards. Use during repository quality audits.
---

# Code Quality Analysis Skill

## Objective

Evaluate source code maintainability, clarity, modularity, and engineering discipline across representative modules in the repository.

## Review Criteria

1. **Readability & Clarity**: Clear control flow, concise functions, meaningful comments explaining *why*.
2. **Naming Conventions**: Consistent naming aligned with the language ecosystem and repository style.
3. **Complexity**: Deeply nested conditionals, oversized functions/classes, excessive parameters.
4. **Duplication**: Repeated business logic or boilerplate that should be extracted into shared helpers.
5. **Separation of Concerns**: Mixing I/O, transport, business rules, and persistence in one unit.
6. **Error Handling**: Swallowed exceptions, overly broad `except`/`catch` blocks, missing error context.
7. **Code Organization & Typing**: Cohesive module layout, type annotations/interfaces where supported.
8. **Configuration & Linting**: Presence and enforcement of linters/formatters (`ruff`, `flake8`, `eslint`, `prettier`, `golangci-lint`).

## Analysis Process

1. Use the `repo-discovery` output to locate core source files and configured linters/formatters.
2. Inspect representative core modules, service layers, utilities, and entry points.
3. Record exact file paths, line numbers, and brief evidence snippets for every issue.
4. Run safe, read-only local lint checks only when explicitly configured and safe, or inspect static config if execution is skipped.
5. Assign an evidence-backed `score` (`0-100`) and `score_rationale`. Set `score: null` if source files could not be inspected.

## Rules

- Do not modify repository files.
- Reference only file paths, symbols, and line numbers directly observed.
- Prefix finding IDs with `CQ-` (e.g., `CQ-001`).

## Output Contract

Return JSON conforming to [analysis-result.schema.json](../../../schemas/analysis-result.schema.json) with:

- `skill`: `"code-quality"`
- `status`: `"completed"` | `"partial"` | `"failed"` | `"not_applicable"`
- `score`: `0-100` or `null`
- `score_rationale`: Evidence justifying the score
- `findings`: Array of findings (`CQ-001`, `CQ-002`, ...) with `severity` (`critical`, `high`, `medium`, `low`, `informational`), `file`, `line`, `evidence`, `description`, `impact`, `recommendation`, `confidence`
- `limitations`: Unreviewed directories, truncated large files, or skipped linters
- `tools_executed`: Record of inspected configs or read-only linters run
