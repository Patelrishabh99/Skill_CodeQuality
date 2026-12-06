"""Validation tests for all Antigravity custom skills and JSON schemas."""

from __future__ import annotations

import json
import re
from pathlib import Path

import jsonschema
import yaml

ROOT_DIR = Path(__file__).resolve().parent.parent
SKILLS_DIR = ROOT_DIR / ".agents" / "skills"

EXPECTED_SKILLS = {
    "quality-orchestrator",
    "repo-discovery",
    "code-quality",
    "bug-detection",
    "security-review",
    "architecture-review",
    "test-analysis",
    "documentation-review",
    "report-generator",
}

_FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.DOTALL)
_MD_LINK_RE = re.compile(r"\[[^\]]+\]\(([^)]+)\)")


def test_all_expected_skills_exist_and_have_valid_frontmatter() -> None:
    discovered = {p.name for p in SKILLS_DIR.iterdir() if p.is_dir()}
    assert EXPECTED_SKILLS.issubset(discovered)

    for skill_name in sorted(EXPECTED_SKILLS):
        skill_md = SKILLS_DIR / skill_name / "SKILL.md"
        assert skill_md.is_file(), f"Missing SKILL.md for {skill_name}"

        content = skill_md.read_text(encoding="utf-8")
        match = _FRONTMATTER_RE.match(content)
        assert match, f"Missing YAML frontmatter in {skill_md}"

        meta = yaml.safe_load(match.group(1))
        assert isinstance(meta, dict)
        assert meta.get("name") == skill_name
        assert isinstance(meta.get("description"), str) and len(meta["description"].strip()) >= 20

        # Verify all relative markdown links resolve to actual files
        for target in _MD_LINK_RE.findall(content):
            if target.startswith(("http://", "https://", "#")):
                continue
            resolved = (skill_md.parent / target).resolve()
            assert resolved.exists(), f"Broken relative link '{target}' in {skill_md}"


def test_json_schemas_are_valid_draft_2020_12() -> None:
    for schema_path in (ROOT_DIR / "schemas").glob("*.schema.json"):
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        jsonschema.Draft202012Validator.check_schema(schema)
