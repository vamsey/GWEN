"""Phase 4.5 developer assistance for Java, Spring Boot, Maven, Gradle, and local IDEs.

Safety & reliability contract:
- Uses strictly allowlisted build/test profiles with shell=False (never arbitrary shell commands).
- Redacts secrets, tokens, passwords, and user home usernames before summarizing diagnostics.
- Requires explicit approval before launching IDEs, running builds/tests, patching files, or starting services.
- Patch preview enforces an exact unique match so unrelated user edits are preserved; rollback refuses
  to overwrite concurrent changes unless forced.
- ManagedService tracks its own spawned PID and kills only that process tree on stop/cancel.
"""
from __future__ import annotations

from dataclasses import dataclass
import difflib
import glob
import hashlib
import os
from pathlib import Path
from approval import RequiredReview
import re
import shutil
import socket
import subprocess
import threading
import time
from typing import Callable
import urllib.error
import urllib.request

import browser_control
import task_context

NO_WINDOW = 0x08000000 if os.name == "nt" else 0
CREATE_NEW_PROCESS_GROUP = 0x00000200 if os.name == "nt" else 0

_SYSTEM_DIR_MARKERS = ("\\windows\\", "\\program files", "\\system32", "\\syswow64")

BUILD_FILES = frozenset({
    "pom.xml",
    "build.gradle",
    "build.gradle.kts",
    "settings.gradle",
    "settings.gradle.kts",
})

_FORBIDDEN_PATCH_PARTS = frozenset({".git", ".runtime", ".env"})
_FORBIDDEN_PATCH_SUFFIXES = (".dpapi", ".pem", ".key", ".pfx", ".p12")

_TEST_TARGET_RE = re.compile(r"^[A-Za-z0-9_$.#]+$")

ALLOWLISTED_PROFILES: dict[str, dict[str, tuple[str, ...]]] = {
    "maven": {
        "compile": ("test-compile",),
        "test": ("test",),
        "targeted_test": ("test",),
        "verify": ("verify",),
        "package_skip_tests": ("package", "-DskipTests"),
        "spring_boot_run": ("spring-boot:run",),
    },
    "gradle": {
        "compile": ("testClasses",),
        "test": ("test",),
        "targeted_test": ("test",),
        "verify": ("check",),
        "spring_boot_run": ("bootRun",),
    },
}

_REDACT_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----"), "[REDACTED_PRIVATE_KEY]"),
    (re.compile(r"\bgsk_[A-Za-z0-9_-]{12,}\b"), "[REDACTED_GROQ_KEY]"),
    (re.compile(r"\bsk-or-[A-Za-z0-9_-]{12,}\b"), "[REDACTED_OPENROUTER_KEY]"),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"), "[REDACTED_API_KEY]"),
    (re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{16,}\b"), "[REDACTED_GITHUB_TOKEN]"),
    (re.compile(r"\bgithub_pat_[A-Za-z0-9_]{16,}\b"), "[REDACTED_GITHUB_TOKEN]"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "[REDACTED_AWS_KEY]"),
    (re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{10,}"), "Bearer [REDACTED_TOKEN]"),
    (re.compile(r"(?i)(jdbc:[^\s;]+password=)[^;&\s\"']+"), r"\1[REDACTED]"),
    (re.compile(r"(?i)(\b(?:password|passwd|pwd|secret|api[_-]?key|access[_-]?token|auth[_-]?token)\s*[:=]\s*['\"]?)([^\s'\";,]+)"), r"\1[REDACTED]"),
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "[REDACTED_EMAIL]"),
    (re.compile(r"(?i)([A-Za-z]:\\Users\\)[^\\/\s\"']+"), r"\1<user>"),
)

