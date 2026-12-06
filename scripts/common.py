"""Shared utilities, validation contracts, secret redaction, and progress tracking."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

ALLOWED_GITHUB_HOSTS = {"github.com", "www.github.com"}
_SEGMENT_RE = re.compile(r"^[A-Za-z0-9._-]+$")
_FINDING_ID_RE = re.compile(r"^[A-Z]{2,5}-[0-9]{3,}$")

VALID_SKILLS = {
    "repo-discovery",
    "code-quality",
    "bug-detection",
    "security-review",
    "architecture-review",
    "test-analysis",
    "documentation-review",
}
VALID_STATUSES = {"completed", "partial", "failed", "not_applicable"}
VALID_SEVERITIES = {"critical", "high", "medium", "low", "informational"}
VALID_CONFIDENCES = {"high", "medium", "low"}

SEVERITY_ORDER = {
    "critical": 0,
    "high": 1,
    "medium": 2,
    "low": 3,
    "informational": 4,
}

PIPELINE_STAGES = [
    ("repository_cloning", "Repository cloning"),
    ("repository_discovery", "Repository discovery"),
    ("code_quality_analysis", "Code quality analysis"),
    ("bug_detection", "Bug detection"),
    ("security_review", "Security review"),
    ("architecture_review", "Architecture review"),
    ("test_analysis", "Test analysis"),
    ("documentation_review", "Documentation review"),
    ("report_generation", "Report generation"),
]

_SECRET_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"(gh[pousr]_[A-Za-z0-9_]{20,})"), "[REDACTED_GITHUB_TOKEN]"),
    (re.compile(r"(github_pat_[A-Za-z0-9_]{20,})"), "[REDACTED_GITHUB_PAT]"),
    (re.compile(r"(sk-[A-Za-z0-9_-]{20,})"), "[REDACTED_API_KEY]"),
    (re.compile(r"(AKIA[0-9A-Z]{16})"), "[REDACTED_AWS_KEY]"),
    (
        re.compile(
            r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"
        ),
        "[REDACTED_PRIVATE_KEY]",
    ),
    (
        re.compile(
            r"(?i)\b(password|passwd|secret|api_key|apikey|token|access_token|private_key)(\s*[:=]\s*)(['\"]?)(?!\[REDACTED)([^'\"\s,;]{6,})\3"
        ),
        r"\1\2\3[REDACTED]\3",
    ),
    (
        re.compile(r"(?i)(Authorization\s*:\s*Bearer\s+)([A-Za-z0-9._\-+/=]{8,})"),
        r"\1[REDACTED]",
    ),
]


def utc_now_iso() -> str:
    """Return an ISO-8601 UTC timestamp without microseconds."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def redact_secrets(text: str) -> str:
    """Mask common token, key, and credential patterns in text output."""
    if not text:
        return text
    redacted = text
    for pattern, replacement in _SECRET_PATTERNS:
        redacted = pattern.sub(replacement, redacted)
    return redacted


@dataclass(frozen=True)
class GitHubRepoRef:
    """Validated and normalized GitHub repository reference."""

    owner: str
    repo: str
    canonical_url: str
    clone_url: str

    @property
    def slug(self) -> str:
        return f"{self.owner}__{self.repo}"


def parse_and_validate_github_url(raw_url: str) -> GitHubRepoRef:
    """Validate that raw_url is a safe HTTPS GitHub repository URL."""
    if not isinstance(raw_url, str) or not raw_url.strip():
        raise ValueError("Repository URL must be a non-empty string.")

    cleaned = raw_url.strip()
    if ".." in cleaned or "\\" in cleaned:
        raise ValueError("Repository URL contains unsafe path traversal characters.")

    parsed = urlparse(cleaned)
    if parsed.scheme != "https":
        raise ValueError(
            f"Unsupported URL scheme '{parsed.scheme}'. Only 'https://' GitHub URLs are allowed."
        )
    if parsed.username or parsed.password:
        raise ValueError("Embedded credentials in repository URLs are not allowed.")
    if parsed.port is not None:
        raise ValueError("Custom ports are not allowed in GitHub repository URLs.")
    if (parsed.hostname or "").lower() not in ALLOWED_GITHUB_HOSTS:
        raise ValueError(
            f"Host '{parsed.hostname}' is not allowed. Only github.com repositories are supported."
        )
    if parsed.query or parsed.fragment:
        raise ValueError("Query strings and fragments are not allowed in repository URLs.")

    parts = [p for p in parsed.path.split("/") if p]
    if len(parts) != 2:
        raise ValueError(
            "GitHub URL must point to a repository root: https://github.com/<owner>/<repo>"
        )

    owner, repo = parts[0], parts[1]
    if repo.endswith(".git"):
        repo = repo[:-4]

    if not owner or not repo:
        raise ValueError("Both owner and repository name must be non-empty.")
    if owner in {".", ".."} or repo in {".", ".."}:
        raise ValueError("Invalid owner or repository name.")
    if not _SEGMENT_RE.match(owner) or not _SEGMENT_RE.match(repo):
        raise ValueError("Repository owner or name contains unsupported characters.")

    canonical = f"https://github.com/{owner}/{repo}"
    return GitHubRepoRef(
        owner=owner,
        repo=repo,
        canonical_url=canonical,
        clone_url=f"{canonical}.git",
    )


