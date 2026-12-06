---
name: architecture-review
description: >-
  Evaluates software architecture, module boundaries, dependency direction,
  coupling, cohesion, scalability constraints, configuration management, and
  design consistency. Use during repository quality audits.
---

# Architecture Review Skill

## Objective

Assess the structural design of the repository—how components interact, where responsibilities live, and how well the design supports change and scale.

## Review Areas

1. **Module Boundaries & Layering**: Clear separation between transport/UI, domain logic, and persistence/infrastructure.
2. **Dependency Direction & Coupling**: Circular imports, god modules, cross-layer reach-ins, tight framework coupling.
3. **Cohesion & Reusability**: Logical grouping of domain capabilities vs. fragmented or bloated utility modules.
4. **Configuration & State Management**: Centralized vs. scattered env/config reads; global mutable state.
5. **Scalability & Extensibility**: Bottlenecks, synchronous blocking I/O in hot paths, plugin/extension boundaries.
6. **Design Consistency**: Uniform patterns across services, endpoints, or packages.

## Instructions

1. Derive the component map directly from inspected directories, imports, and entry points.
2. Evaluate the repository against its actual domain and scale (do not force microservices or Enterprise Java patterns onto a small CLI).
3. Explain architectural trade-offs objectively rather than treating intentional simplicity as a defect.
4. Prefix finding IDs with `AR-` (e.g., `AR-001`).

## Output Contract

Return JSON conforming to [analysis-result.schema.json](../../../schemas/analysis-result.schema.json) with:

- `skill`: `"architecture-review"`
- `status`: `"completed"` | `"partial"` | `"failed"` | `"not_applicable"`
- `score`: `0-100` architecture score or `null`
- `score_rationale`: Evidence justifying the score
- `findings`: Structural findings (`AR-001`, ...) with `severity`, `file`, `line`, `evidence`, `description`, `impact`, `recommendation`, `confidence`
- `metrics`: Include `components`, `dependency_observations`, `strengths`, and `weaknesses`
- `limitations`: Runtime topology or deployment configs outside the repository
- `tools_executed`: Inspection steps or dependency analyzers run