_COMPILER_ERROR_RE = re.compile(r"([A-Za-z0-9_./\\-]+\.java:(?:\[\d+,\d+\]|\d+: error:).*)", re.I)
_EXCEPTION_RE = re.compile(r"\b([a-zA-Z0-9_.]*(?:Exception|Error|Failure)(?::\s*[^\r\n]{0,200})?)")
_SUREFIRE_FAIL_RE = re.compile(r"^\s*(?:\[ERROR\]\s+)?([A-Za-z0-9_$.]+#[A-Za-z0-9_]+|[A-Za-z0-9_$.]+\.[A-Za-z0-9_]+:\d+)\s+.*(?:expected:|==>|\bAssertion|Exception|Error|FAILED)", re.I | re.M)
_ASSERTION_RE = re.compile(r"(expected:\s*<[^>]*>\s*but was:\s*<[^>]*>)", re.I)
_SPRING_FAIL_RE = re.compile(
    r"APPLICATION FAILED TO START[\s\S]*?(?:Description:\s*([\s\S]*?))?(?:Action:\s*([\s\S]*?))?(?:\n\s*\n|$)",
    re.I,
)


class DevError(RuntimeError):
    """Expected refusal, validation, or tool-missing error in dev_assistant."""


@dataclass(frozen=True)
class ProjectInfo:
    root: Path
    name: str
    is_git_repo: bool
    build_system: str
    is_spring_boot: bool
    build_file: Path | None
    build_executable: Path | None


@dataclass(frozen=True)
class DiagnosticSummary:
    redacted_excerpt: str
    compiler_errors: tuple[str, ...]
    exceptions: tuple[str, ...]
    failing_tests: tuple[str, ...]
    spring_failure_description: str
    spring_failure_action: str
    root_cause_explanation: str


@dataclass(frozen=True)
class BuildResult:
    ok: bool
    exit_code: int
    profile: str
    command: tuple[str, ...]
    redacted_output: str
    diagnostics: DiagnosticSummary
    duration_s: float


@dataclass(frozen=True)
class FilePatch:
    relative_path: str
    old_text: str
    new_text: str
    reason: str


@dataclass(frozen=True)
class PatchPreview:
    relative_path: str
    diff: str
    is_build_file: bool
    original_sha256: str


@dataclass(frozen=True)
class PatchRecord:
    relative_path: str
    backup_content: str
    original_sha256: str
    patched_sha256: str


def _is_system_dir(path: Path) -> bool:
    norm = os.path.normcase(str(path.resolve()))
    return any(m in norm for m in _SYSTEM_DIR_MARKERS)


def _find_maven(root: Path) -> Path | None:
    wrapper = root / ("mvnw.cmd" if os.name == "nt" else "mvnw")
    if wrapper.is_file():
        return wrapper
    found = shutil.which("mvn.cmd" if os.name == "nt" else "mvn") or shutil.which("mvn")
    if found:
        return Path(found)
    if os.name == "nt":
        candidates = sorted(
            glob.glob(r"C:\Program Files\JetBrains\IntelliJ IDEA*\plugins\maven\lib\maven3\bin\mvn.cmd"),
            reverse=True,
        )
        for c in candidates:
            p = Path(c)
            if p.is_file():
                return p
    return None


def _find_gradle(root: Path) -> Path | None:
    wrapper = root / ("gradlew.bat" if os.name == "nt" else "gradlew")
    if wrapper.is_file():
        return wrapper
    found = shutil.which("gradle.bat" if os.name == "nt" else "gradle") or shutil.which("gradle")
    return Path(found) if found else None


def find_ide(ide: str) -> Path | None:
    """Locate VS Code or IntelliJ IDEA without hardcoding a single user or minor version."""
    key = (ide or "").strip().lower()
    if key in ("vs code", "vscode", "code"):
        found = shutil.which("code.cmd") or shutil.which("code")
        if found:
            return Path(found)
        local = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Microsoft VS Code" / "bin" / "code.cmd"
        return local if local.is_file() else None
    if key in ("intellij", "intellij idea", "idea"):
        found = shutil.which("idea64.exe") or shutil.which("idea")
        if found:
            return Path(found)
        for pattern in (
            r"C:\Program Files\JetBrains\IntelliJ IDEA*\bin\idea64.exe",
            str(Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "IntelliJ IDEA*" / "bin" / "idea64.exe"),
        ):
            hits = sorted(glob.glob(pattern), reverse=True)
            for h in hits:
                p = Path(h)
                if p.is_file():
                    return p
        return None
    return None


