"""Generate REPOSITORY_AUDIT.md, executive-summary.md, findings.json, and optional PDF."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from scripts.common import PIPELINE_STAGES, load_json_file, utc_now_iso, write_json_file
from scripts.score_calculator import CATEGORY_WEIGHTS, consolidate_analysis

DEFAULT_OUTPUT_DIR = Path("output") / "reports"
SCHEMA_VERSION = "1.0.0"


def _format_score(score: float | None) -> str:
    return f"{score:.1f}/100" if isinstance(score, (int, float)) else "Unavailable"


def _render_findings_list(findings: list[dict[str, Any]], empty_msg: str) -> str:
    if not findings:
        return f"_{empty_msg}_\n"
    lines: list[str] = []
    for f in findings:
        loc = f"`{f['file']}`" + (f":{f['line']}" if f.get("line") else "")
        confirmed_tag = "Confirmed" if f.get("is_confirmed") else "Potential / Review"
        lines.append(
            f"#### [{f['id']}] {f['title']} (`{f['severity'].upper()}` · {confirmed_tag} · Confidence: `{f['confidence']}`)\n"
        )
        lines.append(f"- **Location:** {loc}")
        lines.append(f"- **Description:** {f['description']}")
        if f.get("evidence"):
            lines.append(f"- **Evidence:** `{f['evidence']}`")
        if f.get("impact"):
            lines.append(f"- **Impact:** {f['impact']}")
        lines.append(f"- **Recommendation:** {f['recommendation']}\n")
    return "\n".join(lines)


def _render_category_section(
    title: str,
    skill_key: str,
    skill_results: dict[str, dict[str, Any]],
    scoring: dict[str, Any],
    findings: list[dict[str, Any]],
    extra_metrics_fn=None,
) -> str:
    cat_score = scoring["categories"].get(skill_key, {})
    result = skill_results.get(skill_key, {})
    status = result.get("status", "not_run")
    summary = result.get("summary") or "No summary recorded."
    rationale = cat_score.get("rationale") or "No rationale provided."

    out = [
        f"## {title}",
        "",
        f"- **Status:** `{status}`",
        f"- **Category Score:** `{_format_score(cat_score.get('score'))}` (Nominal weight: {cat_score.get('weight', 0)}%, Effective weight: {cat_score.get('effective_weight', 0)}%)",
        f"- **Score Rationale:** {rationale}",
        f"- **Summary:** {summary}",
        "",
    ]

    if extra_metrics_fn is not None:
        extra = extra_metrics_fn(result.get("metrics", {}))
        if extra:
            out.append(extra)
            out.append("")

    cat_findings = [f for f in findings if f["skill"] == skill_key]
    out.append(_render_findings_list(cat_findings, f"No findings reported for {title.lower()}."))
    return "\n".join(out)


def render_markdown_audit(audit: dict[str, Any]) -> str:
    """Render the full 13-section technical REPOSITORY_AUDIT.md document."""
    repo = audit["repository"]
    stack = audit["stack"]
    scoring = audit["scoring"]
    findings = audit["findings"]
    skill_results = audit["category_results"]
    sev_counts = audit["severity_counts"]
    action_plan = audit["action_plan"]
    limitations = audit["limitations"]
    progress = audit["execution_progress"]

    overall_str = _format_score(scoring["overall_score"])
    score_rows = []
    for key in CATEGORY_WEIGHTS:
        cat = scoring["categories"][key]
        score_rows.append(
            f"| {cat['label']} | {cat['weight']}% | {cat['effective_weight']}% | `{_format_score(cat['score'])}` | `{cat['status']}` |"
        )

    critical_high = [f for f in findings if f["severity"] in {"critical", "high"}]
    crit_table = (
        "| ID | Severity | Skill | Location | Title | Confirmed |\n"
        "| :--- | :--- | :--- | :--- | :--- | :--- |\n"
        + "\n".join(
            f"| `{f['id']}` | **{f['severity'].upper()}** | `{f['skill']}` | `{f['file']}`{':' + str(f['line']) if f.get('line') else ''} | {f['title']} | {'Yes' if f.get('is_confirmed') else 'No'} |"
            for f in critical_high
        )
        if critical_high
        else "_No critical or high severity findings identified._"
    )

    plan_rows = (
        "| Priority | Category | Action | Finding IDs | Key Items |\n"
        "| :--- | :--- | :--- | :--- | :--- |\n"
        + "\n".join(
            f"| **{item['priority']}** | {item['category']} | {item['title']} | {', '.join(f'`{fid}`' for fid in item['finding_ids'])} | {item['rationale']} |"
            for item in action_plan
        )
        if action_plan
        else "_No remediation actions required._"
    )

    progress_rows = "\n".join(
        f"| `{p['stage']}` | `{p['status']}` | {p.get('detail') or '-'} |"
        for p in progress
    )

    languages_str = ", ".join(f"{lang} ({cnt} files)" for lang, cnt in (stack.get("languages") or {}).items()) or "None detected"
    frameworks_str = ", ".join(stack.get("frameworks") or []) or "None detected"
    manifests_str = ", ".join(f"`{m}`" for m in (stack.get("manifests") or [])) or "None detected"
    build_tools_str = ", ".join(stack.get("build_tools") or []) or "None detected"
    test_tools_str = ", ".join(stack.get("test_tools") or []) or "None detected"
    linters_str = ", ".join(stack.get("linters") or []) or "None detected"
    ci_str = ", ".join(f"`{c}`" for c in (stack.get("ci_configs") or [])) or "None detected"

    def _arch_extra(metrics: dict[str, Any]) -> str:
        parts = []
        if metrics.get("components"):
            parts.append("**Observed Components:** " + ", ".join(str(c) for c in metrics["components"]))
        if metrics.get("strengths"):
            parts.append("**Architectural Strengths:** " + "; ".join(str(s) for s in metrics["strengths"]))
        if metrics.get("weaknesses"):
            parts.append("**Architectural Weaknesses:** " + "; ".join(str(w) for w in metrics["weaknesses"]))
        return "\n".join(f"- {p}" for p in parts)

    def _test_extra(metrics: dict[str, Any]) -> str:
        parts = []
        if "testing_framework" in metrics:
            parts.append(f"**Detected Frameworks:** {metrics['testing_framework']}")
        if "test_file_count" in metrics:
            parts.append(f"**Test File Count:** {metrics['test_file_count']}")
        if "execution_summary" in metrics:
            parts.append(f"**Execution Summary:** {metrics['execution_summary']}")
        if "coverage_evidence" in metrics:
            parts.append(f"**Coverage Evidence:** {metrics['coverage_evidence']}")
        return "\n".join(f"- {p}" for p in parts)

    def _doc_extra(metrics: dict[str, Any]) -> str:
        parts = []
        if metrics.get("present_docs"):
            parts.append("**Present Documentation:** " + ", ".join(f"`{d}`" for d in metrics["present_docs"]))
        if metrics.get("missing_docs"):
            parts.append("**Missing Recommended Docs:** " + ", ".join(str(d) for d in metrics["missing_docs"]))
        if metrics.get("onboarding_readiness"):
            parts.append(f"**Onboarding Readiness:** {metrics['onboarding_readiness']}")
        return "\n".join(f"- {p}" for p in parts)

    recommendations = []
    for f in findings:
        if f["severity"] in {"critical", "high", "medium"}:
            recommendations.append(
                f"- **[{f['id']}] ({f['severity'].upper()}) {f['title']}:** {f['recommendation']}"
            )
    rec_block = "\n".join(recommendations) if recommendations else "_No medium-or-higher recommendations._"

    lim_block = "\n".join(f"- {lim}" for lim in limitations) if limitations else "- None recorded."

    sections = [
        f"# Repository Quality Audit: {repo['owner']}/{repo['name']}",
        "",
        f"> **Repository URL:** {repo['url']}  ",
        f"> **Branch / Commit:** `{repo['branch']}` @ `{repo['commit_sha']}`  ",
        f"> **Analysis Date:** `{repo['analyzed_at']}`  ",
        f"> **Overall Health Score:** **{overall_str}** ({scoring['rating']})",
        "",
        "---",
        "",
        "## 1. Executive Summary",
        "",
        f"This automated multi-skill audit evaluated `{repo['owner']}/{repo['name']}` at commit `{repo['commit_sha'][:12]}` "
        f"using read-only static inspection across discovery, code quality, bug detection, defensive security, "
        f"architecture, testing, and documentation.",
        "",
        f"- **Overall Score:** **{overall_str}** — **{scoring['rating']}**",
        f"- **Total Findings:** {len(findings)} "
        f"(Critical: {sev_counts.get('critical', 0)}, High: {sev_counts.get('high', 0)}, "
        f"Medium: {sev_counts.get('medium', 0)}, Low: {sev_counts.get('low', 0)}, "
        f"Informational: {sev_counts.get('informational', 0)})",
        f"- **Scoring Completeness:** {'Complete (all 6 categories assessed)' if scoring['is_complete'] else 'Partial / Renormalized across available categories'}",
        "",
        "### Category Scorecard",
        "",
        "| Category | Nominal Weight | Effective Weight | Score | Status |",
        "| :--- | ---: | ---: | ---: | :--- |",
        *score_rows,
        "",
        f"> **Scoring Methodology:** {scoring['methodology']}",
        "",
        "## 2. Repository Information",
        "",
        "| Attribute | Value |",
        "| :--- | :--- |",
        f"| Repository | `{repo['owner']}/{repo['name']}` |",
        f"| URL | {repo['url']} |",
        f"| Branch | `{repo['branch']}` |",
        f"| Commit SHA | `{repo['commit_sha']}` |",
        f"| Analyzed At | `{repo['analyzed_at']}` |",
        f"| Workspace Size | {repo.get('size_mb', 0)} MB |",
        f"| Source / Repo Files | {repo.get('file_count', 0)} |",
        "",
        "## 3. Technology Stack",
        "",
        f"- **Primary Language:** {stack.get('primary_language', 'Unknown')}",
        f"- **Languages Detected:** {languages_str}",
        f"- **Frameworks:** {frameworks_str}",
        f"- **Dependency Manifests:** {manifests_str}",
        f"- **Build Tools:** {build_tools_str}",
        f"- **Test Tools:** {test_tools_str}",
        f"- **Linters / Formatters:** {linters_str}",
        f"- **CI/CD Workflows:** {ci_str}",
        f"- **Entry Points:** {', '.join(f'`{e}`' for e in (stack.get('entry_points') or [])) or 'None detected'}",
        "",
        _render_category_section(
            "4. Repository Architecture", "architecture-review", skill_results, scoring, findings, _arch_extra
        ),
        _render_category_section(
            "5. Overall Code Quality", "code-quality", skill_results, scoring, findings
        ),
        _render_category_section(
            "6. Potential Bugs", "bug-detection", skill_results, scoring, findings
        ),
        _render_category_section(
            "7. Security Assessment", "security-review", skill_results, scoring, findings
        ),
        _render_category_section(
            "8. Testing Assessment", "test-analysis", skill_results, scoring, findings, _test_extra
        ),
        _render_category_section(
            "9. Documentation Assessment", "documentation-review", skill_results, scoring, findings, _doc_extra
        ),
        "## 10. Critical Findings",
        "",
        crit_table,
        "",
        "## 11. Improvement Recommendations",
        "",
        rec_block,
        "",
        "## 12. Prioritized Action Plan",
        "",
        plan_rows,
        "",
        "## 13. Analysis Limitations",
        "",
        lim_block,
        "",
        "### Pipeline Execution Progress",
        "",
        "| Stage | Status | Detail |",
        "| :--- | :--- | :--- |",
        progress_rows,
        "",
    ]
    return "\n".join(sections)


def render_executive_summary(audit: dict[str, Any]) -> str:
    """Render a concise, management-ready executive-summary.md."""
    repo = audit["repository"]
    stack = audit["stack"]
    scoring = audit["scoring"]
    findings = audit["findings"]
    sev_counts = audit["severity_counts"]
    action_plan = audit["action_plan"]

    overall_str = _format_score(scoring["overall_score"])
    score_lines = "\n".join(
        f"| {scoring['categories'][k]['label']} | {scoring['categories'][k]['weight']}% | `{_format_score(scoring['categories'][k]['score'])}` | `{scoring['categories'][k]['status']}` |"
        for k in CATEGORY_WEIGHTS
    )

    priority_findings = [f for f in findings if f["severity"] in {"critical", "high", "medium"}][:7]
    pf_lines = (
        "\n".join(
            f"- **[{f['severity'].upper()}] {f['title']}** (`{f['id']}` in `{f['file']}`): {f['recommendation']}"
            for f in priority_findings
        )
        if priority_findings
        else "- No critical, high, or medium findings detected."
    )

    plan_lines = (
        "\n".join(
            f"{idx}. **[{item['priority']}] {item['title']}** — {item['rationale']}"
            for idx, item in enumerate(action_plan[:6], start=1)
        )
        if action_plan
        else "1. Maintain current engineering quality gates and test discipline."
    )

    return "\n".join(
        [
            f"# Executive Summary: {repo['owner']}/{repo['name']}",
            "",
            f"**Health Score:** **{overall_str} ({scoring['rating']})** · "
            f"**Stack:** {stack.get('primary_language', 'Unknown')} "
            f"({', '.join(stack.get('frameworks') or ['Standard Library'])}) · "
            f"**Revision:** `{repo['branch']}` @ `{repo['commit_sha'][:12]}` · "
            f"**Date:** `{repo['analyzed_at']}`",
            "",
            "## Scorecard",
            "",
            "| Category | Weight | Score | Status |",
            "| :--- | ---: | ---: | :--- |",
            score_lines,
            "",
            "## Findings Snapshot",
            "",
            f"- **Total Findings:** {len(findings)} "
            f"(Critical: {sev_counts.get('critical', 0)}, High: {sev_counts.get('high', 0)}, "
            f"Medium: {sev_counts.get('medium', 0)}, Low: {sev_counts.get('low', 0)}, "
            f"Informational: {sev_counts.get('informational', 0)})",
            f"- **Completeness:** {'All 6 categories scored.' if scoring['is_complete'] else 'Renormalized across available categories (see REPOSITORY_AUDIT.md limitations).'}",
            "",
            "## Priority Findings",
            "",
            pf_lines,
            "",
            "## Recommended Action Plan",
            "",
            plan_lines,
            "",
            "---",
            "_Full technical evidence and per-file findings are available in `REPOSITORY_AUDIT.md` and `findings.json`._",
            "",
        ]
    )


def export_pdf_from_markdown(md_text: str, pdf_path: Path) -> bool:
    """Optionally export a PDF report if reportlab is installed. Returns True if generated."""
    try:
        from reportlab.lib.pagesizes import LETTER
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer
    except ImportError:
        return False

    doc = SimpleDocTemplate(str(pdf_path), pagesize=LETTER)
    styles = getSampleStyleSheet()
    story = []
    for raw_line in md_text.splitlines():
        line = raw_line.strip()
        if not line:
            story.append(Spacer(1, 6))
            continue
        safe = (
            line.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
        )
        if line.startswith("# "):
            story.append(Paragraph(safe[2:], styles["Title"]))
        elif line.startswith("## "):
            story.append(Paragraph(safe[3:], styles["Heading2"]))
        elif line.startswith("### "):
            story.append(Paragraph(safe[4:], styles["Heading3"]))
        else:
            story.append(Paragraph(safe, styles["BodyText"]))
    doc.build(story)
    return True


def generate_audit_deliverables(
    repo_metadata: dict[str, Any],
    stack_profile: dict[str, Any],
    skill_results: dict[str, dict[str, Any]],
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    execution_progress: list[dict[str, str]] | None = None,
    export_pdf: bool = False,
) -> dict[str, Path]:
    """Consolidate skill outputs and emit REPOSITORY_AUDIT.md, executive-summary.md, and findings.json."""
    consolidated = consolidate_analysis(skill_results)

    if execution_progress is None:
        execution_progress = [
            {
                "stage": stage_id,
                "status": "completed",
                "detail": "",
                "updated_at": utc_now_iso(),
            }
            for stage_id, _ in PIPELINE_STAGES
        ]

    audit_payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": utc_now_iso(),
        "repository": repo_metadata,
        "stack": stack_profile,
        "scoring": consolidated["scoring"],
        "category_results": skill_results,
        "findings": consolidated["findings"],
        "severity_counts": consolidated["severity_counts"],
        "action_plan": consolidated["action_plan"],
        "limitations": consolidated["limitations"],
        "execution_progress": execution_progress,
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    findings_path = output_dir / "findings.json"
    audit_md_path = output_dir / "REPOSITORY_AUDIT.md"
    exec_md_path = output_dir / "executive-summary.md"

    write_json_file(findings_path, audit_payload)

    audit_md = render_markdown_audit(audit_payload)
    exec_md = render_executive_summary(audit_payload)
    audit_md_path.write_text(audit_md, encoding="utf-8")
    exec_md_path.write_text(exec_md, encoding="utf-8")

    outputs: dict[str, Path] = {
        "findings_json": findings_path,
        "repository_audit_md": audit_md_path,
        "executive_summary_md": exec_md_path,
    }

    if export_pdf:
        pdf_path = output_dir / "REPOSITORY_AUDIT.pdf"
        if export_pdf_from_markdown(audit_md, pdf_path):
            outputs["repository_audit_pdf"] = pdf_path

    return outputs


def _load_skills_dir(skills_dir: Path) -> dict[str, dict[str, Any]]:
    results: dict[str, dict[str, Any]] = {}
    for json_file in sorted(skills_dir.glob("*.json")):
        payload = load_json_file(json_file)
        skill_name = payload.get("skill")
        if skill_name:
            results[skill_name] = payload
    return results


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Generate final repository audit deliverables from skill JSON outputs."
    )
    parser.add_argument("--metadata", type=Path, required=True, help="Path to repository metadata JSON")
    parser.add_argument("--stack", type=Path, required=True, help="Path to stack profile JSON")
    parser.add_argument("--skills-dir", type=Path, required=True, help="Directory of skill result JSON files")
    parser.add_argument("--progress", type=Path, default=None, help="Optional pipeline progress JSON file")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR, help="Output report directory")
    parser.add_argument("--pdf", action="store_true", help="Also export PDF if reportlab is installed")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        repo_metadata = load_json_file(args.metadata)
        stack_profile = load_json_file(args.stack)
        skill_results = _load_skills_dir(args.skills_dir)
        progress = load_json_file(args.progress) if args.progress else None
        outputs = generate_audit_deliverables(
            repo_metadata=repo_metadata,
            stack_profile=stack_profile,
            skill_results=skill_results,
            output_dir=args.output_dir,
            execution_progress=progress,
            export_pdf=args.pdf,
        )
    except Exception as exc:
        print(f"[ERROR] Failed to generate report: {exc}", file=sys.stderr)
        return 1

    for label, path in outputs.items():
        print(f"{label}: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
