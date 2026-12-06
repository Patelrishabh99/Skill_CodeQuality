"""Transparent weighted quality scoring, finding deduplication, and action-plan builder."""

from __future__ import annotations

from collections import Counter
from typing import Any

from scripts.common import SEVERITY_ORDER, redact_secrets, validate_skill_result

CATEGORY_WEIGHTS: dict[str, int] = {
    "code-quality": 25,
    "architecture-review": 20,
    "security-review": 20,
    "test-analysis": 15,
    "documentation-review": 10,
    "bug-detection": 10,
}

CATEGORY_DISPLAY_NAMES: dict[str, str] = {
    "code-quality": "Code quality",
    "architecture-review": "Architecture",
    "security-review": "Security",
    "test-analysis": "Testing",
    "documentation-review": "Documentation",
    "bug-detection": "Reliability",
}

MIN_REQUIRED_CATEGORIES = 3


def interpret_score(score: float | None) -> str:
    """Map numeric quality score [0, 100] to human-readable health band."""
    if score is None:
        return "Incomplete"
    if score >= 90:
        return "Excellent"
    if score >= 80:
        return "Good"
    if score >= 70:
        return "Needs improvement"
    if score >= 50:
        return "Poor"
    return "Critical improvement required"


def deduplicate_findings(skill_results: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Collect, redact, deduplicate, and severity-sort findings across all skills."""
    seen: dict[tuple[str, int | None, str], dict[str, Any]] = {}
    ordered: list[dict[str, Any]] = []

    for skill_name, result in skill_results.items():
        for raw_finding in result.get("findings", []):
            file_key = str(raw_finding.get("file", "repository-wide")).replace("\\", "/").strip()
            line_val = raw_finding.get("line")
            title_norm = " ".join(str(raw_finding.get("title", "")).lower().split())
            dedup_key = (file_key, line_val, title_norm)

            sanitized = {
                "id": raw_finding["id"],
                "skill": skill_name,
                "title": redact_secrets(str(raw_finding["title"])),
                "category": raw_finding.get("category") or CATEGORY_DISPLAY_NAMES.get(skill_name, skill_name),
                "severity": raw_finding["severity"],
                "file": file_key,
                "line": line_val,
                "evidence": redact_secrets(str(raw_finding.get("evidence", ""))),
                "description": redact_secrets(str(raw_finding["description"])),
                "impact": redact_secrets(str(raw_finding.get("impact", ""))),
                "recommendation": redact_secrets(str(raw_finding["recommendation"])),
                "confidence": raw_finding["confidence"],
                "is_confirmed": bool(raw_finding.get("is_confirmed", False)),
            }

            existing = seen.get(dedup_key)
            if existing is None:
                seen[dedup_key] = sanitized
                ordered.append(sanitized)
            else:
                # Keep the higher-severity entry and note secondary skill if distinct
                if SEVERITY_ORDER[sanitized["severity"]] < SEVERITY_ORDER[existing["severity"]]:
                    existing["severity"] = sanitized["severity"]
                if not existing["evidence"] and sanitized["evidence"]:
                    existing["evidence"] = sanitized["evidence"]

    ordered.sort(key=lambda f: (SEVERITY_ORDER.get(f["severity"], 99), f["file"], f.get("line") or 0, f["id"]))
    return ordered


def compute_weighted_scoring(skill_results: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Compute weighted overall score without fabricating missing categories."""
    categories: dict[str, dict[str, Any]] = {}
    available_weight_sum = 0

    for skill_key, weight in CATEGORY_WEIGHTS.items():
        result = skill_results.get(skill_key)
        if not result:
            categories[skill_key] = {
                "label": CATEGORY_DISPLAY_NAMES[skill_key],
                "weight": weight,
                "effective_weight": 0.0,
                "score": None,
                "status": "not_run",
                "rationale": "Category skill was not executed.",
            }
            continue

        status = result.get("status", "failed")
        score = result.get("score")
        rationale = str(result.get("score_rationale") or result.get("summary") or "")

        is_usable = status in {"completed", "partial"} and isinstance(score, (int, float)) and not isinstance(score, bool)
        if is_usable:
            available_weight_sum += weight
            categories[skill_key] = {
                "label": CATEGORY_DISPLAY_NAMES[skill_key],
                "weight": weight,
                "effective_weight": float(weight),
                "score": round(float(score), 1),
                "status": status,
                "rationale": rationale,
            }
        else:
            categories[skill_key] = {
                "label": CATEGORY_DISPLAY_NAMES[skill_key],
                "weight": weight,
                "effective_weight": 0.0,
                "score": None,
                "status": status,
                "rationale": rationale or f"Category unavailable (status={status}).",
            }

    scored_count = sum(1 for c in categories.values() if c["score"] is not None)
    total_count = len(CATEGORY_WEIGHTS)
    is_complete = scored_count == total_count
    renormalized = 0 < scored_count < total_count

    if scored_count < MIN_REQUIRED_CATEGORIES or available_weight_sum == 0:
        overall_score = None
    else:
        weighted_sum = 0.0
        for cat in categories.values():
            if cat["score"] is not None:
                eff_w = (cat["weight"] / available_weight_sum) * 100.0
                cat["effective_weight"] = round(eff_w, 2)
                weighted_sum += eff_w * cat["score"]
        overall_score = round(weighted_sum / 100.0, 1)

    methodology = (
        "Weighted average across 6 categories: Code quality (25%), Architecture (20%), "
        "Security (20%), Testing (15%), Documentation (10%), Reliability (10%). "
    )
    if overall_score is None:
        methodology += f"Overall score marked Incomplete because fewer than {MIN_REQUIRED_CATEGORIES} categories had evidence-backed scores."
    elif renormalized:
        methodology += "Weights were explicitly renormalized across available categories due to missing/unavailable assessments."
    else:
        methodology += "All 6 categories scored with full nominal weights."

    return {
        "overall_score": overall_score,
        "rating": interpret_score(overall_score),
        "is_complete": is_complete,
        "renormalized": renormalized,
        "methodology": methodology,
        "categories": categories,
    }


def build_action_plan(findings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Group findings into a prioritized P0-P3 remediation roadmap."""
    severity_to_priority = {
        "critical": "P0",
        "high": "P1",
        "medium": "P2",
        "low": "P3",
        "informational": "P3",
    }
    plan: list[dict[str, Any]] = []
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}

    for finding in findings:
        if finding["severity"] == "informational":
            continue
        prio = severity_to_priority.get(finding["severity"], "P3")
        key = (prio, finding["category"])
        grouped.setdefault(key, []).append(finding)

    for (prio, category), items in sorted(grouped.items(), key=lambda kv: (kv[0][0], kv[0][1])):
        top_titles = "; ".join(dict.fromkeys(i["title"] for i in items[:3]))
        plan.append(
            {
                "priority": prio,
                "title": f"Address {category.lower()} issues ({len(items)} finding{'s' if len(items) != 1 else ''})",
                "category": category,
                "rationale": f"Key items: {top_titles}",
                "finding_ids": [i["id"] for i in items],
            }
        )
    return plan


def consolidate_analysis(skill_results: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Validate all skill payloads and produce consolidated findings, scores, limitations, and action plan."""
    validation_errors: dict[str, list[str]] = {}
    for skill_name, payload in skill_results.items():
        errs = validate_skill_result(payload)
        if errs:
            validation_errors[skill_name] = errs
    if validation_errors:
        raise ValueError(f"Invalid skill result payloads: {validation_errors}")

    findings = deduplicate_findings(skill_results)
    scoring = compute_weighted_scoring(skill_results)
    action_plan = build_action_plan(findings)

    severity_counts = Counter(f["severity"] for f in findings)
    limitations: list[str] = []
    for skill_name, payload in skill_results.items():
        for lim in payload.get("limitations", []):
            limitations.append(f"[{skill_name}] {lim}")

    return {
        "scoring": scoring,
        "findings": findings,
        "severity_counts": {sev: severity_counts.get(sev, 0) for sev in SEVERITY_ORDER},
        "action_plan": action_plan,
        "limitations": limitations,
    }
