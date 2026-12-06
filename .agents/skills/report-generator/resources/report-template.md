# Repository Quality Audit Report Template

> **Repository:** `{{repository_name}}` (`{{repository_url}}`)  
> **Branch / Commit:** `{{branch}}` @ `{{commit_sha}}`  
> **Analysis Date:** `{{analyzed_at}}`  
> **Overall Health Score:** `{{overall_score}}` (`{{rating}}`)

---

## 1. Executive Summary
- High-level health verdict, overall score, key strengths, top risks, and completeness disclosure.

## 2. Repository Information
- Owner, name, URL, branch, commit SHA, repository size, file count, analysis timestamp.

## 3. Technology Stack
- Primary/secondary languages, frameworks, dependency manifests, build/test tools, CI/CD workflows.

## 4. Repository Architecture
- Major components, dependency flow, architectural strengths, weaknesses, and structural findings.

## 5. Overall Code Quality
- Maintainability assessment, score rationale, and `CQ-*` findings.

## 6. Potential Bugs & Reliability
- Confirmed defects vs. potential risks, score rationale, and `BG-*` findings.

## 7. Security Assessment
- Defensive security posture, score rationale, and redacted `SEC-*` findings.

## 8. Testing Assessment
- Test framework, observed execution results, coverage evidence (if any), and `TA-*` findings.

## 9. Documentation Assessment
- Onboarding readiness, setup accuracy, missing docs, and `DOC-*` findings.

## 10. Critical & High-Priority Findings
- Consolidated table of `critical` and `high` severity issues with file locations, confidence, and impact.

## 11. Improvement Recommendations
- Grouped actionable engineering recommendations derived directly from findings.

## 12. Prioritized Action Plan
- `P0` (Immediate) → `P1` (Short-term) → `P2` (Medium-term) → `P3` (Backlog) roadmap linked to finding IDs.

## 13. Analysis Limitations & Execution Log
- Explicit disclosure of skipped/failed tools, unavailable categories, score renormalization, and stage execution status.
