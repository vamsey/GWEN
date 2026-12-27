"""Phase 4.5 unit & local-repo integration tests for dev_assistant.py and github_workflow.py (D1–D6)."""
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

import command_router
import dev_assistant as da
import github_workflow as gw
import task_context
import vision


def _git_cmd(cwd: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout.strip()


def _init_temp_git_with_remote(tmp: str) -> tuple[Path, Path]:
    base = Path(tmp)
    remote = base / "remote.git"
    repo = base / "repo"
    remote.mkdir()
    repo.mkdir()
    _git_cmd(remote, "init", "--bare", "-b", "main")
    _git_cmd(repo, "init", "-b", "main")
    _git_cmd(repo, "config", "user.email", "test@example.invalid")
    _git_cmd(repo, "config", "user.name", "GWEN Test")
    (repo / "README.md").write_text("# Sample Repo\n", encoding="utf-8")
    _git_cmd(repo, "add", "README.md")
    _git_cmd(repo, "commit", "-m", "Initial commit")
    _git_cmd(repo, "remote", "add", "origin", str(remote))
    _git_cmd(repo, "push", "-u", "origin", "main")
    return repo, remote


class DevAssistantAndGitHubTests(unittest.TestCase):
    def test_d1_project_detection_and_ide_approval(self):
        with tempfile.TemporaryDirectory() as tmp:
            maven_dir = Path(tmp) / "sb-maven"
            maven_dir.mkdir()
            (maven_dir / ".git").mkdir()
            (maven_dir / "pom.xml").write_text("<project><artifactId>spring-boot-starter-web</artifactId></project>", encoding="utf-8")
            info = da.resolve_project(maven_dir)
            self.assertEqual(info.build_system, "maven")
            self.assertTrue(info.is_spring_boot)
            self.assertTrue(info.is_git_repo)

            gradle_dir = Path(tmp) / "sb-gradle"
            gradle_dir.mkdir()
            (gradle_dir / "build.gradle.kts").write_text('plugins { id("org.springframework.boot") }', encoding="utf-8")
            ginfo = da.resolve_project(gradle_dir)
            self.assertEqual(ginfo.build_system, "gradle")
            self.assertTrue(ginfo.is_spring_boot)

            # System directory refused
            with self.assertRaises(da.DevError):
                da.resolve_project(r"C:\Windows\System32")

            # open_workspace respects denial
            deny = Mock(return_value=False)
            with patch.object(da, "find_ide", return_value=Path("fake_code.cmd")), \
                 patch.object(da.subprocess, "Popen") as popen:
                res = da.open_workspace(info, "vs code", deny, threading.Event())
                self.assertFalse(res["ok"])
                popen.assert_not_called()

    def test_d2_redaction_and_diagnostics_parsing(self):
        raw = (
            "Error using gsk_1234567890abcdefghij and sk-or-1234567890abcdefghij\n"
            "Token: ghp_1234567890abcdefghijklmnop Bearer mySecretJwtToken12345\n"
            "jdbc:postgresql://localhost/db?user=app&password=TopSecretPassword99\n"
            "Path: C:\\Users\\saima\\Projects\\demo\\App.java\n"
            "Contact: dev@example.com\n"
            "[ERROR] GreetingServiceTest.returnsGreeting:19 expected: <Hello, Spring Boot> but was: <Wrong>\n"
            "APPLICATION FAILED TO START\n"
            "Description:\n"
            "Web server failed to start. Port 8080 was already in use.\n"
            "Action:\n"
            "Identify and stop the process that's listening on port 8080.\n"
        )
        diag = da.analyze_diagnostics(raw)
        self.assertNotIn("gsk_1234567890", diag.redacted_excerpt)
        self.assertNotIn("sk-or-1234567890", diag.redacted_excerpt)
        self.assertNotIn("ghp_1234567890", diag.redacted_excerpt)
        self.assertNotIn("TopSecretPassword99", diag.redacted_excerpt)
        self.assertNotIn("mySecretJwtToken12345", diag.redacted_excerpt)
        self.assertNotIn("C:\\Users\\saima", diag.redacted_excerpt)
        self.assertNotIn("dev@example.com", diag.redacted_excerpt)
        self.assertIn("Port 8080 was already in use", diag.spring_failure_description)
        self.assertIn("stop the process", diag.spring_failure_action)

    def test_d3_allowlisted_profiles_and_injection_rejection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pom = root / "pom.xml"
            mvn = root / "mvnw.cmd"
            pom.write_text("<project/>", encoding="utf-8")
            mvn.write_text("@echo off\n", encoding="utf-8")
            proj = da.ProjectInfo(root, "demo", False, "maven", True, pom, mvn)

            with self.assertRaises(da.DevError):
                da._build_command(proj, "arbitrary_exec")
            with self.assertRaises(da.DevError):
                da._build_command(proj, "targeted_test", target_test="Foo;whoami")
            with self.assertRaises(da.DevError):
                da._build_command(proj, "spring_boot_run", port=80)
            cmd = da._build_command(proj, "targeted_test", target_test="GreetingServiceTest", offline=True)
            self.assertIn("-o", cmd)
            self.assertIn("-Dtest=GreetingServiceTest", cmd)

    def test_d4_patch_diff_apply_rollback_and_conflict(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "GreetingService.java"
            src.write_text('class GreetingService {\n  String greet() { return "Wrong"; }\n}\n', encoding="utf-8")
            pom = root / "pom.xml"
            pom.write_text("<project></project>\n", encoding="utf-8")
            proj = da.ProjectInfo(root, "demo", False, "maven", True, pom, None)

            # Path traversal and secret file refused
            with self.assertRaises(da.DevError):
                da.preview_patch(proj, da.FilePatch("../outside.txt", "a", "b", "bad"))
            (root / ".env").write_text("KEY=1234567890", encoding="utf-8")
            with self.assertRaises(da.DevError):
                da.preview_patch(proj, da.FilePatch(".env", "1234", "5678", "bad"))

            # Build file flagged
            pom_prev = da.preview_patch(proj, da.FilePatch("pom.xml", "</project>", "<properties/></project>", "prop"))
            self.assertTrue(pom_prev.is_build_file)

            # Apply + verify + rollback
            patch = da.FilePatch("GreetingService.java", '"Wrong"', '"Hello, Spring Boot"', "Fix greeting bug")
            approve = Mock(return_value=True)
            rec = da.apply_patch(proj, patch, approve, threading.Event())
            self.assertIn('"Hello, Spring Boot"', src.read_text(encoding="utf-8"))
            self.assertTrue(da.rollback_patch(proj, rec)["ok"])
            self.assertIn('"Wrong"', src.read_text(encoding="utf-8"))

            # Conflict refused if user modified file concurrently
            rec2 = da.apply_patch(proj, patch, approve, threading.Event())
            src.write_text(src.read_text(encoding="utf-8") + "// user edit\n", encoding="utf-8")
            conflict = da.rollback_patch(proj, rec2)
            self.assertFalse(conflict["ok"])
            self.assertTrue(conflict.get("conflict"))

    def test_d5_managed_service_stop_only_own_pid_and_zero_vision_browser(self):
        svc = da.ManagedService()
        svc.pid = 99999
        with patch.object(da, "_kill_process_tree") as killer:
            res = svc.stop()
            self.assertTrue(res["ok"])
            self.assertTrue(res["stopped"])
            killer.assert_called_once_with(99999)
        self.assertEqual(svc.pid, 0)

        fake_bridge = Mock(connected=True)
        fake_bridge.call.side_effect = [
            [{"id": 1, "active": True, "url": "https://example.com"}],  # tabs
            {"id": 42, "url": "http://127.0.0.1:18080/api/health", "title": "Health"},  # open
            [{"id": 42, "url": "http://127.0.0.1:18080/api/health", "title": "Health"}],  # revalidate tabs
            {"url": "http://127.0.0.1:18080/api/health", "title": "Health", "text": "GWEN-SPRING-OK"},  # read
            1,  # close
            {},  # activate
        ]
        with patch.object(vision, "capture_window") as cap, patch.object(vision, "ask_vision") as ask:
            v = svc.verify_in_browser("http://127.0.0.1:18080/api/health", "GWEN-SPRING-OK", Mock(), bridge=fake_bridge)
            self.assertTrue(v["ok"])
            self.assertEqual(v["screenshots_taken"], 0)
            self.assertEqual(v["vision_calls"], 0)
            cap.assert_not_called()
            ask.assert_not_called()

    def test_d6_git_secret_scan_commit_push_denial_and_divergence(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo, remote = _init_temp_git_with_remote(tmp)

            # URL sanitizer strips embedded tokens
            self.assertEqual(
                gw.sanitize_remote_url("https://user:ghp_secret@github.com/owner/repo.git"),
                "https://github.com/owner/repo.git",
            )

            # Secret scanner blocks fake key without echoing raw secret
            secret_file = repo / "leak.properties"
            secret_file.write_text("groq=gsk_FakeSecretValue1234567890\n", encoding="utf-8")
            res_secret = gw.commit_changes(repo, ["leak.properties"], "Bad commit", lambda _: True, threading.Event())
            self.assertFalse(res_secret["ok"])
            self.assertTrue(res_secret["blocked_secret"])
            self.assertNotIn("FakeSecretValue", res_secret["error"])
            secret_file.unlink()

            # Valid commit + push denial leaves remote unchanged
            old_remote_sha = _git_cmd(remote, "rev-parse", "refs/heads/main")
            app_file = repo / "App.java"
            app_file.write_text("class App {}\n", encoding="utf-8")
            self.assertEqual(gw.suggest_commit_message(repo, ["App.java"]), "Update App.java")
            c = gw.commit_changes(repo, ["App.java"], "Add App", lambda _: True, threading.Event())
            self.assertTrue(c["ok"])

            denied = gw.push_branch(repo, lambda _: False, threading.Event())
            self.assertFalse(denied["ok"])
            self.assertTrue(denied["denied"])
            self.assertEqual(_git_cmd(remote, "rev-parse", "refs/heads/main"), old_remote_sha)

            # Approved push verifies remote SHA == local HEAD SHA
            pushed = gw.push_branch(repo, lambda _: True, threading.Event())
            self.assertTrue(pushed["ok"])
            self.assertEqual(pushed["remote_sha"], c["sha"])
            self.assertEqual(_git_cmd(remote, "rev-parse", "refs/heads/main"), c["sha"])

            # Diverged remote refuses push cleanly (no force-push)
            clone2 = Path(tmp) / "clone2"
            _git_cmd(Path(tmp), "clone", str(remote), str(clone2))
            _git_cmd(clone2, "config", "user.email", "other@example.invalid")
            _git_cmd(clone2, "config", "user.name", "Other Dev")
            (clone2 / "OTHER.md").write_text("remote change\n", encoding="utf-8")
            _git_cmd(clone2, "add", "OTHER.md")
            _git_cmd(clone2, "commit", "-m", "Remote commit")
            _git_cmd(clone2, "push", "origin", "main")

            (repo / "LOCAL.md").write_text("local change\n", encoding="utf-8")
            c2 = gw.commit_changes(repo, ["LOCAL.md"], "Local commit", lambda _: True, threading.Event())
            self.assertTrue(c2["ok"])
            conflict = gw.push_branch(repo, lambda _: True, threading.Event())
            self.assertFalse(conflict["ok"])
            self.assertTrue(conflict["conflict"])
            self.assertIn("never force-pushes", conflict["error"].lower())

    def test_routing_dev_and_git_commands(self):
        targets = task_context.Targets()
        self.assertEqual(command_router.classify("open my coding project in vs code", targets).kind, "dev")
        self.assertEqual(command_router.classify("open my coding project in intellij", targets).kind, "dev")
        self.assertEqual(command_router.classify("inspect my coding project", targets).kind, "dev")
        self.assertEqual(command_router.classify("run maven tests", targets).kind, "dev")
        self.assertEqual(command_router.classify("git status", targets).kind, "dev")
        self.assertEqual(command_router.classify("show git diff", targets).kind, "dev")

        # Existing routes preserved
        self.assertEqual(command_router.classify("open my coding project", targets).kind, "agent")
        self.assertEqual(command_router.classify("open chrome and notepad", targets).kind, "agent")


if __name__ == "__main__":
    unittest.main()
