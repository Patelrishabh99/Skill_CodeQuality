"""Tests for weighted quality scoring, renormalization, deduplication, and redaction."""

from __future__ import annotations

import pytest

from scripts.common import redact_secrets
from scripts.score_calculator import consolidate_analysis


def _make_skill(
    skill: str,
    score: float | None = 80.0,
    status: str = "completed",
    findings: list | None = None,
    limitations: list | None = None,
) -> dict:
    return {
        "skill": skill,
        "status": status,
        "summary": f"Summary for {skill}",
        "score": score,
        "score_rationale": f"Evidence for {skill}",
        "findings": findings or [],
        "limitations": limitations or [],
        "metrics": {},
        "tools_executed": [{"tool": "unit_check", "status": "passed"}],
    }


def test_full_weighted_scoring() -> None:
    skills = {
        "code-quality": _make_skill("code-quality", 80),        # 25% -> 20
        "architecture-review": _make_skill("architecture-review", 90),  # 20% -> 18
        "security-review": _make_skill("security-review", 100),  # 20% -> 20
        "test-analysis": _make_skill("test-analysis", 60),       # 15% -> 9
        "documentation-review": _make_skill("documentation-review", 70),  # 10% -> 7
        "bug-detection": _make_skill("bug-detection", 80),       # 10% -> 8
    }
    consolidated = consolidate_analysis(skills)
    scoring = consolidated["scoring"]
    assert scoring["is_complete"] is True
    assert scoring["renormalized"] is False
    assert scoring["overall_score"] == 82.0
    assert scoring["rating"] == "Good"


def test_missing_category_renormalizes_without_inventing_score() -> None:
    skills = {
        "code-quality": _make_skill("code-quality", 80),
        "architecture-review": _make_skill("architecture-review", 80),
        "security-review": _make_skill("security-review", None, status="failed"),
        "test-analysis": _make_skill("test-analysis", 80),
        "documentation-review": _make_skill("documentation-review", 80),
        "bug-detection": _make_skill("bug-detection", 80),
    }
    consolidated = consolidate_analysis(skills)
    scoring = consolidated["scoring"]
    assert scoring["is_complete"] is False
    assert scoring["renormalized"] is True
    assert scoring["overall_score"] == 80.0
    assert scoring["categories"]["security-review"]["score"] is None
    assert scoring["categories"]["security-review"]["effective_weight"] == 0.0


def test_fewer_than_three_categories_marks_incomplete() -> None:
    skills = {
        "code-quality": _make_skill("code-quality", 90),
        "architecture-review": _make_skill("architecture-review", 90),
    }
    consolidated = consolidate_analysis(skills)
    assert consolidated["scoring"]["overall_score"] is None
    assert consolidated["scoring"]["rating"] == "Incomplete"


def test_deduplication_and_secret_redaction() -> None:
    secret = "ghp_1234567890abcdefghij1234567890"
    f1 = {
        "id": "SEC-001",
        "title": "Hardcoded token",
        "severity": "medium",
        "file": "src/config.py",
        "line": 12,
        "evidence": f"token = '{secret}'",
        "description": "Token committed to source.",
        "recommendation": "Use env vars.",
        "confidence": "high",
    }
    f2 = {
        "id": "CQ-001",
        "title": "Hardcoded token",
        "severity": "critical",
        "file": "src\\config.py",
        "line": 12,
        "evidence": "",
        "description": "Credential in source.",
        "recommendation": "Remove credential.",
        "confidence": "high",
    }
    skills = {
        "code-quality": _make_skill("code-quality", 70, findings=[f2]),
        "security-review": _make_skill("security-review", 40, findings=[f1]),
        "architecture-review": _make_skill("architecture-review", 80),
    }
    consolidated = consolidate_analysis(skills)
    assert len(consolidated["findings"]) == 1
    merged = consolidated["findings"][0]
    assert merged["severity"] == "critical"
    assert secret not in merged["evidence"]
    assert "[REDACTED_GITHUB_TOKEN]" in merged["evidence"]
    assert consolidated["action_plan"][0]["priority"] == "P0"


def test_invalid_skill_payload_raises() -> None:
    with pytest.raises(ValueError, match="Invalid skill result"):
        consolidate_analysis({"code-quality": {"skill": "code-quality", "status": "bogus"}})


def test_redact_secrets_patterns() -> None:
    sample = "Authorization: Bearer mysecrettoken123456 and AKIAIOSFODNN7EXAMPLE"
    redacted = redact_secrets(sample)
    assert "mysecrettoken123456" not in redacted
    assert "AKIAIOSFODNN7EXAMPLE" not in redacted