def resolve_project(path: str | Path | None = None, *, box=None) -> ProjectInfo:
    """Resolve and verify an approved project directory, build system, and Git repo flag."""
    if path is not None:
        folder = Path(path).resolve()
    else:
        folder = task_context.project_folder(box).resolve()

    if not folder.is_dir():
        raise DevError(f"Project folder does not exist: {folder}")
    if _is_system_dir(folder):
        raise DevError("Refused to target a protected system directory.")

    is_git = (folder / ".git").exists()
    pom = folder / "pom.xml"
    gradle_groovy = folder / "build.gradle"
    gradle_kts = folder / "build.gradle.kts"

    if pom.is_file():
        content = pom.read_text(encoding="utf-8", errors="replace")
        return ProjectInfo(
            root=folder,
            name=folder.name,
            is_git_repo=is_git,
            build_system="maven",
            is_spring_boot="spring-boot" in content.lower(),
            build_file=pom,
            build_executable=_find_maven(folder),
        )
    gradle_file = gradle_kts if gradle_kts.is_file() else (gradle_groovy if gradle_groovy.is_file() else None)
    if gradle_file is not None:
        content = gradle_file.read_text(encoding="utf-8", errors="replace")
        return ProjectInfo(
            root=folder,
            name=folder.name,
            is_git_repo=is_git,
            build_system="gradle",
            is_spring_boot="spring-boot" in content.lower() or "org.springframework.boot" in content.lower(),
            build_file=gradle_file,
            build_executable=_find_gradle(folder),
        )
    if (folder / "pyproject.toml").is_file() or (folder / "requirements.txt").is_file():
        return ProjectInfo(
            root=folder,
            name=folder.name,
            is_git_repo=is_git,
            build_system="python",
            is_spring_boot=False,
            build_file=folder / "pyproject.toml" if (folder / "pyproject.toml").is_file() else folder / "requirements.txt",
            build_executable=None,
        )
    return ProjectInfo(
        root=folder,
        name=folder.name,
        is_git_repo=is_git,
        build_system="unknown",
        is_spring_boot=False,
        build_file=None,
        build_executable=None,
    )


def open_workspace(
    project: ProjectInfo,
    ide: str,
    approve: Callable[[list[str]], bool],
    cancel,
) -> dict:
    """Open an approved project directory in IntelliJ IDEA or VS Code (shell=False)."""
    key = (ide or "").strip().lower()
    if key in ("vscode", "code"):
        key = "vs code"
    elif key in ("intellij idea", "idea"):
        key = "intellij"
    if key not in ("vs code", "intellij"):
        return {"ok": False, "error": f"Unsupported IDE: {ide}"}
    if not project.root.is_dir() or _is_system_dir(project.root):
        return {"ok": False, "error": "Project directory is missing or protected."}
    exe = find_ide(key)
    if exe is None:
        return {"ok": False, "error": f"{key} executable was not found on this PC."}
    label = "IntelliJ IDEA" if key == "intellij" else "VS Code"
    if cancel is not None and cancel.is_set():
        return {"ok": False, "error": "Stopped."}
    if not approve([f"Open {project.root} in {label}"]):
        return {"ok": False, "error": "Cancelled."}
    if cancel is not None and cancel.is_set():
        return {"ok": False, "error": "Stopped."}
    proc = subprocess.Popen(
        [str(exe), str(project.root)],
        cwd=str(project.root),
        shell=False,
        creationflags=NO_WINDOW if key == "vs code" else 0,
    )
    return {"ok": True, "ide": label, "path": str(project.root), "pid": proc.pid}


