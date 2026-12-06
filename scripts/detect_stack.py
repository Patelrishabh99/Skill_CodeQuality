"""Deterministic repository technology stack, manifest, and tooling detector."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tomllib
from collections import Counter
from pathlib import Path
from typing import Any

IGNORED_DIRS = {
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "dist",
    "build",
    "target",
    "vendor",
    ".next",
    ".nuxt",
    "coverage",
    ".idea",
}

EXTENSION_LANGUAGES: dict[str, str] = {
    ".py": "Python",
    ".js": "JavaScript",
    ".mjs": "JavaScript",
    ".cjs": "JavaScript",
    ".jsx": "JavaScript",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".go": "Go",
    ".java": "Java",
    ".kt": "Kotlin",
    ".kts": "Kotlin",
    ".rs": "Rust",
    ".rb": "Ruby",
    ".php": "PHP",
    ".cs": "C#",
    ".cpp": "C++",
    ".cc": "C++",
    ".c": "C",
    ".h": "C/C++",
    ".swift": "Swift",
    ".scala": "Scala",
    ".sh": "Shell",
    ".ps1": "PowerShell",
    ".sql": "SQL",
    ".html": "HTML",
    ".css": "CSS",
    ".scss": "SCSS",
    ".md": "Markdown",
    ".yml": "YAML",
    ".yaml": "YAML",
    ".json": "JSON",
}

NON_CODE_LANGUAGES = {"Markdown", "YAML", "JSON", "HTML", "CSS", "SCSS"}

FRAMEWORK_SIGNATURES: dict[str, str] = {
    "express": "Express",
    "fastify": "Fastify",
    "@nestjs/core": "NestJS",
    "koa": "Koa",
    "hono": "Hono",
    "react": "React",
    "next": "Next.js",
    "vue": "Vue.js",
    "nuxt": "Nuxt",
    "angular": "Angular",
    "@angular/core": "Angular",
    "svelte": "Svelte",
    "fastapi": "FastAPI",
    "django": "Django",
    "flask": "Flask",
    "tornado": "Tornado",
    "starlette": "Starlette",
    "sqlalchemy": "SQLAlchemy",
    "pydantic": "Pydantic",
    "langchain": "LangChain",
    "spring-boot-starter": "Spring Boot",
    "github.com/gin-gonic/gin": "Gin",
    "github.com/labstack/echo": "Echo",
    "github.com/gofiber/fiber": "Fiber",
    "actix-web": "Actix Web",
    "axum": "Axum",
    "rails": "Ruby on Rails",
    "laravel/framework": "Laravel",
}

TEST_TOOL_SIGNATURES: dict[str, str] = {
    "pytest": "pytest",
    "unittest": "unittest",
    "mocha": "Mocha",
    "jest": "Jest",
    "vitest": "Vitest",
    "supertest": "Supertest",
    "playwright": "Playwright",
    "cypress": "Cypress",
    "junit": "JUnit",
    "testng": "TestNG",
    "rspec": "RSpec",
    "phpunit": "PHPUnit",
}

LINTER_SIGNATURES: dict[str, str] = {
    "eslint": "ESLint",
    "prettier": "Prettier",
    "ruff": "Ruff",
    "flake8": "Flake8",
    "black": "Black",
    "mypy": "mypy",
    "pylint": "Pylint",
    "biome": "Biome",
    "golangci-lint": "golangci-lint",
}

MANIFEST_FILES = {
    "package.json",
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "pyproject.toml",
    "requirements.txt",
    "requirements-dev.txt",
    "setup.py",
    "setup.cfg",
    "Pipfile",
    "go.mod",
    "Cargo.toml",
    "pom.xml",
    "build.gradle",
    "build.gradle.kts",
    "Gemfile",
    "composer.json",
}

ENTRY_POINT_NAMES = {
    "main.py",
    "app.py",
    "server.py",
    "cli.py",
    "manage.py",
    "wsgi.py",
    "asgi.py",
    "index.js",
    "server.js",
    "app.js",
    "index.ts",
    "server.ts",
    "app.ts",
    "main.go",
    "main.rs",
    "lib.rs",
}


def _safe_read_text(path: Path, max_bytes: int = 512_000) -> str | None:
    try:
        if path.stat().st_size > max_bytes:
            return None
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def _parse_package_json(path: Path) -> dict[str, Any]:
    text = _safe_read_text(path)
    if not text:
        return {}
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return {}
    if not isinstance(data, dict):
        return {}

    deps = list((data.get("dependencies") or {}).keys()) if isinstance(data.get("dependencies"), dict) else []
    dev_deps = list((data.get("devDependencies") or {}).keys()) if isinstance(data.get("devDependencies"), dict) else []
    scripts = data.get("scripts") if isinstance(data.get("scripts"), dict) else {}
    return {
        "dependencies": deps,
        "dev_dependencies": dev_deps,
        "scripts": {str(k): str(v) for k, v in scripts.items()},
        "main": data.get("main"),
    }


def _parse_pyproject_toml(path: Path) -> dict[str, Any]:
    text = _safe_read_text(path)
    if not text:
        return {}
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return {}

    deps: list[str] = []
    dev_deps: list[str] = []
    project = data.get("project", {})
    if isinstance(project, dict):
        for spec in project.get("dependencies", []) or []:
            name = re.split(r"[<>=!~;\[\s]", str(spec).strip(), maxsplit=1)[0]
            if name:
                deps.append(name.lower())
        opt = project.get("optional-dependencies", {})
        if isinstance(opt, dict):
            for group in opt.values():
                if isinstance(group, list):
                    for spec in group:
                        name = re.split(r"[<>=!~;\[\s]", str(spec).strip(), maxsplit=1)[0]
                        if name:
                            dev_deps.append(name.lower())

    poetry = data.get("tool", {}).get("poetry", {})
    if isinstance(poetry, dict):
        for key in (poetry.get("dependencies") or {}).keys():
            if str(key).lower() != "python":
                deps.append(str(key).lower())
        for key in (poetry.get("dev-dependencies") or {}).keys():
            dev_deps.append(str(key).lower())

    tools = list((data.get("tool") or {}).keys()) if isinstance(data.get("tool"), dict) else []
    return {"dependencies": sorted(set(deps)), "dev_dependencies": sorted(set(dev_deps)), "tools": tools}


def _parse_requirements_txt(path: Path) -> list[str]:
    text = _safe_read_text(path)
    if not text:
        return []
    deps: list[str] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith(("#", "-r", "--")):
            continue
        name = re.split(r"[<>=!~;\[\s]", line, maxsplit=1)[0]
        if name:
            deps.append(name.lower())
    return sorted(set(deps))


def _parse_go_mod(path: Path) -> list[str]:
    text = _safe_read_text(path)
    if not text:
        return []
    deps: list[str] = []
    for match in re.finditer(r"^\s*([a-zA-Z0-9.\-_/]+)\s+v[0-9]", text, flags=re.MULTILINE):
        deps.append(match.group(1))
    return sorted(set(deps))


def detect_repository_stack(repo_dir: Path) -> dict[str, Any]:
    """Inspect a cloned repository read-only and build a structured stack profile."""
    repo_root = repo_dir.resolve()
    if not repo_root.is_dir():
        raise FileNotFoundError(f"Repository path not found: {repo_root}")

    lang_counts: Counter[str] = Counter()
    manifests: list[str] = []
    ci_configs: list[str] = []
    entry_points: list[str] = []
    docs_files: list[str] = []
    test_files: list[str] = []
    top_level_dirs: list[str] = []

    all_dependencies: set[str] = set()
    dev_dependencies: set[str] = set()
    build_tools: set[str] = set()
    test_tools: set[str] = set()
    linters: set[str] = set()
    declared_commands: dict[str, str] = {}

    for item in sorted(repo_root.iterdir(), key=lambda p: p.name.lower()):
        if item.is_dir() and item.name not in IGNORED_DIRS:
            top_level_dirs.append(item.name)

    for root, dirs, files in os.walk(repo_root):
        dirs[:] = sorted(d for d in dirs if d not in IGNORED_DIRS)
        rel_root = Path(root).relative_to(repo_root)

        for fname in sorted(files):
            fpath = Path(root) / fname
            rel_path = (rel_root / fname).as_posix() if str(rel_root) != "." else fname
            lower_name = fname.lower()

            # Language counting
            ext = fpath.suffix.lower()
            if fname == "Dockerfile" or lower_name.startswith("dockerfile."):
                build_tools.add("Docker")
            elif fname == "Makefile":
                build_tools.add("Make")
            elif ext in EXTENSION_LANGUAGES:
                lang_counts[EXTENSION_LANGUAGES[ext]] += 1

            # CI/CD discovery
            if rel_path.startswith(".github/workflows/") and ext in {".yml", ".yaml"}:
                ci_configs.append(rel_path)
            elif rel_path in {".gitlab-ci.yml", "Jenkinsfile", ".circleci/config.yml", "azure-pipelines.yml"}:
                ci_configs.append(rel_path)

            # Docs discovery
            if lower_name.startswith(("readme", "contributing", "changelog", "license")) or (
                rel_root.parts and rel_root.parts[0].lower() in {"docs", "doc"}
            ):
                docs_files.append(rel_path)

            # Test file discovery
            rel_parts_lower = [p.lower() for p in Path(rel_path).parts]
            if (
                any(p in {"test", "tests", "__tests__", "spec", "specs"} for p in rel_parts_lower)
                or lower_name.startswith("test_")
                or lower_name.endswith(("_test.py", ".test.js", ".spec.js", ".test.ts", ".spec.ts", "_test.go"))
            ):
                test_files.append(rel_path)

            # Entry points (root or src-level)
            if lower_name in ENTRY_POINT_NAMES and len(Path(rel_path).parts) <= 3:
                entry_points.append(rel_path)

            # Manifests & configuration
            if fname in MANIFEST_FILES or lower_name.startswith("requirements"):
                manifests.append(rel_path)

                if fname == "package.json":
                    build_tools.add("npm/Node.js")
                    pkg = _parse_package_json(fpath)
                    all_dependencies.update(pkg.get("dependencies", []))
                    dev_dependencies.update(pkg.get("dev_dependencies", []))
                    for script_name, script_cmd in (pkg.get("scripts") or {}).items():
                        declared_commands[f"npm:{script_name}"] = script_cmd
                    if pkg.get("main"):
                        entry_points.append(str(pkg["main"]))

                elif fname == "pyproject.toml":
                    build_tools.add("Python Packaging (pyproject.toml)")
                    pyp = _parse_pyproject_toml(fpath)
                    all_dependencies.update(pyp.get("dependencies", []))
                    dev_dependencies.update(pyp.get("dev_dependencies", []))
                    for tool in pyp.get("tools", []):
                        if tool in TEST_TOOL_SIGNATURES:
                            test_tools.add(TEST_TOOL_SIGNATURES[tool])
                        if tool in LINTER_SIGNATURES:
                            linters.add(LINTER_SIGNATURES[tool])

                elif lower_name.startswith("requirements") and ext == ".txt":
                    reqs = _parse_requirements_txt(fpath)
                    if "dev" in lower_name or "test" in lower_name:
                        dev_dependencies.update(reqs)
                    else:
                        all_dependencies.update(reqs)

                elif fname == "go.mod":
                    build_tools.add("Go Modules")
                    all_dependencies.update(_parse_go_mod(fpath))
                    test_tools.add("go test")

                elif fname == "Cargo.toml":
                    build_tools.add("Cargo")
                    test_tools.add("cargo test")

                elif fname in {"pom.xml", "build.gradle", "build.gradle.kts"}:
                    build_tools.add("Maven" if fname == "pom.xml" else "Gradle")

            # Standalone config indicators
            if lower_name in {"pytest.ini", "conftest.py"}:
                test_tools.add("pytest")
            elif lower_name.startswith(("jest.config", "vitest.config")):
                test_tools.add("Jest" if "jest" in lower_name else "Vitest")
            elif lower_name.startswith((".eslintrc", "eslint.config")):
                linters.add("ESLint")
            elif lower_name.startswith((".prettierrc", "prettier.config")):
                linters.add("Prettier")
            elif lower_name in {"ruff.toml", ".ruff.toml", ".flake8"}:
                linters.add("Ruff" if "ruff" in lower_name else "Flake8")

    combined_deps = {d.lower() for d in (all_dependencies | dev_dependencies)}
    frameworks = sorted(
        {
            fw
            for sig, fw in FRAMEWORK_SIGNATURES.items()
            if sig in combined_deps
        }
    )
    for sig, tool_name in TEST_TOOL_SIGNATURES.items():
        if sig in combined_deps:
            test_tools.add(tool_name)
    for sig, linter_name in LINTER_SIGNATURES.items():
        if sig in combined_deps:
            linters.add(linter_name)

    # Determine primary language prioritizing programming languages over markup/config
    code_langs = {k: v for k, v in lang_counts.items() if k not in NON_CODE_LANGUAGES}
    primary_language = (
        max(code_langs.items(), key=lambda kv: kv[1])[0]
        if code_langs
        else (max(lang_counts.items(), key=lambda kv: kv[1])[0] if lang_counts else "Unknown")
    )

    return {
        "repository_name": repo_root.name,
        "primary_language": primary_language,
        "languages": dict(lang_counts.most_common()),
        "frameworks": frameworks,
        "manifests": sorted(set(manifests)),
        "dependencies": sorted(all_dependencies),
        "dev_dependencies": sorted(dev_dependencies),
        "build_tools": sorted(build_tools),
        "test_tools": sorted(test_tools),
        "linters": sorted(linters),
        "declared_commands": declared_commands,
        "ci_configs": sorted(ci_configs),
        "top_level_directories": top_level_dirs,
        "entry_points": sorted(set(entry_points)),
        "test_file_count": len(test_files),
        "test_files_sample": test_files[:25],
        "documentation_files": sorted(docs_files),
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Deterministically detect languages, frameworks, manifests, and tooling in a cloned repo."
    )
    parser.add_argument("repo_path", type=Path, help="Path to cloned repository")
    parser.add_argument("--json", action="store_true", help="Output JSON to stdout")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        profile = detect_repository_stack(args.repo_path)
    except FileNotFoundError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(profile, indent=2))
    else:
        print(f"Primary language: {profile['primary_language']}")
        print(f"Frameworks: {', '.join(profile['frameworks']) or 'None detected'}")
        print(f"Manifests: {', '.join(profile['manifests']) or 'None'}")
        print(f"Test files: {profile['test_file_count']} ({', '.join(profile['test_tools']) or 'None'})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
