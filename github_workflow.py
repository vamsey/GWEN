"""Phase 4.5 guarded local Git & GitHub repository workflows for GWEN.

Safety & reliability contract:
- Uses git.exe directly with shell=False (never force-pushes, never resets --hard, never auto-tags).
- Sanitizes remote URLs so embedded tokens/credentials are never printed or returned.
- Blocks committing forbidden paths (.runtime, .env, *.dpapi, *.pem, *.key) or detected secret values
  without ever printing the raw secret.
- Requires explicit approval disclosing exact repository, sanitized remote URL, branch, files, and message
  before committing or pushing.
- Checks fast-forward divergence before pushing and verifies remote SHA via `git ls-remote` afterward.
"""
from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
from approval import RequiredReview
import re
import subprocess
from typing import Callable
from urllib.parse import urlsplit, urlunsplit

import dev_assistant

NO_WINDOW = 0x08000000 if os.name == "nt" else 0

_SAFE_REMOTE_RE = re.compile(r"^[A-Za-z0-9._-]+$")
_FORBIDDEN_FILE_RE = re.compile(r"(?:^|[\\/])(?:\.runtime|\.env(?:\.|$)|id_rsa$|.*\.dpapi$|.*\.pem$|.*\.key$|.*\.pfx$)", re.I)

_SECRET_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("groq_key", re.compile(r"\bgsk_[A-Za-z0-9_-]{12,}\b")),
    ("openrouter_key", re.compile(r"\bsk-or-[A-Za-z0-9_-]{12,}\b")),
    ("api_key", re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b")),
    ("github_token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{16,}\b|\bgithub_pat_[A-Za-z0-9_]{16,}\b")),
    ("aws_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("private_key", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")),
    ("hardcoded_secret", re.compile(r"(?i)\b(?:password|api[_-]?key|client[_-]?secret|access[_-]?token)\s*[:=]\s*['\"][^'\"]{8,}['\"]")),
)


class GitWorkflowError(RuntimeError):
    """Expected refusal, conflict, or Git error."""


@dataclass(frozen=True)
class SecretFinding:
    path: str
    line: int
    rule: str


@dataclass(frozen=True)
class RepoStatus:
    root: Path
    branch: str
    head_sha: str
    upstream: str
    ahead: int
    behind: int
    remote_url: str
    staged: tuple[str, ...]
    modified: tuple[str, ...]
    untracked: tuple[str, ...]
    conflicted: tuple[str, ...]
    recent_commits: tuple[str, ...]


def sanitize_remote_url(url: str) -> str:
    """Strip embedded user:token@ credentials from HTTPS/SSH-like URLs before display."""
    raw = (url or "").strip()
    if not raw:
        return ""
    if "://" in raw:
        parts = urlsplit(raw)
        if parts.username or parts.password:
            netloc = parts.hostname or ""
            if parts.port:
                netloc += f":{parts.port}"
            return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))
    return raw


def _git(repo_path: Path, *args: str, timeout: float = 25.0, check: bool = True) -> subprocess.CompletedProcess:
    proc = subprocess.run(
        ["git", *args],
        cwd=str(repo_path),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        shell=False,
        timeout=timeout,
        creationflags=NO_WINDOW,
    )
    if check and proc.returncode != 0:
        err = dev_assistant.redact_sensitive((proc.stderr or proc.stdout).strip())
        raise GitWorkflowError(err.splitlines()[-1][:240] if err else f"git {args[0]} failed.")
    return proc


def _ensure_repo(repo_path: Path) -> Path:
    root = Path(repo_path).resolve()
    if not root.is_dir():
        raise GitWorkflowError(f"Repository path does not exist: {root}")
    out = _git(root, "rev-parse", "--show-toplevel")
    return Path(out.stdout.strip()).resolve()