def redact_sensitive(text: str) -> str:
    """Redact credentials, tokens, private keys, emails, and Windows usernames locally."""
    out = text or ""
    for pattern, replacement in _REDACT_PATTERNS:
        out = pattern.sub(replacement, out)
    return out


def analyze_diagnostics(raw_output: str, *, max_excerpt_lines: int = 40) -> DiagnosticSummary:
    """Redact and parse Java compiler errors, exceptions, failing tests, and Spring Boot failures."""
    redacted = redact_sensitive(raw_output or "")
    compiler_errors = tuple(dict.fromkeys(m.strip() for m in _COMPILER_ERROR_RE.findall(redacted)))[:8]
    exceptions = tuple(dict.fromkeys(m.strip() for m in _EXCEPTION_RE.findall(redacted)))[:8]
    failing_tests = tuple(dict.fromkeys(m.strip() for m in _SUREFIRE_FAIL_RE.findall(redacted)))[:10]
    assertions = _ASSERTION_RE.findall(redacted)

    spring_desc = ""
    spring_action = ""
    m_spring = _SPRING_FAIL_RE.search(redacted)
    if m_spring:
        spring_desc = re.sub(r"\s+", " ", (m_spring.group(1) or "")).strip()[:400]
        spring_action = re.sub(r"\s+", " ", (m_spring.group(2) or "")).strip()[:400]

    # Build concise failure excerpt around diagnostic keywords (pattern adapted from Jarvis github_tools._failure_excerpt).
    lines = redacted.splitlines()
    keep: set[int] = set()
    kw = re.compile(r"(error|fail|exception|assert|expected:|application failed to start|caused by)", re.I)
    for idx, ln in enumerate(lines):
        if kw.search(ln):
            keep.update(range(max(0, idx - 1), min(len(lines), idx + 3)))
    excerpt_lines = [lines[i][:240] for i in sorted(keep)][:max_excerpt_lines]
    if not excerpt_lines:
        excerpt_lines = [ln[:240] for ln in lines[-max_excerpt_lines:]]
    excerpt = "\n".join(excerpt_lines)

    # Concise root-cause explanation
    parts: list[str] = []
    if spring_desc:
        parts.append(f"Spring Boot failed to start: {spring_desc}")
        if spring_action:
            parts.append(f"Suggested action: {spring_action}")
    elif compiler_errors:
        parts.append(f"Java compilation failed: {compiler_errors[0]}")
    elif assertions:
        who = f" in {failing_tests[0]}" if failing_tests else ""
        parts.append(f"Test assertion failed{who}: {assertions[0]}")
    elif failing_tests:
        parts.append(f"Failing test(s): {', '.join(failing_tests[:3])}")
    elif exceptions:
        parts.append(f"Runtime exception observed: {exceptions[0]}")
    else:
        parts.append("No specific Java/Spring failure signature detected.")

    return DiagnosticSummary(
        redacted_excerpt=excerpt,
        compiler_errors=compiler_errors,
        exceptions=exceptions,
        failing_tests=failing_tests,
        spring_failure_description=spring_desc,
        spring_failure_action=spring_action,
        root_cause_explanation=" ".join(parts),
    )


def _kill_process_tree(pid: int) -> None:
    if not pid:
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/PID", str(pid), "/T", "/F"],
            capture_output=True,
            shell=False,
            creationflags=NO_WINDOW,
            timeout=10,
        )
    else:
        try:
            os.kill(pid, 15)
        except OSError:
            pass


