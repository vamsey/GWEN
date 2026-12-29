"""Phase 4.9.6 standardized adapter contract & disposable fixture tests."""
from __future__ import annotations

import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import Mock, patch

import adapter_registry as ar
import autonomous_agent as aa
import tool_bridge


class _FixtureHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = (
            b"<html><head><title>Spring Boot Fixture</title></head>"
            b"<body><h1>Spring Boot Docs</h1>"
            b"<p>Spring Boot simplifies production-ready Java applications on port 8080.</p>"
            b"</body></html>"
        )
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        return


class AdapterContractTests(unittest.TestCase):
    def setUp(self):
        self.cancel = threading.Event()
        self.approve = Mock(return_value=True)
        self.notify = Mock()
        self.progress = Mock()
        self.mode = self.enterContext(patch.object(aa, "get_mode", return_value=aa.AgentMode.AGENT))

    def test_volume_increase_never_reverses_at_cap(self):
        for level in (85, 94, 100):
            with patch.object(ar.tool_bridge, "run", return_value=f"Volume is {level}%.") as run:
                result = ar.invoke("system_volume", {"action": "up"}, cancel=self.cancel)
                self.assertFalse(result.verified)
                self.assertEqual(run.call_count, 1)
                self.assertEqual(run.call_args.args[1], {"action": "get"})

    def test_chrome_setup_message_is_not_a_tab_listing(self):
        with patch.object(ar.integrations, "run", return_value="Chrome isn't linked. Choose Chrome setup from the GWEN menu."):
            self.assertFalse(ar.invoke("chrome_tabs_list", {}, box=Mock(), cancel=self.cancel).verified)

    def test_tab_activation_requires_same_active_target(self):
        tab = dict(id=7, windowId=3, title="Docs", url="https://example.org/docs", active=False)
        for changes, expected in [({}, True), ({"windowId": 5}, False), ({"url": "https://example.org/other"}, False)]:
            bridge = Mock()
            bridge.call.side_effect = [[tab], {}, [dict(tab, active=True, **changes)]]
            ok, _ = ar.browser_control.focus_existing_tab(bridge, "docs", self.cancel)
            self.assertEqual(ok, expected)
            self.assertEqual(bridge.call.call_args_list[1].args, ("activate", {"tabId": 7}))

    def test_tab_lookup_does_not_guess_or_open(self):
        tab = dict(id=7, title="Docs", url="https://example.org/docs")
        for name, tabs in [("docs", [tab, dict(tab, id=8)]), ("youtube", [dict(tab, title="YouTube")]),
                           ("second", [tab]), ("docs", None), ("docs", [dict(tab, title="Docs login")])]:
            bridge = Mock()
            bridge.call.return_value = tabs
            ok, _ = ar.browser_control.focus_existing_tab(bridge, name, self.cancel)
            self.assertFalse(ok)
            bridge.call.assert_called_once_with("tabs")

    def test_all_adapters_declare_complete_contract_metadata(self):
        domains = {spec.domain for spec in ar.ADAPTERS.values()}
        self.assertTrue({"windows", "browser", "media", "developer", "memory", "vision"}.issubset(domains))
        for name, spec in ar.ADAPTERS.items():
            self.assertEqual(name, spec.name)
            self.assertIn(spec.permission_level, {"read_only", "everyday_write", "approval_required", "pre_capture_approval"})
            self.assertTrue(spec.effects, f"{name} missing effects")
            self.assertTrue(spec.readback_strategy, f"{name} missing readback_strategy")
            self.assertTrue(spec.cancellation_behavior, f"{name} missing cancellation_behavior")
            self.assertEqual(spec.version, ar.ADAPTER_SCHEMA_VERSION)

    def test_cancellation_and_observe_mode_enforced_centrally(self):
        self.cancel.set()
        res = ar.invoke("system_info", {"kind": "time"}, cancel=self.cancel)
        self.assertTrue(res.cancelled)
        self.assertFalse(res.verified)

        self.cancel.clear()
        self.mode.return_value = aa.AgentMode.OBSERVE
        mut = ar.invoke("theme_set", {"mode": "dark"}, cancel=self.cancel)
        self.assertFalse(mut.verified)
        self.assertIn("Observe mode", mut.message)

        ro = ar.invoke("system_info", {"kind": "time"}, cancel=self.cancel)
        self.assertTrue(ro.verified)

    def test_disposable_browser_fixture_and_negative_video_control(self):
        server = HTTPServer(("127.0.0.1", 0), _FixtureHandler)
        port = server.server_address[1]
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        import urllib.request
        url = f"http://127.0.0.1:{port}/spring"
        html = urllib.request.urlopen(url, timeout=5).read().decode("utf-8")
        plain = "Spring Boot simplifies production-ready Java applications on port 8080."
        self.assertIn(plain, html)

        tab = {"id": 42, "url": url, "title": "Spring Boot Fixture", "active": True}
        bridge = Mock(connected=True, listening=True)
        bridge.call.side_effect = [
            [tab],
            [tab],
            {"url": url, "title": tab["title"], "text": plain},
            [tab],
        ]
        box = tool_bridge.registry()
        self.assertIsNotNone(box)
        from jarvis import chrome_bridge
        with patch.object(chrome_bridge, "get", return_value=bridge):
            read_res = ar.invoke(
                "chrome_read_page", {}, box=box, cancel=self.cancel,
                approve=self.approve, notify=self.notify, progress=self.progress,
            )
        self.assertTrue(read_res.verified, read_res.message)
        self.assertIn("8080", read_res.message)
        self.assertEqual(read_res.domain, "browser")

        # Negative video control: YouTube tab is ABSENT -> must NOT open a new tab and must fail closed!
        bridge_neg = Mock(connected=True, listening=True)
        bridge_neg.call.return_value = [tab]  # Only localhost tab, no YouTube tab
        with patch.object(chrome_bridge, "get", return_value=bridge_neg):
            vid_res = ar.invoke(
                "chrome_video", {"action": "pause", "youtube": True},
                box=box, cancel=self.cancel, approve=self.approve,
                notify=self.notify, progress=self.progress,
            )
        self.assertFalse(vid_res.verified)
        self.assertIn("YouTube", vid_res.message)
        # Verify bridge NEVER called "open" to spawn a tab!
        self.assertFalse(any(c.args and c.args[0] == "open" for c in bridge_neg.call.call_args_list))

    def test_disposable_spring_boot_fixture_inspect_git_and_reversible_patch(self):
        with TemporaryDirectory() as tmp:
            proj = Path(tmp) / "demo-spring"
            src_dir = proj / "src" / "main" / "java" / "com" / "demo"
            src_dir.mkdir(parents=True)
            (proj / "pom.xml").write_text(
                "<project><parent><groupId>org.springframework.boot</groupId>"
                "<artifactId>spring-boot-starter-parent</artifactId></parent></project>",
                encoding="utf-8",
            )
            app_java = src_dir / "App.java"
            orig_java = 'public class App {\n    public static String msg() { return "OLD"; }\n}\n'
            app_java.write_text(orig_java, encoding="utf-8")
            notes = proj / "NOTES.md"
            notes.write_text("Keep this untouched.\n", encoding="utf-8")
            orig_sha = hashlib.sha256(app_java.read_bytes()).hexdigest()

            subprocess.run(["git", "init", "-q"], cwd=proj, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=proj, check=True)
            subprocess.run(["git", "config", "user.name", "GWEN Test"], cwd=proj, check=True)
            subprocess.run(["git", "add", "."], cwd=proj, check=True)
            subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=proj, check=True)

            # 1. Inspect real disposable Spring Boot project
            insp = ar.invoke("dev_project", {"action": "inspect"}, cancel=self.cancel, project_root=proj)
            self.assertTrue(insp.verified, insp.message)
            self.assertEqual(insp.readback["build_system"], "maven")
            self.assertTrue(insp.readback["spring_boot"])

            # 2. Inspect real Git status
            git_res = ar.invoke("dev_project", {"action": "git_status"}, cancel=self.cancel, project_root=proj)
            self.assertTrue(git_res.verified, git_res.message)
            self.assertIn("demo-spring", git_res.message)

            # 3. Apply reversible patch (requires approval)
            patch_res = ar.invoke(
                "dev_patch_apply",
                {
                    "relative_path": "src/main/java/com/demo/App.java",
                    "old_text": 'return "OLD";',
                    "new_text": 'return "FIXED";',
                    "reason": "Update message",
                },
                cancel=self.cancel,
                approve=self.approve,
                project_root=proj,
            )
            self.assertTrue(patch_res.verified, patch_res.message)
            self.assertIsNotNone(patch_res.reversible_handle)
            self.assertIn("FIXED", app_java.read_text(encoding="utf-8"))
            self.assertEqual(notes.read_text(encoding="utf-8"), "Keep this untouched.\n")

            # 4. Roll back patch and verify exact original SHA-256 restored!
            rb_res = ar.invoke(
                "dev_patch_rollback",
                {"record": patch_res.reversible_handle},
                cancel=self.cancel,
                project_root=proj,
            )
            self.assertTrue(rb_res.verified, rb_res.message)
            self.assertEqual(hashlib.sha256(app_java.read_bytes()).hexdigest(), orig_sha)
            self.assertEqual(notes.read_text(encoding="utf-8"), "Keep this untouched.\n")

    def test_mixed_cross_domain_task_via_standardized_adapters(self):
        box = Mock(cfg={})
        with patch.object(ar.windows_agent, "execute", return_value="Chrome is open."), \
             patch.object(ar.windows_agent, "verified", return_value=True), \
             patch.object(ar.tool_bridge, "run", return_value="Volume is 40%."), \
             patch.object(ar.tool_bridge, "verified", return_value=True), \
             patch.object(ar.integrations, "run", return_value="You have 2 tabs open: GitHub; Docs."):
            r_win = ar.invoke("desktop_app", {"action": "open", "app": "chrome"}, cancel=self.cancel)
            r_med = ar.invoke("system_volume", {"action": "set", "percent": 40}, cancel=self.cancel, approve=self.approve)
            r_brw = ar.invoke("chrome_tabs_list", {}, box=box, cancel=self.cancel, approve=self.approve)
        self.assertTrue(all(r.verified for r in (r_win, r_med, r_brw)))
        self.assertEqual([r.domain for r in (r_win, r_med, r_brw)], ["windows", "media", "browser"])


if __name__ == "__main__":
    unittest.main()
