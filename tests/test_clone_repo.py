"""Tests for GitHub URL validation and safe repository cloning."""

from __future__ import annotations

import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

from scripts.clone_repo import CloneError, clone_github_repository, inspect_existing_repository
from scripts.common import parse_and_validate_github_url


@pytest.mark.parametrize(
    ("raw_url", "expected_owner", "expected_repo", "expected_canonical"),
    [
        ("https://github.com/expressjs/express", "expressjs", "express", "https://github.com/expressjs/express"),
        ("https://github.com/expressjs/express.git", "expressjs", "express", "https://github.com/expressjs/express"),
        ("https://www.github.com/psf/requests/", "psf", "requests", "https://github.com/psf/requests"),
        ("https://github.com/my-org/my.repo_v2", "my-org", "my.repo_v2", "https://github.com/my-org/my.repo_v2"),
    ],
)
def test_valid_github_urls(raw_url: str, expected_owner: str, expected_repo: str, expected_canonical: str) -> None:
    ref = parse_and_validate_github_url(raw_url)
    assert ref.owner == expected_owner
    assert ref.repo == expected_repo
    assert ref.canonical_url == expected_canonical
    assert ref.clone_url == f"{expected_canonical}.git"


@pytest.mark.parametrize(
    "bad_url",
    [
        "",
        "   ",
        "/local/path/to/repo",
        "C:\\Users\\demo\\repo",
        "file:///tmp/repo",
        "http://github.com/owner/repo",
        "ssh://git@github.com/owner/repo.git",
        "https://user:pass@github.com/owner/repo",
        "https://github.com:443/owner/repo",
        "https://gitlab.com/owner/repo",
        "https://github.com/owner",
        "https://github.com/owner/repo/tree/main",
        "https://github.com/owner/repo?tab=readme",
        "https://github.com/owner/repo#section",
        "https://github.com/../repo",
    ],
)
def test_invalid_github_urls_rejected(bad_url: str) -> None:
    with pytest.raises(ValueError):
        parse_and_validate_github_url(bad_url)


def test_clone_timeout_cleans_up_workspace(tmp_path: Path) -> None:
    def fake_run_git(args, cwd=None, timeout=120):
        # Simulate git creating target directory before timing out
        target = Path(args[-1])
        target.mkdir(parents=True, exist_ok=True)
        (target / "partial.txt").write_text("partial", encoding="utf-8")
        raise subprocess.TimeoutExpired(cmd="git clone", timeout=timeout)

    with patch("scripts.clone_repo._run_git", side_effect=fake_run_git):
        with pytest.raises(CloneError, match="timed out"):
            clone_github_repository("https://github.com/demo/sample", output_dir=tmp_path, timeout_seconds=5)

    assert not (tmp_path / "demo__sample").exists()


def test_clone_size_limit_enforced(tmp_path: Path) -> None:
    def fake_run_git(args, cwd=None, timeout=120):
        if "clone" in args:
            target = Path(args[-1])
            target.mkdir(parents=True, exist_ok=True)
            (target / "big.bin").write_bytes(b"x" * (2 * 1024 * 1024))
            return subprocess.CompletedProcess(args, 0, stdout="", stderr="")
        return subprocess.CompletedProcess(args, 0, stdout="abc123\n", stderr="")

    with patch("scripts.clone_repo._run_git", side_effect=fake_run_git):
        with pytest.raises(CloneError, match="exceeds configured limit"):
            clone_github_repository("https://github.com/demo/large", output_dir=tmp_path, max_size_mb=1.0)

    assert not (tmp_path / "demo__large").exists()


def test_clone_success_records_metadata_and_disables_hooks(tmp_path: Path) -> None:
    captured_args: list[list[str]] = []

    def fake_run_git(args, cwd=None, timeout=120):
        captured_args.append(args)
        if "clone" in args:
            target = Path(args[-1])
            target.mkdir(parents=True, exist_ok=True)
            (target / "app.py").write_text("print('ok')\n", encoding="utf-8")
            return subprocess.CompletedProcess(args, 0, stdout="", stderr="")
        if args == ["rev-parse", "HEAD"]:
            return subprocess.CompletedProcess(args, 0, stdout="deadbeef1234567890\n", stderr="")
        if args == ["rev-parse", "--abbrev-ref", "HEAD"]:
            return subprocess.CompletedProcess(args, 0, stdout="main\n", stderr="")
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    with patch("scripts.clone_repo._run_git", side_effect=fake_run_git):
        meta = clone_github_repository("https://github.com/demo/app", output_dir=tmp_path)

    assert meta.owner == "demo"
    assert meta.name == "app"
    assert meta.branch == "main"
    assert meta.commit_sha == "deadbeef1234567890"
    assert meta.file_count == 1
    clone_cmd = captured_args[0]
    assert "protocol.file.allow=never" in clone_cmd
    assert "core.symlinks=false" in clone_cmd
    assert any(arg.startswith("core.hooksPath=") for arg in clone_cmd)


def test_inspect_existing_local_git_repo(tmp_path: Path) -> None:
    repo = tmp_path / "sample-repo"
    repo.mkdir()
    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=repo, check=True, capture_output=True)
    (repo / "main.py").write_text("def hello():\n    return 'world'\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=repo, check=True, capture_output=True)

    meta = inspect_existing_repository(repo)
    assert meta.name == "sample-repo"
    assert len(meta.commit_sha) >= 7
    assert meta.file_count == 1