def _build_command(
    project: ProjectInfo,
    profile: str,
    *,
    target_test: str = "",
    port: int | None = None,
    offline: bool = False,
) -> list[str]:
    profiles = ALLOWLISTED_PROFILES.get(project.build_system)
    if not profiles or profile not in profiles:
        raise DevError(f"Profile '{profile}' is not allowlisted for build system '{project.build_system}'.")
    if project.build_executable is None or not project.build_executable.is_file():
        raise DevError(f"Build tool executable for '{project.build_system}' was not found.")
    if project.build_file is None or not project.build_file.is_file():
        raise DevError(f"Build file for '{project.build_system}' is missing.")

    cmd = [str(project.build_executable)]
    if project.build_system == "maven":
        cmd.append("-B")
        if offline:
            cmd.append("-o")
        cmd.extend(profiles[profile])
        if profile == "targeted_test":
            if not target_test or not _TEST_TARGET_RE.fullmatch(target_test):
                raise DevError("Invalid targeted test selector.")
            cmd.append(f"-Dtest={target_test}")
        if profile == "spring_boot_run" and port is not None:
            if not (1024 <= int(port) <= 65535):
                raise DevError("Port must be between 1024 and 65535.")
            cmd.append(f"-Dspring-boot.run.arguments=--server.port={int(port)}")
    elif project.build_system == "gradle":
        if offline:
            cmd.append("--offline")
        cmd.extend(profiles[profile])
        if profile == "targeted_test":
            if not target_test or not _TEST_TARGET_RE.fullmatch(target_test):
                raise DevError("Invalid targeted test selector.")
            cmd.extend(["--tests", target_test])
        if profile == "spring_boot_run" and port is not None:
            if not (1024 <= int(port) <= 65535):
                raise DevError("Port must be between 1024 and 65535.")
            cmd.append(f"--args=--server.port={int(port)}")
    return cmd


def run_build(
    project: ProjectInfo,
    profile: str,
    approve: Callable[[list[str]], bool],
    cancel,
    *,
    target_test: str = "",
    offline: bool = False,
    timeout: float = 120.0,
) -> BuildResult:
    """Execute an approved, allowlisted Maven/Gradle profile and return redacted diagnostics."""
    cmd = _build_command(project, profile, target_test=target_test, offline=offline)
    if cancel is not None and cancel.is_set():
        raise DevError("Stopped before running build.")
    if not approve([
        f"Run {project.build_system} '{profile}' in {project.root}",
        f"Command: {' '.join(cmd)}",
    ]):
        raise DevError("Build/test cancelled by user.")
    if cancel is not None and cancel.is_set():
        raise DevError("Stopped before running build.")

    t0 = time.monotonic()
    proc = subprocess.Popen(
        cmd,
        cwd=str(project.root),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        shell=False,
        creationflags=NO_WINDOW | CREATE_NEW_PROCESS_GROUP,
    )
    output_chunks: list[str] = []

    def _drain_stdout() -> None:
        if proc.stdout is None:
            return
        try:
            for line in iter(proc.stdout.readline, ""):
                output_chunks.append(line)
        except Exception:
            pass

    reader = threading.Thread(target=_drain_stdout, daemon=True)
    reader.start()

    timed_out = False
    cancelled = False
    try:
        while proc.poll() is None:
            if cancel is not None and cancel.is_set():
                cancelled = True
                _kill_process_tree(proc.pid)
                break
            if time.monotonic() - t0 >= timeout:
                timed_out = True
                _kill_process_tree(proc.pid)
                break
            time.sleep(0.1)
        reader.join(timeout=5)
        if proc.stdout is not None:
            try:
                proc.stdout.close()
            except Exception:
                pass
    except Exception:
        _kill_process_tree(proc.pid)
    duration = time.monotonic() - t0
    raw = "".join(output_chunks)
    if cancelled:
        raw += "\n[GWEN] Build cancelled."
    elif timed_out:
        raw += f"\n[GWEN] Build timed out after {timeout:.0f}s."
    exit_code = -1 if (cancelled or timed_out) else int(proc.returncode if proc.returncode is not None else -1)
    redacted = redact_sensitive(raw)
    diag = analyze_diagnostics(redacted)
    return BuildResult(
        ok=(exit_code == 0 and not cancelled and not timed_out),
        exit_code=exit_code,
        profile=profile,
        command=tuple(cmd),
        redacted_output=redacted[-8000:],
        diagnostics=diag,
        duration_s=duration,
    )


