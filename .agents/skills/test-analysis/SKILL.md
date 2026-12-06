---
name: test-analysis
description: >-
  Evaluates automated test suites, test pyramid balance, assertion quality,
  edge-case and error-path coverage, mocking hygiene, and test execution
  results. Use during repository quality audits.
---

# Test Analysis Skill

## Objective

Assess how thoroughly and reliably automated tests verify the repository's behavior and prevent regressions.

## Review Areas

1. **Test Inventory & Types**: Presence of unit, integration, contract, and end-to-end tests.
2. **Test Organization & Naming**: Mirroring source structure, clear fixture usage, isolated test state.
3. **Assertion Quality**: Meaningful behavior assertions vs. shallow smoke checks or tautologies.
4. **Edge Cases & Error Paths**: Boundary inputs, failure modes, invalid data, concurrency/timeouts.
5. **Mocking & Determinism**: Over-mocking that hides real bugs, flaky time/network/order dependencies.
6. **Coverage & Execution Evidence**: Actual test command results and coverage reports if present.

## Instructions

1. Inspect test directories, test configuration (`pytest.ini`, `jest.config.*`, `vitest.config.*`, `go.mod`), and CI test steps.
2. Run safe, documented test commands only if dependencies are already present and execution is safe/sandboxed; otherwise record why tests were not executed (`status: "skipped"` or `"not_available"` in `tools_executed`).
3. **Never invent coverage percentages or test pass counts.** Report only directly observed results.
4. Distinguish between missing test files for critical modules and untestable/untested error branches.
5. Prefix finding IDs with `TA-` (e.g., `TA-001`).

## Output Contract

Return JSON conforming to [analysis-result.schema.json](../../../schemas/analysis-result.schema.json) with:

- `skill`: `"test-analysis"`
- `status`: `"completed"` | `"partial"` | `"failed"` | `"not_applicable"`
- `score`: `0-100` testing score or `null`
- `score_rationale`: Evidence justifying the score
- `findings`: Testing gaps (`TA-001`, ...) with `severity`, `file`, `line`, `evidence`, `description`, `impact`, `recommendation`, `confidence`
- `metrics`: Include `testing_framework`, `test_file_count`, `test_types`, `execution_summary`, and `coverage_evidence`
- `limitations`: Uninstalled test dependencies, missing external services, or skipped integration suites
- `tools_executed`: Test commands attempted and their exact outcomes
