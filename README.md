# Code Quality & Analysis — Intelligent Repository Auditor

A multi-skill, read-only repository auditing system built for **Google Antigravity IDE** using modular `.agents/skills/` (`SKILL.md`), standardized JSON contracts, deterministic Python repository ingestion/scoring scripts, and executive-ready reporting.

## Architecture Overview

```text
GitHub Repository URL
        │
        ▼
[Layer A: Ingestion & Discovery]
  ├── scripts/clone_repo.py        (HTTPS GitHub validation, hook-safe shallow clone, size & timeout limits)
  └── scripts/detect_stack.py      (Language, framework, manifest, CI/CD, and test tooling detection)
        │
        ▼
[Layer B: Custom Antigravity Skills (.agents/skills/)]
  ├── quality-orchestrator         (Coordinates 6 phases & 9 live progress stages)
  ├── repo-discovery               (Structural repository profile)
  ├── code-quality                 (Maintainability, complexity, conventions)
  ├── bug-detection                (Logic errors, boundary & exception handling)
  ├── security-review              (Defensive static security & secret redaction)
  ├── architecture-review          (Module boundaries, coupling, scalability)
  ├── test-analysis                (Test inventory, execution evidence, gaps)
  └── documentation-review         (README, setup accuracy, onboarding readiness)
        │
        ▼
[Layer C: Consolidation, Scoring & Reporting]
  ├── scripts/score_calculator.py  (Weighted 0–100 scoring with renormalization & deduplication)
  └── scripts/generate_report.py   (REPOSITORY_AUDIT.md, executive-summary.md, findings.json, optional PDF)
```

## Project Structure

- `.agents/skills/` — Nine focused Antigravity workspace skills (`SKILL.md` + report template)
- `schemas/` — JSON Schemas for per-skill results (`analysis-result.schema.json`) and consolidated output (`consolidated-audit.schema.json`)
- `scripts/` — Deterministic Python CLI tools for safe cloning, stack detection, scoring, reporting, and pipeline orchestration
- `input/repositories/` — Isolated workspace for cloned repositories (gitignored)
- `output/reports/` — Generated audit reports and machine-readable JSON (gitignored)
- `tests/` — Automated pytest suite covering URL validation, cloning, stack detection, scoring, reporting, and skill contract validation

## Quick Start

### 1. Use Inside Antigravity IDE (Recommended for Team Demo)

Open this workspace in Antigravity IDE and ask:

> *"Run a full code quality audit on `https://github.com/expressjs/express` using `quality-orchestrator`."*

Antigravity automatically discovers `.agents/skills/quality-orchestrator/SKILL.md` and coordinates the specialist skills to inspect the cloned codebase and generate the final reports.

### 2. Run the Deterministic CLI Pipeline

Audit a public GitHub repository directly from the terminal:

```bash
python -m scripts.run_audit_pipeline https://github.com/expressjs/express --overwrite
```

Or audit an already-cloned local repository (including Antigravity-produced skill JSONs if available):

```bash
python -m scripts.run_audit_pipeline --local-repo input/repositories/expressjs__express
```

### 3. Individual Script Usage

```bash
# Validate & clone safely
python -m scripts.clone_repo https://github.com/expressjs/express --json

# Detect stack & tooling
python -m scripts.detect_stack input/repositories/expressjs__express --json

# Generate final reports from skill JSONs
python -m scripts.generate_report \
  --metadata output/reports/intermediate/metadata.json \
  --stack output/reports/intermediate/stack.json \
  --skills-dir output/reports/intermediate/skills
```

## Scoring Methodology

| Category | Weight | Skill |
| :--- | ---: | :--- |
| Code quality | 25% | `code-quality` |
| Architecture | 20% | `architecture-review` |
| Security | 20% | `security-review` |
| Testing | 15% | `test-analysis` |
| Documentation | 10% | `documentation-review` |
| Reliability | 10% | `bug-detection` |

- **90–100:** Excellent
- **80–89:** Good
- **70–79:** Needs improvement
- **50–69:** Poor
- **Below 50:** Critical improvement required

Missing or failed categories are never silently assigned `100` or `0`; weights are explicitly renormalized across available categories (or marked `Incomplete` if fewer than 3 categories are scored).

## Running Tests

```bash
python -m pytest -v
```
