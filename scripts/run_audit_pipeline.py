"""End-to-end repository audit runner with concurrent execution and live progress tracking."""

from __future__ import annotations

import argparse
import ast
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict
from pathlib import Path
from typing import Any

from scripts.clone_repo import (
    DEFAULT_MAX_SIZE_MB,
    DEFAULT_REPOS_DIR,
    DEFAULT_TIMEOUT_SECONDS,
    clone_github_repository,
    inspect_existing_repository,
)
from scripts.common import ProgressTracker, StageProgress, load_json_file, redact_secrets, write_json_file
from scripts.detect_stack import IGNORED_DIRS, detect_repository_stack
from scripts.generate_report import DEFAULT_OUTPUT_DIR, generate_audit_deliverables

CODE_EXTENSIONS = {".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".go", ".java", ".rb", ".rs"}
MAX_SCAN_FILE_BYTES = 256_000


def _iter_source_files(repo_root: Path) -> list[Path]:
    files: list[Path] = []
    for root, dirs, names in os.walk(repo_root):
        dirs[:] = sorted(d for d in dirs if d not in IGNORED_DIRS)
        for name in sorted(names):
            fpath = Path(root) / name
            if fpath.suffix.lower() in CODE_EXTENSIONS:
                try:
                    if fpath.stat().st_size <= MAX_SCAN_FILE_BYTES:
                        files.append(fpath)
                except OSError:
                    continue
    return files


def _rel(repo_root: Path, path: Path) -> str:
    return path.relative_to(repo_root).as_posix()


def _run_repo_discovery_baseline(repo_root: Path, stack: dict[str, Any]) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    if not stack.get("manifests"):
        findings.append(
            {
                "id": "RD-001",
                "title": "No standard dependency manifest detected",
                "category": "Discovery",
                "severity": "informational",
                "file": "repository-wide",
                "line": None,
                "evidence": f"Top-level directories: {stack.get('top_level_directories', [])}",
                "description": "No standard package manifest (e.g., package.json, pyproject.toml, go.mod) was found.",
                "impact": "Automated dependency and framework inference may be incomplete.",
                "recommendation": "Verify dependency management conventions manually if custom tooling is used.",
                "confidence": "high",
                "is_confirmed": True,
            }
        )
    return {
        "skill": "repo-discovery",
        "status": "completed",
        "summary": (
            f"Identified primary language {stack['primary_language']} across "
            f"{sum(stack.get('languages', {}).values())} recognized files; "
            f"frameworks: {', '.join(stack.get('frameworks') or ['none detected'])}."
        ),
        "score": None,
        "score_rationale": "Repository discovery provides structural context and is not numerically scored.",
        "findings": findings,
        "limitations": [],
        "metrics": stack,
        "tools_executed": [{"tool": "detect_stack.py", "status": "passed", "notes": "Static read-only scan"}],
    }


def _run_code_quality_baseline(repo_root: Path, stack: dict[str, Any]) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    source_files = _iter_source_files(repo_root)
    long_files = 0
    long_functions = 0
    todo_count = 0
    idx = 1

    for fpath in source_files[:200]:
        text = fpath.read_text(encoding="utf-8", errors="replace")
        lines = text.splitlines()
        rel_path = _rel(repo_root, fpath)

        if len(lines) > 500:
            long_files += 1
            if len(findings) < 15:
                findings.append(
                    {
                        "id": f"CQ-{idx:03d}",
                        "title": "Oversized source module",
                        "category": "Code quality",
                        "severity": "medium",
                        "file": rel_path,
                        "line": 1,
                        "evidence": f"{len(lines)} lines",
                        "description": f"File `{rel_path}` has {len(lines)} lines, increasing cognitive load and merge conflict risk.",
                        "impact": "Harder to navigate, test, and maintain single responsibility.",
                        "recommendation": "Split cohesive responsibilities into smaller, focused modules.",
                        "confidence": "high",
                        "is_confirmed": True,
                    }
                )
                idx += 1

        todo_hits = [i + 1 for i, ln in enumerate(lines) if re.search(r"\b(TODO|FIXME|HACK|XXX)\b", ln)]
        todo_count += len(todo_hits)

        if fpath.suffix.lower() == ".py":
            try:
                tree = ast.parse(text)
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    end_ln = getattr(node, "end_lineno", node.lineno) or node.lineno
                    span = end_ln - node.lineno + 1
                    if span > 75:
                        long_functions += 1
                        if len(findings) < 15:
                            findings.append(
                                {
                                    "id": f"CQ-{idx:03d}",
                                    "title": f"Long Python function '{node.name}'",
                                    "category": "Code quality",
                                    "severity": "medium",
                                    "file": rel_path,
                                    "line": node.lineno,
                                    "evidence": f"def {node.name}(...) spans {span} lines (L{node.lineno}-L{end_ln})",
                                    "description": f"Function `{node.name}` spans {span} lines, suggesting multiple responsibilities.",
                                    "impact": "Reduces readability and unit test granularity.",
                                    "recommendation": "Extract cohesive helper functions with shallow nesting.",
                                    "confidence": "high",
                                    "is_confirmed": True,
                                }
                            )
                            idx += 1

    if not stack.get("linters"):
        findings.append(
            {
                "id": f"CQ-{idx:03d}",
                "title": "No linter or formatter configuration detected",
                "category": "Code quality",
                "severity": "low",
                "file": "repository-wide",
                "line": None,
                "evidence": f"Checked manifests and config files; linters={stack.get('linters', [])}",
                "description": "No standard linter/formatter config (e.g., Ruff, Flake8, ESLint, Prettier) was detected.",
                "impact": "Style drift and common anti-patterns may enter reviews unchecked.",
                "recommendation": "Add and enforce a standard linter/formatter configuration in CI.",
                "confidence": "medium",
                "is_confirmed": True,
            }
        )

    score = 92.0 - min(25.0, long_files * 4.0 + long_functions * 3.0) - (6.0 if not stack.get("linters") else 0.0) - min(6.0, todo_count * 0.5)
    score = max(35.0, round(score, 1))
    return {
        "skill": "code-quality",
        "status": "completed" if source_files else "not_applicable",
        "summary": f"Reviewed {min(len(source_files), 200)} source files statically: {long_files} oversized files, {long_functions} long Python functions, {todo_count} TODO/FIXME markers.",
        "score": score if source_files else None,
        "score_rationale": f"Static baseline over {min(len(source_files), 200)} files (long_files={long_files}, long_functions={long_functions}, linters={bool(stack.get('linters'))}).",
        "findings": findings,
        "limitations": ["Static baseline checks structural heuristics; deep semantic review requires LLM skill inspection."],
        "metrics": {"files_scanned": min(len(source_files), 200), "long_files": long_files, "long_functions": long_functions, "todo_markers": todo_count},
        "tools_executed": [{"tool": "static_code_quality_baseline", "status": "passed", "notes": "AST and line-metric inspection"}],
    }


def _run_bug_detection_baseline(repo_root: Path) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    source_files = _iter_source_files(repo_root)
    bare_excepts = 0
    broad_silent = 0
    idx = 1

    for fpath in source_files[:200]:
        if fpath.suffix.lower() != ".py":
            continue
        text = fpath.read_text(encoding="utf-8", errors="replace")
        rel_path = _rel(repo_root, fpath)
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue

        for node in ast.walk(tree):
            if isinstance(node, ast.ExceptHandler):
                is_bare = node.type is None
                is_broad_pass = (
                    isinstance(node.type, ast.Name)
                    and node.type.id == "Exception"
                    and len(node.body) == 1
                    and isinstance(node.body[0], ast.Pass)
                )
                if is_bare:
                    bare_excepts += 1
                    if len(findings) < 15:
                        findings.append(
                            {
                                "id": f"BG-{idx:03d}",
                                "title": "Bare except clause masks unexpected errors",
                                "category": "Reliability",
                                "severity": "high",
                                "file": rel_path,
                                "line": node.lineno,
                                "evidence": f"bare 'except:' at line {node.lineno}",
                                "description": "A bare `except:` catches SystemExit and KeyboardInterrupt along with application errors.",
                                "impact": "Can suppress critical runtime failures and hinder clean shutdown.",
                                "recommendation": "Catch specific exception classes and log or propagate context.",
                                "confidence": "high",
                                "is_confirmed": True,
                            }
                        )
                        idx += 1
                elif is_broad_pass:
                    broad_silent += 1
                    if len(findings) < 15:
                        findings.append(
                            {
                                "id": f"BG-{idx:03d}",
                                "title": "Silent 'except Exception: pass' swallows failures",
                                "category": "Reliability",
                                "severity": "medium",
                                "file": rel_path,
                                "line": node.lineno,
                                "evidence": f"except Exception: pass at line {node.lineno}",
                                "description": "Broad exception handler silently discards errors without logging or recovery.",
                                "impact": "Failures become invisible during debugging and production incidents.",
                                "recommendation": "Handle specific exceptions explicitly or emit structured error logs.",
                                "confidence": "high",
                                "is_confirmed": True,
                            }
                        )
                        idx += 1

    score = max(40.0, round(92.0 - bare_excepts * 8.0 - broad_silent * 5.0, 1))
    return {
        "skill": "bug-detection",
        "status": "completed" if source_files else "not_applicable",
        "summary": f"Checked {min(len(source_files), 200)} source files for error-handling hazards (bare_excepts={bare_excepts}, silent_broad_catches={broad_silent}).",
        "score": score if source_files else None,
        "score_rationale": f"Static reliability check (bare_excepts={bare_excepts}, silent_broad_catches={broad_silent}).",
        "findings": findings,
        "limitations": ["Static baseline focuses on exception-handling AST patterns; runtime execution paths were not traced dynamically."],
        "metrics": {"bare_excepts": bare_excepts, "silent_broad_catches": broad_silent},
        "tools_executed": [{"tool": "static_bug_baseline", "status": "passed", "notes": "AST exception-handler inspection"}],
    }


def _run_security_baseline(repo_root: Path) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    source_files = _iter_source_files(repo_root)
    idx = 1

    danger_patterns: list[tuple[str, re.Pattern[str], str, str]] = [
        ("Command execution via shell=True", re.compile(r"subprocess\.\w+\([^)]*shell\s*=\s*True"), "high", "Injection"),
        ("Dynamic code execution (eval/exec)", re.compile(r"\b(eval|exec)\s*\("), "high", "Injection"),
        ("TLS certificate verification disabled", re.compile(r"verify\s*=\s*False"), "high", "Transport Security"),
        ("Potential hardcoded secret token", re.compile(r"(gh[pousr]_[A-Za-z0-9_]{20,}|AKIA[0-9A-Z]{16}|sk-[A-Za-z0-9_-]{24,})"), "critical", "Secrets"),
    ]

    for fpath in source_files[:200]:
        rel_path = _rel(repo_root, fpath)
        if any(part in {"test", "tests", "__tests__"} for part in Path(rel_path).parts):
            continue
        lines = fpath.read_text(encoding="utf-8", errors="replace").splitlines()
        for lineno, line in enumerate(lines, start=1):
            for title, pat, sev, cat in danger_patterns:
                if pat.search(line) and len(findings) < 15:
                    findings.append(
                        {
                            "id": f"SEC-{idx:03d}",
                            "title": title,
                            "category": cat,
                            "severity": sev,
                            "file": rel_path,
                            "line": lineno,
                            "evidence": redact_secrets(line.strip()[:140]),
                            "description": f"Static pattern match for '{title}' in `{rel_path}` at line {lineno}.",
                            "impact": "May introduce exploitable injection, transport downgrade, or credential exposure risk if reachable by untrusted input.",
                            "recommendation": "Replace unsafe call or move secret to environment/secret-manager configuration and validate inputs strictly.",
                            "confidence": "medium",
                            "is_confirmed": False,
                        }
                    )
                    idx += 1

    deduction = sum(18 if f["severity"] == "critical" else 10 for f in findings)
    score = max(25.0, round(95.0 - min(60.0, deduction), 1))
    return {
        "skill": "security-review",
        "status": "completed" if source_files else "not_applicable",
        "summary": f"Defensive static scan across non-test code files found {len(findings)} potential security pattern match(es).",
        "score": score if source_files else None,
        "score_rationale": f"Static defensive scan across {min(len(source_files), 200)} files ({len(findings)} pattern matches).",
        "findings": findings,
        "limitations": ["Pattern-based defensive scan does not replace taint analysis or live CVE advisory lookup."],
        "metrics": {"security_matches": len(findings)},
        "tools_executed": [{"tool": "static_security_baseline", "status": "passed", "notes": "Read-only pattern scan with secret redaction"}],
    }


def _run_architecture_baseline(stack: dict[str, Any]) -> dict[str, Any]:
    dirs = stack.get("top_level_directories", [])
    ci = stack.get("ci_configs", [])
    findings: list[dict[str, Any]] = []
    strengths = []
    weaknesses = []

    if dirs:
        strengths.append(f"Organized top-level directories ({', '.join(dirs[:8])})")
    if ci:
        strengths.append(f"Automated CI workflow(s) configured ({len(ci)})")
    else:
        weaknesses.append("No CI/CD workflow detected in repository")
        findings.append(
            {
                "id": "AR-001",
                "title": "No CI/CD automation workflow detected",
                "category": "Architecture",
                "severity": "low",
                "file": "repository-wide",
                "line": None,
                "evidence": "No files under .github/workflows/, .gitlab-ci.yml, or Jenkinsfile",
                "description": "Repository lacks declarative CI pipeline definitions for automated verification.",
                "impact": "Build, lint, and test gates depend on manual developer discipline.",
                "recommendation": "Add a lightweight CI workflow running lint and unit test checks on pull requests.",
                "confidence": "high",
                "is_confirmed": True,
            }
        )

    score = 84.0 + (4.0 if ci else -6.0) + (4.0 if len(dirs) >= 2 else -4.0)
    return {
        "skill": "architecture-review",
        "status": "completed",
        "summary": f"Observed {len(dirs)} top-level component directories and {len(ci)} CI configuration(s).",
        "score": round(min(95.0, max(50.0, score)), 1),
        "score_rationale": f"Structural evaluation based on directory separation ({len(dirs)} dirs), entry points ({len(stack.get('entry_points', []))}), and CI ({len(ci)}).",
        "findings": findings,
        "limitations": ["Module coupling depth requires detailed import-graph review via architecture-review skill."],
        "metrics": {
            "components": dirs,
            "strengths": strengths,
            "weaknesses": weaknesses,
        },
        "tools_executed": [{"tool": "static_architecture_baseline", "status": "passed", "notes": "Directory and entrypoint structure review"}],
    }


def _run_test_analysis_baseline(stack: dict[str, Any]) -> dict[str, Any]:
    test_count = int(stack.get("test_file_count", 0))
    test_tools = stack.get("test_tools", [])
    findings: list[dict[str, Any]] = []

    if test_count == 0:
        findings.append(
            {
                "id": "TA-001",
                "title": "No automated test files detected",
                "category": "Testing",
                "severity": "high",
                "file": "repository-wide",
                "line": None,
                "evidence": f"test_file_count=0, test_tools={test_tools}",
                "description": "No automated test files were discovered using standard directory or naming conventions.",
                "impact": "Regressions and edge-case defects cannot be caught automatically.",
                "recommendation": "Establish a unit and integration test suite using a standard framework for the stack.",
                "confidence": "high",
                "is_confirmed": True,
            }
        )
        score = 30.0
    elif test_count < 3:
        findings.append(
            {
                "id": "TA-001",
                "title": "Minimal automated test footprint",
                "category": "Testing",
                "severity": "medium",
                "file": "repository-wide",
                "line": None,
                "evidence": f"Only {test_count} test file(s) detected",
                "description": f"Only {test_count} test file(s) found across the repository.",
                "impact": "Critical modules and error scenarios may lack regression protection.",
                "recommendation": "Expand unit and integration tests for core workflows and error handling.",
                "confidence": "medium",
                "is_confirmed": True,
            }
        )
        score = 65.0
    else:
        score = 82.0 if test_tools else 75.0

    return {
        "skill": "test-analysis",
        "status": "completed",
        "summary": f"Found {test_count} test file(s) using {', '.join(test_tools) or 'no explicitly declared test runner'}.",
        "score": score,
        "score_rationale": f"Static test inventory count={test_count}, detected tools={test_tools}. Tests were not executed automatically for untrusted repo safety.",
        "findings": findings,
        "limitations": ["Repository tests were not executed automatically to preserve untrusted-code safety; coverage percentage is unavailable."],
        "metrics": {
            "testing_framework": ", ".join(test_tools) or "None detected",
            "test_file_count": test_count,
            "execution_summary": "Not executed automatically (safe read-only mode)",
            "coverage_evidence": "Not measured",
        },
        "tools_executed": [{"tool": "test_inventory_scan", "status": "passed", "notes": "Static test discovery; execution skipped for safety"}],
    }


def _run_documentation_baseline(repo_root: Path, stack: dict[str, Any]) -> dict[str, Any]:
    docs = stack.get("documentation_files", [])
    has_readme = any(Path(d).name.lower().startswith("readme") for d in docs)
    has_contributing = any("contributing" in Path(d).name.lower() for d in docs)
    has_license = any("license" in Path(d).name.lower() for d in docs)
    findings: list[dict[str, Any]] = []
    missing: list[str] = []

    if not has_readme:
        missing.append("README.md")
        findings.append(
            {
                "id": "DOC-001",
                "title": "Missing root README documentation",
                "category": "Documentation",
                "severity": "high",
                "file": "repository-wide",
                "line": None,
                "evidence": f"documentation_files={docs}",
                "description": "No README file was found at the repository root.",
                "impact": "New contributors and users lack setup, architecture, and usage guidance.",
                "recommendation": "Add a README.md covering purpose, prerequisites, installation, usage, and testing.",
                "confidence": "high",
                "is_confirmed": True,
            }
        )
    else:
        readme_rel = next(d for d in docs if Path(d).name.lower().startswith("readme"))
        readme_text = (repo_root / readme_rel).read_text(encoding="utf-8", errors="replace")
        if len(readme_text.strip()) < 250:
            findings.append(
                {
                    "id": "DOC-002",
                    "title": "README documentation is very brief",
                    "category": "Documentation",
                    "severity": "medium",
                    "file": readme_rel,
                    "line": 1,
                    "evidence": f"README length={len(readme_text.strip())} characters",
                    "description": "The README contains minimal content and likely omits setup or troubleshooting guidance.",
                    "impact": "Slows developer onboarding.",
                    "recommendation": "Expand README with installation, configuration, and test execution steps.",
                    "confidence": "high",
                    "is_confirmed": True,
                }
            )

    if not has_contributing:
        missing.append("CONTRIBUTING.md")

    score = 88.0 if has_readme else 35.0
    if not has_contributing:
        score -= 5.0
    if not has_license:
        score -= 5.0
    if findings and findings[0]["id"] == "DOC-002":
        score -= 12.0

    return {
        "skill": "documentation-review",
        "status": "completed",
        "summary": f"Discovered {len(docs)} documentation file(s); README present={has_readme}, CONTRIBUTING present={has_contributing}.",
        "score": max(20.0, round(score, 1)),
        "score_rationale": f"Based on README presence/depth, license ({has_license}), and contributor docs ({has_contributing}).",
        "findings": findings,
        "limitations": ["External documentation wikis or hosted docs were not inspected."],
        "metrics": {
            "present_docs": docs,
            "missing_docs": missing,
            "onboarding_readiness": "Good" if has_readme and not findings else "Needs improvement",
        },
        "tools_executed": [{"tool": "documentation_inventory_scan", "status": "passed", "notes": "Static doc cross-check"}],
    }


def _print_progress(entry: StageProgress) -> None:
    detail = f" — {entry.detail}" if entry.detail else ""
    print(f"[{entry.status.upper():9s}] {entry.label}{detail}", file=sys.stderr, flush=True)


def run_pipeline(
    repo_url: str | None = None,
    local_repo: Path | None = None,
    skills_dir: Path | None = None,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    repos_dir: Path = DEFAULT_REPOS_DIR,
    overwrite_clone: bool = False,
    export_pdf: bool = False,
) -> dict[str, Path]:
    """Execute the full repository audit pipeline with live progress updates."""
    if not repo_url and not local_repo:
        raise ValueError("Provide either a GitHub repo_url or --local-repo path.")

    tracker = ProgressTracker(on_update=_print_progress)

    # Stage 1: Repository cloning / preparation
    tracker.update("repository_cloning", "running", repo_url or str(local_repo))
    try:
        if local_repo:
            metadata = inspect_existing_repository(local_repo, repo_url=repo_url)
            tracker.update("repository_cloning", "completed", f"Inspected local workspace {metadata.name}")
        else:
            metadata = clone_github_repository(
                repo_url=str(repo_url),
                output_dir=repos_dir,
                overwrite=overwrite_clone,
            )
            tracker.update(
                "repository_cloning",
                "completed",
                f"Cloned {metadata.owner}/{metadata.name} ({metadata.branch} @ {metadata.commit_sha[:8]})",
            )
    except Exception as exc:
        tracker.update("repository_cloning", "failed", str(exc))
        raise

    repo_root = Path(metadata.local_path)
    meta_dict = asdict(metadata)

    # Preload any externally supplied skill JSON files (e.g., from Antigravity subagents)
    preloaded_skills: dict[str, dict[str, Any]] = {}
    if skills_dir and skills_dir.is_dir():
        for jf in sorted(skills_dir.glob("*.json")):
            payload = load_json_file(jf)
            if isinstance(payload, dict) and payload.get("skill"):
                preloaded_skills[payload["skill"]] = payload

    # Stage 2: Repository discovery
    tracker.update("repository_discovery", "running", "Detecting languages, frameworks, and manifests")
    stack = detect_repository_stack(repo_root)
    skill_results: dict[str, dict[str, Any]] = {}
    if "repo-discovery" in preloaded_skills:
        skill_results["repo-discovery"] = preloaded_skills["repo-discovery"]
    else:
        skill_results["repo-discovery"] = _run_repo_discovery_baseline(repo_root, stack)
    tracker.update(
        "repository_discovery",
        skill_results["repo-discovery"]["status"],
        f"Primary: {stack['primary_language']}",
    )

    # Stages 3-8: Concurrent specialist analyses
    stage_map = {
        "code-quality": ("code_quality_analysis", lambda: _run_code_quality_baseline(repo_root, stack)),
        "bug-detection": ("bug_detection", lambda: _run_bug_detection_baseline(repo_root)),
        "security-review": ("security_review", lambda: _run_security_baseline(repo_root)),
        "architecture-review": ("architecture_review", lambda: _run_architecture_baseline(stack)),
        "test-analysis": ("test_analysis", lambda: _run_test_analysis_baseline(stack)),
        "documentation-review": ("documentation_review", lambda: _run_documentation_baseline(repo_root, stack)),
    }

    for skill_key, (stage_id, _) in stage_map.items():
        tracker.update(stage_id, "running", "Analyzing repository")

    with ThreadPoolExecutor(max_workers=6) as pool:
        future_to_skill = {}
        for skill_key, (stage_id, baseline_fn) in stage_map.items():
            if skill_key in preloaded_skills:
                skill_results[skill_key] = preloaded_skills[skill_key]
                tracker.update(stage_id, skill_results[skill_key]["status"], "Loaded pre-generated skill result")
            else:
                future_to_skill[pool.submit(baseline_fn)] = (skill_key, stage_id)

        for future in as_completed(future_to_skill):
            skill_key, stage_id = future_to_skill[future]
            try:
                res = future.result()
                skill_results[skill_key] = res
                tracker.update(
                    stage_id,
                    res["status"],
                    f"{len(res.get('findings', []))} finding(s)",
                )
            except Exception as exc:
                tracker.update(stage_id, "failed", str(exc))
                skill_results[skill_key] = {
                    "skill": skill_key,
                    "status": "failed",
                    "summary": f"Analysis failed: {exc}",
                    "score": None,
                    "score_rationale": "Analysis stage encountered an exception.",
                    "findings": [],
                    "limitations": [f"Stage failed with error: {exc}"],
                    "metrics": {},
                    "tools_executed": [],
                }

    # Stage 9: Report generation
    tracker.update("report_generation", "running", f"Writing deliverables to {output_dir}")
    # Snapshot intermediate artifacts for reproducibility
    intermediate_dir = output_dir / "intermediate"
    write_json_file(intermediate_dir / "metadata.json", meta_dict)
    write_json_file(intermediate_dir / "stack.json", stack)
    for skill_key, payload in skill_results.items():
        write_json_file(intermediate_dir / "skills" / f"{skill_key}.json", payload)

    tracker.update("report_generation", "completed", "Generated REPOSITORY_AUDIT.md, executive-summary.md, findings.json")
    outputs = generate_audit_deliverables(
        repo_metadata=meta_dict,
        stack_profile=stack,
        skill_results=skill_results,
        output_dir=output_dir,
        execution_progress=tracker.to_list(),
        export_pdf=export_pdf,
    )
    return outputs


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run the end-to-end Code Quality & Analysis repository audit pipeline."
    )
    parser.add_argument("url", nargs="?", default=None, help="GitHub repository URL (https://github.com/owner/repo)")
    parser.add_argument("--local-repo", type=Path, default=None, help="Analyze an already-cloned local repository")
    parser.add_argument("--skills-dir", type=Path, default=None, help="Optional directory containing Antigravity skill JSON results")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR, help="Output directory for audit reports")
    parser.add_argument("--repos-dir", type=Path, default=DEFAULT_REPOS_DIR, help="Directory for cloned repositories")
    parser.add_argument("--overwrite", action="store_true", help="Overwrite existing cloned workspace if present")
    parser.add_argument("--pdf", action="store_true", help="Also generate PDF report if reportlab is available")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        outputs = run_pipeline(
            repo_url=args.url,
            local_repo=args.local_repo,
            skills_dir=args.skills_dir,
            output_dir=args.output_dir,
            repos_dir=args.repos_dir,
            overwrite_clone=args.overwrite,
            export_pdf=args.pdf,
        )
    except Exception as exc:
        print(f"[ERROR] Pipeline failed: {exc}", file=sys.stderr)
        return 1

    print("\nAudit Deliverables:")
    for key, path in outputs.items():
        print(f"  - {key}: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
