"""Safe, isolated GitHub repository cloning and metadata extraction."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

from scripts.common import GitHubRepoRef, parse_and_validate_github_url, utc_now_iso

DEFAULT_REPOS_DIR = Path("input") / "repositories"
DEFAULT_TIMEOUT_SECONDS = 120
DEFAULT_MAX_SIZE_MB = 500.0


class CloneError(RuntimeError):
    """Raised when repository cloning or validation fails."""


@dataclass(frozen=True)
class ClonedRepositoryMetadata:
    """Metadata recorded immediately after safe cloning."""

    name: str
    owner: str
    url: str
    branch: str
    commit_sha: str
    analyzed_at: str
    local_path: str
    size_mb: float
    file_count: int


def _remove_readonly(func, path: str, _exc_info) -> None:
    """Handle read-only git pack files on Windows when cleaning up directories."""
    os.chmod(path, stat.S_IWRITE)
    func(path)


def _safe_rmtree(path: Path) -> None:
    if path.exists():
        shutil.rmtree(path, onexc=_remove_readonly)


def compute_workspace_stats(repo_dir: Path) -> tuple[float, int]:
    """Compute repository size in MB (including .git) and tracked/working file count (excluding .git)."""
    total_bytes = 0
    file_count = 0
    for root, dirs, files in os.walk(repo_dir):
        root_path = Path(root)
        in_git = ".git" in root_path.parts
        for fname in files:
            fpath = root_path / fname
            try:
                if not fpath.is_symlink():
                    total_bytes += fpath.stat().st_size
            except OSError:
                continue
            if not in_git:
                file_count += 1
        if ".git" in dirs:
            # Count .git bytes for disk limit, but exclude from source file_count
            pass
    size_mb = round(total_bytes / (1024 * 1024), 2)
    return size_mb, file_count


def _run_git(
    args: list[str],
    cwd: Path | None = None,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_ASKPASS"] = "echo"
    return subprocess.run(
        ["git", *args],
        cwd=str(cwd) if cwd else None,
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def clone_github_repository(
    repo_url: str,
    output_dir: Path = DEFAULT_REPOS_DIR,
    branch: str | None = None,
    depth: int = 1,
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
    max_size_mb: float = DEFAULT_MAX_SIZE_MB,
    overwrite: bool = False,
) -> ClonedRepositoryMetadata:
    """Validate a GitHub URL and clone it safely into an isolated directory."""
    ref: GitHubRepoRef = parse_and_validate_github_url(repo_url)

    output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    target_dir = (output_dir / ref.slug).resolve()

    if target_dir.parent != output_dir:
        raise CloneError("Resolved target directory escapes output directory.")

    if target_dir.exists():
        if overwrite:
            _safe_rmtree(target_dir)
        else:
            raise CloneError(
                f"Target directory already exists: {target_dir}. Pass --overwrite to replace it."
            )

    if depth < 1:
        raise ValueError("Clone depth must be >= 1.")

    # Use an empty temporary hooks directory so repository hooks can never execute.
    with tempfile.TemporaryDirectory(prefix="empty_hooks_") as empty_hooks:
        clone_args = [
            "-c",
            f"core.hooksPath={empty_hooks}",
            "-c",
            "protocol.file.allow=never",
            "-c",
            "core.symlinks=false",
            "clone",
            "--depth",
            str(depth),
            "--single-branch",
        ]
        if branch:
            clone_args.extend(["--branch", branch])
        clone_args.extend([ref.clone_url, str(target_dir)])

        try:
            proc = _run_git(clone_args, timeout=timeout_seconds)
        except subprocess.TimeoutExpired as exc:
            _safe_rmtree(target_dir)
            raise CloneError(
                f"Git clone timed out after {timeout_seconds}s for {ref.canonical_url}."
            ) from exc
        except FileNotFoundError as exc:
            raise CloneError("Git executable was not found on PATH.") from exc

    if proc.returncode != 0:
        _safe_rmtree(target_dir)
        stderr = (proc.stderr or "").strip()
        raise CloneError(f"Git clone failed for {ref.canonical_url}: {stderr}")

    size_mb, file_count = compute_workspace_stats(target_dir)
    if size_mb > max_size_mb:
        _safe_rmtree(target_dir)
        raise CloneError(
            f"Repository size ({size_mb} MB) exceeds configured limit of {max_size_mb} MB."
        )

    sha_proc = _run_git(["rev-parse", "HEAD"], cwd=target_dir, timeout=15)
    branch_proc = _run_git(["rev-parse", "--abbrev-ref", "HEAD"], cwd=target_dir, timeout=15)

    commit_sha = (sha_proc.stdout or "").strip() or "unknown"
    resolved_branch = (branch_proc.stdout or "").strip() or (branch or "unknown")

    return ClonedRepositoryMetadata(
        name=ref.repo,
        owner=ref.owner,
        url=ref.canonical_url,
        branch=resolved_branch,
        commit_sha=commit_sha,
        analyzed_at=utc_now_iso(),
        local_path=str(target_dir),
        size_mb=size_mb,
        file_count=file_count,
    )


def inspect_existing_repository(repo_dir: Path, repo_url: str | None = None) -> ClonedRepositoryMetadata:
    """Extract metadata from an already-cloned local Git repository without network calls."""
    resolved = repo_dir.resolve()
    if not resolved.is_dir():
        raise CloneError(f"Repository path does not exist: {resolved}")

    sha_proc = _run_git(["rev-parse", "HEAD"], cwd=resolved, timeout=15)
    branch_proc = _run_git(["rev-parse", "--abbrev-ref", "HEAD"], cwd=resolved, timeout=15)
    remote_proc = _run_git(["config", "--get", "remote.origin.url"], cwd=resolved, timeout=15)

    commit_sha = (sha_proc.stdout or "").strip() if sha_proc.returncode == 0 else "unknown"
    branch = (branch_proc.stdout or "").strip() if branch_proc.returncode == 0 else "unknown"
    origin_url = repo_url or ((remote_proc.stdout or "").strip() if remote_proc.returncode == 0 else "")

    owner = "local"
    name = resolved.name
    canonical_url = origin_url or f"local://{resolved.name}"
    if origin_url.startswith("https://"):
        try:
            ref = parse_and_validate_github_url(origin_url)
            owner = ref.owner
            name = ref.repo
            canonical_url = ref.canonical_url
        except ValueError:
            pass

    size_mb, file_count = compute_workspace_stats(resolved)
    return ClonedRepositoryMetadata(
        name=name,
        owner=owner,
        url=canonical_url,
        branch=branch,
        commit_sha=commit_sha,
        analyzed_at=utc_now_iso(),
        local_path=str(resolved),
        size_mb=size_mb,
        file_count=file_count,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Safely validate and clone a public GitHub repository into an isolated workspace."
    )
    parser.add_argument("url", help="Public GitHub repository URL (https://github.com/owner/repo)")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_REPOS_DIR,
        help="Parent directory for isolated clones (default: input/repositories)",
    )
    parser.add_argument("--branch", default=None, help="Optional branch or tag to clone")
    parser.add_argument("--depth", type=int, default=1, help="Git shallow clone depth (default: 1)")
    parser.add_argument(
        "--timeout",
        type=int,
        default=DEFAULT_TIMEOUT_SECONDS,
        help="Clone timeout in seconds (default: 120)",
    )
    parser.add_argument(
        "--max-size-mb",
        type=float,
        default=DEFAULT_MAX_SIZE_MB,
        help="Maximum allowed repository size in MB (default: 500)",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Replace existing cloned workspace directory if present",
    )
    parser.add_argument("--json", action="store_true", help="Print JSON metadata to stdout")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        metadata = clone_github_repository(
            repo_url=args.url,
            output_dir=args.output_dir,
            branch=args.branch,
            depth=args.depth,
            timeout_seconds=args.timeout,
            max_size_mb=args.max_size_mb,
            overwrite=args.overwrite,
        )
    except (ValueError, CloneError) as exc:
        if args.json:
            print(json.dumps({"error": str(exc)}), file=sys.stderr)
        else:
            print(f"[ERROR] {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(asdict(metadata), indent=2))
    else:
        print(f"Cloned {metadata.owner}/{metadata.name} ({metadata.branch} @ {metadata.commit_sha[:12]})")
        print(f"Workspace: {metadata.local_path} ({metadata.file_count} files, {metadata.size_mb} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