@dataclass
class StageProgress:
    """Status entry for one pipeline stage."""

    stage: str
    label: str
    status: str = "pending"
    detail: str = ""
    updated_at: str = field(default_factory=utc_now_iso)


class ProgressTracker:
    """Tracks and optionally emits live progress for all pipeline stages."""

    def __init__(self, on_update: Callable[[StageProgress], None] | None = None) -> None:
        self._stages: dict[str, StageProgress] = {
            stage_id: StageProgress(stage=stage_id, label=label)
            for stage_id, label in PIPELINE_STAGES
        }
        self._on_update = on_update

    def update(self, stage: str, status: str, detail: str = "") -> None:
        if stage not in self._stages:
            raise ValueError(f"Unknown pipeline stage: {stage}")
        if status not in {"pending", "running", "completed", "failed", "skipped", "partial"}:
            raise ValueError(f"Invalid stage status: {status}")

        entry = self._stages[stage]
        entry.status = status
        entry.detail = detail
        entry.updated_at = utc_now_iso()
        if self._on_update is not None:
            self._on_update(entry)

    def to_list(self) -> list[dict[str, str]]:
        return [
            {
                "stage": entry.stage,
                "status": entry.status,
                "detail": entry.detail,
                "updated_at": entry.updated_at,
            }
            for entry in self._stages.values()
        ]


def validate_skill_result(data: dict[str, Any]) -> list[str]:
    """Validate a skill analysis dictionary against the expected contract.

    Returns a list of human-readable error strings (empty when valid).
    """
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["Skill result must be a JSON object."]

    required_top = {"skill", "status", "findings", "limitations", "metrics", "tools_executed"}
    missing = required_top - set(data.keys())
    if missing:
        errors.append(f"Missing required keys: {sorted(missing)}")

    allowed_top = required_top | {"summary", "score", "score_rationale"}
    extra = set(data.keys()) - allowed_top
    if extra:
        errors.append(f"Unexpected top-level keys: {sorted(extra)}")

    if data.get("skill") not in VALID_SKILLS:
        errors.append(f"Invalid skill name: {data.get('skill')!r}")
    if data.get("status") not in VALID_STATUSES:
        errors.append(f"Invalid status: {data.get('status')!r}")

    score = data.get("score")
    if score is not None:
        if isinstance(score, bool) or not isinstance(score, (int, float)) or not (0 <= score <= 100):
            errors.append(f"Score must be null or a number in [0, 100], got {score!r}")

    findings = data.get("findings")
    if not isinstance(findings, list):
        errors.append("'findings' must be a list.")
    else:
        for idx, item in enumerate(findings):
            if not isinstance(item, dict):
                errors.append(f"findings[{idx}] must be an object.")
                continue
            req_f = {"id", "title", "severity", "file", "description", "recommendation", "confidence"}
            missing_f = req_f - set(item.keys())
            if missing_f:
                errors.append(f"findings[{idx}] missing keys: {sorted(missing_f)}")
            fid = item.get("id", "")
            if not isinstance(fid, str) or not _FINDING_ID_RE.match(fid):
                errors.append(f"findings[{idx}].id invalid: {fid!r}")
            if item.get("severity") not in VALID_SEVERITIES:
                errors.append(f"findings[{idx}].severity invalid: {item.get('severity')!r}")
            if item.get("confidence") not in VALID_CONFIDENCES:
                errors.append(f"findings[{idx}].confidence invalid: {item.get('confidence')!r}")
            line = item.get("line")
            if line is not None and (isinstance(line, bool) or not isinstance(line, int) or line < 1):
                errors.append(f"findings[{idx}].line must be positive integer or null: {line!r}")

    if not isinstance(data.get("limitations"), list):
        errors.append("'limitations' must be a list.")
    if not isinstance(data.get("metrics"), dict):
        errors.append("'metrics' must be an object.")
    if not isinstance(data.get("tools_executed"), list):
        errors.append("'tools_executed' must be a list.")

    return errors


def load_json_file(path: Path) -> Any:
    """Read and parse a UTF-8 JSON file."""
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def write_json_file(path: Path, payload: Any) -> None:
    """Write formatted UTF-8 JSON to disk, creating parent directories."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