def _resolve_patch_path(project: ProjectInfo, relative_path: str) -> Path:
    if not relative_path or Path(relative_path).is_absolute():
        raise DevError("Patch path must be a relative path inside the project.")
    target = (project.root / relative_path).resolve()
    try:
        rel = target.relative_to(project.root.resolve())
    except ValueError as exc:
        raise DevError("Refused path traversal outside project root.") from exc
    if any(part.lower() in _FORBIDDEN_PATCH_PARTS for part in rel.parts):
        raise DevError(f"Refused to patch protected path: {rel}")
    if target.name.lower().endswith(_FORBIDDEN_PATCH_SUFFIXES):
        raise DevError(f"Refused to patch sensitive credential file: {target.name}")
    if not target.is_file():
        raise DevError(f"Target file does not exist: {rel}")
    return target


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def preview_patch(project: ProjectInfo, patch: FilePatch) -> PatchPreview:
    """Validate unique replacement inside project root and build a unified diff preview."""
    target = _resolve_patch_path(project, patch.relative_path)
    original = target.read_bytes().decode("utf-8")
    if not patch.old_text:
        raise DevError("Patch old_text must not be empty.")
    count = original.count(patch.old_text)
    if count != 1:
        raise DevError(f"Patch match must be unique (found {count} occurrences in {patch.relative_path}).")
    updated = original.replace(patch.old_text, patch.new_text, 1)
    diff = "".join(
        difflib.unified_diff(
            original.splitlines(keepends=True),
            updated.splitlines(keepends=True),
            fromfile=f"a/{patch.relative_path}",
            tofile=f"b/{patch.relative_path}",
        )
    )
    is_build = target.name.lower() in BUILD_FILES
    return PatchPreview(
        relative_path=patch.relative_path,
        diff=diff,
        is_build_file=is_build,
        original_sha256=_sha256(original),
    )


def apply_patch(
    project: ProjectInfo,
    patch: FilePatch,
    approve: Callable[[list[str]], bool],
    cancel,
) -> PatchRecord:
    """Preview, obtain approval, atomically apply a minimal patch, and return a rollback record."""
    preview = preview_patch(project, patch)
    target = _resolve_patch_path(project, patch.relative_path)
    original = target.read_bytes().decode("utf-8")
    if _sha256(original) != preview.original_sha256:
        raise DevError("File changed during preview.")
    prompt = [
        f"Patch file: {patch.relative_path} ({patch.reason})",
        redact_sensitive(preview.diff),
    ]
    if preview.is_build_file:
        prompt.insert(0, "WARNING: This modifies a build/dependency configuration file.")
    if cancel is not None and cancel.is_set():
        raise DevError("Stopped before applying patch.")
    if not approve(RequiredReview("project edit", prompt)):
        raise DevError("Patch cancelled by user.")
    if cancel is not None and cancel.is_set():
        raise DevError("Stopped before applying patch.")

    # Revalidate original hash so concurrent user edits are never overwritten.
    current = target.read_bytes().decode("utf-8")
    if _sha256(current) != preview.original_sha256:
        raise DevError("File changed before apply; patch aborted to preserve your edits.")
    updated = current.replace(patch.old_text, patch.new_text, 1)
    tmp = target.with_suffix(target.suffix + ".gwen_tmp")
    with tmp.open("xb") as out:
        out.write(updated.encode("utf-8"))
    tmp.replace(target)
    readback = target.read_bytes().decode("utf-8")
    if readback != updated:
        raise DevError("Patch readback mismatch.")
    return PatchRecord(
        relative_path=patch.relative_path,
        backup_content=original,
        original_sha256=preview.original_sha256,
        patched_sha256=_sha256(updated),
    )


