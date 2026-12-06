"""Tests for deterministic stack and tooling detection."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.detect_stack import detect_repository_stack


def test_detect_python_and_js_stack(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / ".github" / "workflows").mkdir(parents=True)

    (tmp_path / "README.md").write_text("# Demo Service\n\nSetup instructions here.\n", encoding="utf-8")
    (tmp_path / "src" / "main.py").write_text("from fastapi import FastAPI\napp = FastAPI()\n", encoding="utf-8")
    (tmp_path / "src" / "helpers.py").write_text("def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")
    (tmp_path / "tests" / "test_main.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    (tmp_path / ".github" / "workflows" / "ci.yml").write_text("name: CI\n", encoding="utf-8")

    (tmp_path / "pyproject.toml").write_text(
        """
[project]
name = "demo"
dependencies = ["fastapi>=0.110", "pydantic>=2.0"]

[project.optional-dependencies]
dev = ["pytest>=8.0", "ruff>=0.4"]

[tool.ruff]
line-length = 100
""",
        encoding="utf-8",
    )

    (tmp_path / "package.json").write_text(
        json.dumps(
            {
                "name": "demo-ui",
                "dependencies": {"express": "^4.19.0"},
                "devDependencies": {"eslint": "^9.0.0"},
                "scripts": {"test": "jest"},
            }
        ),
        encoding="utf-8",
    )

    profile = detect_repository_stack(tmp_path)
    assert profile["primary_language"] == "Python"
    assert "FastAPI" in profile["frameworks"]
    assert "Express" in profile["frameworks"]
    assert "Pydantic" in profile["frameworks"]
    assert "pytest" in profile["test_tools"]
    assert "Ruff" in profile["linters"]
    assert "ESLint" in profile["linters"]
    assert ".github/workflows/ci.yml" in profile["ci_configs"]
    assert profile["test_file_count"] == 1
    assert "src/main.py" in profile["entry_points"]
    assert "README.md" in profile["documentation_files"]
