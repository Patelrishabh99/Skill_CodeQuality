---
name: report-generator
description: >-
  Consolidates repository discovery, code quality, bug detection, security,
  architecture, test analysis, and documentation findings into scored,
  evidence-backed audit deliverables (REPOSITORY_AUDIT.md, findings.json, and
  executive-summary.md). Use at the end of a repository audit.
---

# Report Generator Skill

## Objective

Transform validated skill outputs into executive-ready and engineering-ready repository audit artifacts with transparent, reproducible scoring.

## Inputs

- Repository metadata JSON from [clone_repo.py](../../../scripts/clone_repo.py)
- Stack detection JSON from [detect_stack.py](../../../scripts/detect_stack.py)
- Skill result JSON files conforming to [analysis-result.schema.json](../../../schemas/analysis-result.schema.json)
- Report layout reference: [report-template.md](./resources/report-template.md)

## Scoring Methodology

Calculate the overall score using [score_calculator.py](../../../scripts/score_calculator.py):

- Code Quality (`code-quality`): **25%**
- Architecture (`architecture-review`): **20%**
- Security (`security-review`): **20%**
- Testing (`test-analysis`): **15%**
- Documentation (`documentation-review`): **10%**
- Reliability (`bug-detection`): **10%**

Rules:

- Never assign `100` or `0` to a missing/failed category.
- If some categories have `score: null`, renormalize weights across assessed categories and explicitly disclose `renormalized: true` and `is_complete: false`.
- If fewer than 3 scored categories are available, mark the overall score as `null` (`Incomplete`).

## Required Deliverables

Run [generate_report.py](../../../scripts/generate_report.py) to emit:

1. `output/reports/REPOSITORY_AUDIT.md` — Full 13-section engineering audit matching [report-template.md](./resources/report-template.md)
2. `output/reports/findings.json` — Machine-readable payload matching [consolidated-audit.schema.json](../../../schemas/consolidated-audit.schema.json)
3. `output/reports/executive-summary.md` — Management-ready 1-page summary

Optionally pass `--pdf` if `reportlab` is installed to also export `output/reports/REPOSITORY_AUDIT.pdf`.

## Quality Rules

- Never invent findings, line numbers, or test coverage percentages.
- Never present unconfirmed risks (`is_confirmed: false`) as confirmed bugs.
- Every critical/high finding must cite file path and observed evidence.
- Include analysis date, branch, and commit SHA in all reports.
