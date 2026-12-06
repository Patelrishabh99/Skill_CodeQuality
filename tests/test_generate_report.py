"""Tests for report generation, schema conformance, and end-to-end local pipeline."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import jsonschema

from scripts.run_audit_pipeline import run_pipeline

ROOT_DIR = Path(__file__).resolve().parent.parent
CONSOLIDATED_SCHEMA_PATH = ROOT_DIR / "schemas" / "consolidated-audit.schema.json"


def _create_sample_git_repo(repo_dir: Path) -> None:
    repo_dir.mkdir(parents=True)
    subprocess.run(["git", "init"], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "demo@example.com"], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Demo User"], cwd=repo_dir, check=True, capture_output=True)

    (repo_dir / "src").mkdir()
    (repo_dir / "tests").mkdir()
    (repo_dir / "README.md").write_text(
        "# Sample Project\n\nA clean sample Python service for verifying the repository auditor.\n" * 5,
        encoding="utf-8",
    )
    (repo_dir / "pyproject.toml").write_text(
        '[project]\nname = "sample"\ndependencies = ["flask>=3.0"]\n',
        encoding="utf-8",
    )
    (repo_dir / "src" / "app.py").write_text(
        "from flask import Flask\n\napp = Flask(__name__)\n\n"
        "def risky():\n"
        "    try:\n"
        "        return 1 / 0\n"
        "    except Exception:\n"
        "        pass\n",
        encoding="utf-8",
    )
    (repo_dir / "tests" / "test_app.py").write_text(
        "def test_placeholder():\n    assert 1 + 1 == 2\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "add", "."], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "initial commit"], cwd=repo_dir, check=True, capture_output=True)


def test_end_to_end_pipeline_and_schema_validation(tmp_path: Path) -> None:
    sample_repo = tmp_path / "sample-flask-app"
    _create_sample_git_repo(sample_repo)

    output_dir = tmp_path / "reports"
    outputs = run_pipeline(local_repo=sample_repo, output_dir=output_dir)

    assert outputs["repository_audit_md"].is_file()
    assert outputs["executive_summary_md"].is_file()
    assert outputs["findings_json"].is_file()

    # Validate findings.json against consolidated-audit.schema.json
    schema = json.loads(CONSOLIDATED_SCHEMA_PATH.read_text(encoding="utf-8"))
    payload = json.loads(outputs["findings_json"].read_text(encoding="utf-8"))
    jsonschema.validate(instance=payload, schema=schema)

    # Ensure required 13 sections exist in REPOSITORY_AUDIT.md
    audit_md = outputs["repository_audit_md"].read_text(encoding="utf-8")
    for expected_heading in [
        "## 1. Executive Summary",
        "## 2. Repository Information",
        "## 3. Technology Stack",
        "## 4. Repository Architecture",
        "## 5. Overall Code Quality",
        "## 6. Potential Bugs",
        "## 7. Security Assessment",
        "## 8. Testing Assessment",
        "## 9. Documentation Assessment",
        "## 10. Critical Findings",
        "## 11. Improvement Recommendations",
        "## 12. Prioritized Action Plan",
        "## 13. Analysis Limitations",
    ]:
        assert expected_heading in audit_md

    # Ensure silent except Exception: pass was detected as BG-001
    finding_ids = {f["id"] for f in payload["findings"]}
    assert "BG-001" in finding_ids

    # Ensure analyzed repository remained strictly unmodified (read-only guarantee)
    git_status = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=sample_repo,
        check=True,
        capture_output=True,
        text=True,
    )
    assert git_status.stdout.strip() == ""