def inspect_repo(repo_path: Path) -> RepoStatus:
    """Read-only inspection of branch, HEAD, upstream, ahead/behind, status, and recent commits."""
    root = _ensure_repo(repo_path)
    branch = _git(root, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    head_proc = _git(root, "rev-parse", "HEAD", check=False)
    head_sha = head_proc.stdout.strip() if head_proc.returncode == 0 else ""

    up_proc = _git(root, "rev-parse", "--abbrev-ref", "@{u}", check=False)
    upstream = up_proc.stdout.strip() if up_proc.returncode == 0 else ""
    ahead = behind = 0
    if upstream and head_sha:
        cnt = _git(root, "rev-list", "--left-right", "--count", f"{upstream}...HEAD", check=False)
        if cnt.returncode == 0:
            parts = cnt.stdout.strip().split()
            if len(parts) == 2:
                behind, ahead = int(parts[0]), int(parts[1])

    rem_proc = _git(root, "remote", "get-url", "origin", check=False)
    remote_url = sanitize_remote_url(rem_proc.stdout) if rem_proc.returncode == 0 else ""

    staged: list[str] = []
    modified: list[str] = []
    untracked: list[str] = []
    conflicted: list[str] = []
    st = _git(root, "status", "--porcelain=v1").stdout
    for line in st.splitlines():
        if len(line) < 3:
            continue
        xy, path_str = line[:2], line[3:].strip()
        if "U" in xy or xy in ("AA", "DD"):
            conflicted.append(path_str)
        elif xy == "??":
            untracked.append(path_str)
        else:
            if xy[0] != " ":
                staged.append(path_str)
            if xy[1] != " ":
                modified.append(path_str)

    log_proc = _git(root, "log", "-n", "5", "--oneline", check=False)
    recent = tuple(log_proc.stdout.splitlines()) if log_proc.returncode == 0 else ()

    return RepoStatus(
        root=root,
        branch=branch,
        head_sha=head_sha,
        upstream=upstream,
        ahead=ahead,
        behind=behind,
        remote_url=remote_url,
        staged=tuple(staged),
        modified=tuple(modified),
        untracked=tuple(untracked),
        conflicted=tuple(conflicted),
        recent_commits=recent,
    )


def diff_summary(repo_path: Path, *, staged: bool = False, max_chars: int = 4000) -> str:
    """Return a redacted unified diff summary."""
    root = _ensure_repo(repo_path)
    args = ("diff", "--staged") if staged else ("diff",)
    out = _git(root, *args).stdout
    return dev_assistant.redact_sensitive(out)[:max_chars]


def _scan_text_lines(rel_path: str, text: str) -> list[SecretFinding]:
    findings: list[SecretFinding] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        for rule_name, pattern in _SECRET_RULES:
            if pattern.search(line):
                findings.append(SecretFinding(path=rel_path, line=lineno, rule=rule_name))
    return findings


def scan_for_secrets(repo_path: Path, rel_paths: list[str] | None = None) -> list[SecretFinding]:
    """Scan specified files (or current staged/modified files) for forbidden paths and secret values."""
    root = _ensure_repo(repo_path)
    targets = rel_paths
    if targets is None:
        status = inspect_repo(root)
        targets = list(dict.fromkeys([*status.staged, *status.modified, *status.untracked]))

    findings: list[SecretFinding] = []
    for raw in targets:
        rel = raw.replace("\\", "/")
        if _FORBIDDEN_FILE_RE.search(rel):
            findings.append(SecretFinding(path=rel, line=0, rule="forbidden_path"))
            continue
        fp = (root / raw).resolve()
        try:
            fp.relative_to(root)
        except ValueError:
            findings.append(SecretFinding(path=rel, line=0, rule="outside_repo"))
            continue
        if fp.is_file() and fp.stat().st_size <= 512_000:
            try:
                content = fp.read_text(encoding="utf-8", errors="ignore")
                findings.extend(_scan_text_lines(rel, content))
            except OSError:
                continue
    return findings


def suggest_commit_message(repo_path: Path, rel_paths: list[str]) -> str:
    """Produce a concise, deterministic commit message from changed paths."""
    if not rel_paths:
        return "Update project files"
    names = [Path(p).name for p in rel_paths]
    if len(names) == 1:
        return f"Update {names[0]}"
    if len(names) <= 3:
        return "Update " + ", ".join(names)
    return f"Update {names[0]} and {len(names) - 1} other files"


def commit_changes(
    repo_path: Path,
    rel_paths: list[str],
    message: str,
    approve: Callable[[list[str]], bool],
    cancel,
) -> dict:
    """Stage reviewed paths, run secret scan, obtain approval, and commit locally."""
    root = _ensure_repo(repo_path)
    if not rel_paths:
        return {"ok": False, "error": "No files selected to commit."}
    clean_msg = (message or "").strip()
    if not clean_msg or "\n" in clean_msg and len(clean_msg) > 500:
        return {"ok": False, "error": "Provide a valid commit message."}

    status = inspect_repo(root)
    if status.conflicted:
        return {"ok": False, "conflict": True, "error": f"Resolve merge conflicts first: {', '.join(status.conflicted)}"}

    # Validate paths stay inside repo
    safe_paths: list[str] = []
    for p in rel_paths:
        if Path(p).is_absolute():
            return {"ok": False, "error": f"Absolute path not allowed: {p}"}
        fp = (root / p).resolve()
        try:
            rel = fp.relative_to(root).as_posix()
        except ValueError:
            return {"ok": False, "error": f"Path escapes repository: {p}"}
        safe_paths.append(rel)

    findings = scan_for_secrets(root, safe_paths)
    if findings:
        summary = ", ".join(f"{f.path}:{f.line} ({f.rule})" for f in findings[:5])
        return {"ok": False, "blocked_secret": True, "findings": findings, "error": f"Commit blocked by secret scan: {summary}"}

    if cancel is not None and cancel.is_set():
        return {"ok": False, "error": "Stopped."}
    if not approve(RequiredReview("commit", [
        f"Commit to {root.name} (branch: {status.branch})",
        f"Files ({len(safe_paths)}): {', '.join(safe_paths)}",
        "Secret scan: 0 findings",
        f"Message: {clean_msg}",
    ])):
        return {"ok": False, "denied": True, "error": "Commit cancelled."}
    if cancel is not None and cancel.is_set():
        return {"ok": False, "error": "Stopped."}

    _git(root, "add", "--", *safe_paths)
    staged_diff = _git(root, "diff", "--staged").stdout
    diff_hits = _scan_text_lines("staged_diff", staged_diff)
    if diff_hits:
        _git(root, "reset", "HEAD", "--", *safe_paths, check=False)
        return {
            "ok": False,
            "blocked_secret": True,
            "findings": diff_hits,
            "error": "Commit aborted: secret detected in staged diff.",
        }

    _git(root, "commit", "-m", clean_msg)
    new_sha = _git(root, "rev-parse", "HEAD").stdout.strip()
    return {"ok": True, "sha": new_sha, "branch": status.branch, "files": safe_paths, "message": clean_msg}


def _remote_branch_sha(root: Path, remote: str, branch: str) -> str:
    proc = _git(root, "ls-remote", remote, f"refs/heads/{branch}", check=False)
    if proc.returncode != 0:
        err = dev_assistant.redact_sensitive((proc.stderr or proc.stdout).strip())
        raise GitWorkflowError(f"Could not inspect remote '{remote}': {err}")
    for line in proc.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[1] == f"refs/heads/{branch}":
            return parts[0]
    return ""


def push_branch(
    repo_path: Path,
    approve: Callable[[list[str]], bool],
    cancel,
    *,
    remote: str = "origin",
    branch: str | None = None,
) -> dict:
    """Fast-forward-only push with secret scan, explicit remote disclosure, and ls-remote SHA readback."""
    root = _ensure_repo(repo_path)
    if not _SAFE_REMOTE_RE.fullmatch(remote or ""):
        return {"ok": False, "error": f"Invalid remote name: {remote}"}

    status = inspect_repo(root)
    if status.conflicted:
        return {"ok": False, "conflict": True, "error": "Resolve merge conflicts before pushing."}
    target_branch = (branch or status.branch).strip()
    if not target_branch or target_branch == "HEAD" or not re.fullmatch(r"[A-Za-z0-9._/-]+", target_branch):
        return {"ok": False, "error": "Cannot push detached or invalid branch."}

    rem_url_proc = _git(root, "remote", "get-url", remote, check=False)
    if rem_url_proc.returncode != 0:
        return {"ok": False, "error": f"Remote '{remote}' is not configured."}
    sanitized_url = sanitize_remote_url(rem_url_proc.stdout)

    # Check remote SHA and verify fast-forward safety (never force-push).
    remote_sha = _remote_branch_sha(root, remote, target_branch)
    if remote_sha:
        # Fetch remote ref locally to evaluate ancestry without touching working tree.
        _git(root, "fetch", remote, f"refs/heads/{target_branch}", check=False)
        anc = _git(root, "merge-base", "--is-ancestor", remote_sha, status.head_sha, check=False)
        if anc.returncode != 0:
            return {
                "ok": False,
                "conflict": True,
                "remote_sha": remote_sha,
                "local_sha": status.head_sha,
                "error": "Remote branch has diverged. Pull/merge first; GWEN never force-pushes.",
            }
        if remote_sha == status.head_sha:
            return {"ok": True, "up_to_date": True, "remote_sha": remote_sha, "local_sha": status.head_sha}

    # Scan unpushed commit diff for secrets
    diff_range = f"{remote_sha}..{status.head_sha}" if remote_sha else status.head_sha
    diff_proc = _git(root, "show", "--format=", diff_range, check=False)
    hits = _scan_text_lines("unpushed_diff", diff_proc.stdout)
    if hits:
        return {
            "ok": False,
            "blocked_secret": True,
            "findings": hits,
            "error": f"Push blocked by secret scan ({hits[0].rule}).",
        }

    if cancel is not None and cancel.is_set():
        return {"ok": False, "error": "Stopped."}
    if not approve(RequiredReview("push", [
        f"Push {root.name} ({target_branch}) -> {remote} ({sanitized_url})",
        f"Local HEAD: {status.head_sha[:12]}  |  Remote: {remote_sha[:12] if remote_sha else '(new branch)'}",
        "Fast-forward verified; secret scan: 0 findings; no force-push.",
    ])):
        return {"ok": False, "denied": True, "error": "Push cancelled. Remote unchanged."}
    if cancel is not None and cancel.is_set():
        return {"ok": False, "error": "Stopped."}

    _git(root, "push", remote, f"HEAD:refs/heads/{target_branch}")
    verified_sha = _remote_branch_sha(root, remote, target_branch)
    ok = verified_sha == status.head_sha
    return {
        "ok": ok,
        "remote": remote,
        "remote_url": sanitized_url,
        "branch": target_branch,
        "local_sha": status.head_sha,
        "remote_sha": verified_sha,
    }