def rollback_patch(project: ProjectInfo, record: PatchRecord, *, force: bool = False) -> dict:
    """Restore the pre-patch file content if no concurrent edits conflict."""
    target = _resolve_patch_path(project, record.relative_path)
    current = target.read_bytes().decode("utf-8")
    if not force and _sha256(current) != record.patched_sha256:
        return {
            "ok": False,
            "conflict": True,
            "error": f"{record.relative_path} was modified after patching; rollback refused to preserve edits.",
        }
    tmp = target.with_suffix(target.suffix + ".gwen_rb")
    with tmp.open("xb") as out:
        out.write(record.backup_content.encode("utf-8"))
    tmp.replace(target)
    ok = _sha256(target.read_bytes().decode("utf-8")) == record.original_sha256
    return {"ok": ok, "path": record.relative_path, "restored": ok}


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class ManagedService:
    """Runs a disposable localhost Spring Boot service and stops ONLY the PID GWEN started."""

    def __init__(self) -> None:
        self.proc: subprocess.Popen | None = None
        self.pid: int = 0
        self.port: int = 0
        self.url: str = ""

    def start(
        self,
        project: ProjectInfo,
        approve: Callable[[list[str]], bool],
        cancel,
        *,
        port: int = 0,
        health_path: str = "/api/health",
        offline: bool = False,
        timeout: float = 45.0,
    ) -> dict:
        if self.proc is not None and self.proc.poll() is None:
            return {"ok": False, "error": f"A managed service is already running (PID {self.pid})."}
        chosen_port = _free_port() if port == 0 else int(port)
        if not (1024 <= chosen_port <= 65535):
            return {"ok": False, "error": "Port must be between 1024 and 65535."}
        cmd = _build_command(project, "spring_boot_run", port=chosen_port, offline=offline)
        health_url = f"http://127.0.0.1:{chosen_port}{health_path}"
        if cancel is not None and cancel.is_set():
            return {"ok": False, "error": "Stopped."}
        if not approve([
            f"Start disposable local service for {project.name} on 127.0.0.1:{chosen_port}",
            f"Health check: {health_url}",
        ]):
            return {"ok": False, "error": "Service start cancelled."}
        self.proc = subprocess.Popen(
            cmd,
            cwd=str(project.root),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            shell=False,
            creationflags=NO_WINDOW | CREATE_NEW_PROCESS_GROUP,
        )
        self.pid = self.proc.pid
        self.port = chosen_port
        self.url = f"http://127.0.0.1:{chosen_port}"
        log_tail: list[str] = []

        def _drain_service() -> None:
            if self.proc is None or self.proc.stdout is None:
                return
            try:
                for line in iter(self.proc.stdout.readline, ""):
                    log_tail.append(line)
                    if len(log_tail) > 200:
                        del log_tail[:100]
            except Exception:
                pass

        threading.Thread(target=_drain_service, daemon=True).start()

        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if cancel is not None and cancel.is_set():
                self.stop()
                return {"ok": False, "error": "Cancelled while starting service."}
            if self.proc.poll() is not None:
                time.sleep(0.1)
                diag = analyze_diagnostics("".join(log_tail))
                pid = self.pid
                self.proc = None
                self.pid = 0
                return {
                    "ok": False,
                    "error": diag.root_cause_explanation,
                    "exited_pid": pid,
                }
            try:
                with urllib.request.urlopen(health_url, timeout=2.0) as resp:
                    if resp.status == 200:
                        body = resp.read().decode("utf-8", errors="replace")
                        return {"ok": True, "pid": self.pid, "port": self.port, "url": self.url, "health_body": body}
            except (urllib.error.URLError, TimeoutError, OSError):
                time.sleep(0.35)
        self.stop()
        return {"ok": False, "error": f"Service did not become healthy at {health_url} within {timeout:.0f}s."}

    def verify_in_browser(
        self,
        url: str,
        expected_text: str,
        box,
        *,
        bridge=None,
        cancel=None,
    ) -> dict:
        """Verify localhost response via Chrome DOM (zero screenshots, zero vision calls)."""
        if bridge is None:
            from jarvis import chrome_bridge
            bridge = chrome_bridge.get(box.cfg)
        if not browser_control.wait_connected(bridge, cancel, timeout=15.0):
            return {"ok": False, "source": "chrome_dom", "error": "Chrome extension isn't connected."}
        tabs_before = bridge.call("tabs") or []
        orig_active = next((t["id"] for t in tabs_before if t.get("active")), None)
        tab = bridge.call("open", {"url": url, "newTab": True, "wait": True})
        tab_id = tab["id"]
        try:
            binding = browser_control.bind_tab(tab)
            data = browser_control.read_page(bridge, binding, max_chars=4000)
            text = data.get("text") or ""
            found = expected_text in text
            return {
                "ok": found,
                "source": "chrome_dom",
                "screenshots_taken": 0,
                "vision_calls": 0,
                "url": url,
                "matched": found,
                "excerpt": text[:300],
            }
        finally:
            try:
                bridge.call("close", {"tabIds": [tab_id]})
            except Exception:
                pass
            if orig_active is not None:
                try:
                    bridge.call("activate", {"tabId": orig_active})
                except Exception:
                    pass

    def stop(self) -> dict:
        """Stop ONLY the process tree started by this ManagedService instance."""
        if not self.pid:
            return {"ok": True, "stopped": False, "detail": "No managed service running."}
        pid = self.pid
        _kill_process_tree(pid)
        if self.proc is not None:
            try:
                self.proc.wait(timeout=5)
            except Exception:
                pass
            if self.proc.stdout is not None:
                try:
                    self.proc.stdout.close()
                except Exception:
                    pass
        self.proc = None
        self.pid = 0
        self.port = 0
        self.url = ""
        return {"ok": True, "stopped": True, "pid": pid}


