---
name: bug-detection
description: >-
  Inspects source code for potential logical defects, null or undefined handling
  errors, boundary conditions, resource leaks, concurrency hazards, and flawed
  error recovery. Use during repository quality and reliability audits.
---

# Bug Detection Skill

## Objective

Identify concrete defects and high-likelihood reliability risks in the codebase with verifiable call-path evidence.

## Review Areas

1. **Null / Undefined / None Handling**: Unchecked optional values or missing dictionary keys.
2. **Conditional & Boolean Logic**: Inverted conditions, unreachable branches, operator precedence bugs.
3. **Boundary & Off-by-One Conditions**: Empty collections, zero/negative values, pagination or slice limits.
4. **Data Transformation & Serialization**: Lossy type coercion, timezone/encoding mismatches, schema drift.
5. **Resource Management**: Unclosed file handles, sockets, database connections, or temp files.
6. **Exception Handling**: Silent failures, partial state mutations on error, improper retry loops.
7. **Async & Concurrency Issues**: Unawaited promises/coroutines, shared mutable state, race conditions, blocking calls in event loops.
8. **Input Validation & State Management**: Missing bounds checks or stale cached state.

## Instructions

1. Trace critical execution paths (request handlers, CLI commands, parsers, state transitions).
2. Verify assumptions against callers and callees before flagging a defect.
3. Clearly set `is_confirmed`: `true` only when the bug is directly demonstrated by code logic; set `false` for conditional or context-dependent risks.
4. Never report speculative guesses as confirmed bugs.
5. Never modify source files during inspection.
6. Prefix finding IDs with `BG-` (e.g., `BG-001`).

## Output Contract

Return JSON conforming to [analysis-result.schema.json](../../../schemas/analysis-result.schema.json) with:

- `skill`: `"bug-detection"`
- `status`: `"completed"` | `"partial"` | `"failed"` | `"not_applicable"`
- `score`: `0-100` reliability score or `null`
- `score_rationale`: Evidence-backed justification for the reliability score
- `findings`: Array of findings (`BG-001`, ...) including `is_confirmed`, `confidence`, `severity`, `file`, `line`, `evidence`, `description`, `impact`, `recommendation`
- `limitations`: Dynamic paths or runtime behaviors not verifiable statically
- `tools_executed`: Static inspection or typecheck tools executed