def repair_compiler_error(project, build, approve, cancel, progress):
    """Compatibility entry point for the original project workflow."""
    return verified_repair(project, build, approve, cancel, progress)[1]


def verified_repair(project, build, approve, cancel, progress, *, timeout=60):
    """Return explicit verification evidence alongside the user-facing outcome."""
    errors = build.diagnostics.compiler_errors
    refusal = (False, "No unambiguous supported repair. No files changed.")
    if build.ok or len(errors) != 1 or cancel.is_set():
        return refusal
    match = re.search(
        r"(?:^|[/\\])(src[/\\](?:main|test)[/\\]java[/\\][\w./\\-]+\.java):"
        r"(?:\[(\d+),\d+\]|(\d+): error:)\s*';' expected\s*$", errors[0])
    if not match:
        return refusal
    relative = match[1].replace("\\", "/")
    if ".." in Path(relative).parts:
        return refusal
    target = _resolve_patch_path(project, relative)
    if target != project.root.resolve() / relative or target.stat().st_size > 512_000:
        return refusal
    source = target.read_bytes().decode("utf-8")
    lines = source.splitlines(keepends=True)
    number = int(match[2] or match[3])
    if not 1 <= number <= len(lines):
        return refusal
    old = lines[number - 1]
    code = old.rstrip()
    if (not code or code.endswith((";", "{", "}", ":", ",")) or "//" in code
            or "/*" in code or source.count(old) != 1 or redact_sensitive(old) != old):
        return refusal
    change = FilePatch(relative, old, code + ";" + old[len(code):],
                       f"Missing semicolon on line {number}. Retest and roll back if not green.")
    record = apply_patch(project, change, approve, cancel)
    passed = False
    try:
        if not cancel.is_set():
            progress("Verifying the repair with the full test suite...")
            check = run_build(project, "test", approve, cancel, timeout=timeout)
            passed = check.ok and not cancel.is_set() and _sha256(target.read_bytes().decode("utf-8")) == record.patched_sha256
    except (DevError, OSError):
        passed = False
    finally:
        if not passed:
            restored = rollback_patch(project, record)
    if passed:
        return True, f"Added a semicolon in {relative} at line {number}. Full test suite passed."
    return False, ("Verification failed. Original file restored." if restored.get("ok")
            else "Verification failed. File changed concurrently. Review the file manually.")
