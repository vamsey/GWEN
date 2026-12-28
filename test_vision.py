"""Tests for Phase 4 opt-in read-only single-window vision."""
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import ai_settings
import command_router
import planner
import task_context
import vision


class VisionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.opt_in = Path(self.tmp) / "vision.enabled"
        self.enterContext(patch.object(vision, "OPT_IN", self.opt_in))
        self.enterContext(patch.object(planner, "session_key", "gsk_" + "x" * 30))
        self.enterContext(patch.dict(os.environ, {"GWEN_PROVIDER": "groq"}, clear=False))
        self.enterContext(patch.object(ai_settings, "KEY", Path(self.tmp) / "groq.dpapi"))
        self.vision_key = "gsk_" + "v" * 30
        ai_settings.save(self.vision_key, ai_settings.VISION_KEY)
        self.stop = threading.Event()
        # Synthetic window handles need stable identity and geometry for capture approval.
        self.enterContext(patch.object(vision, "_pid_for_hwnd", return_value=77))
        self.enterContext(patch.object(vision, "_safe_bounds", return_value=(0, 0, 400, 300)))
        self.approve = Mock(return_value=True)
        self.progress = Mock()

    def test_wrong_provider_key_rejected_before_capture(self):
        vision.set_enabled(True)
        with patch.object(ai_settings, "read", return_value="sk-or-" + "x" * 30), \
             patch.object(vision, "capture_window") as capture, patch("requests.post") as post:
            reply = vision.run({}, self.approve, self.stop, self.progress)
        self.assertIn("needs an API key", reply)
        self.approve.assert_not_called()
        capture.assert_not_called()
        post.assert_not_called()

    def test_no_chat_key_fallback(self):
        vision.set_enabled(True)
        ai_settings.key_path(ai_settings.VISION_KEY).unlink()
        with patch.dict(os.environ, {"GROQ_API_KEY": planner.session_key}), \
             patch.object(vision, "capture_window") as capture, patch("requests.post") as post:
            self.assertIsNone(ai_settings.vision_target())
            vision.run({}, self.approve, self.stop, self.progress)
            self.assertIsNone(vision._groq_key())
        self.approve.assert_not_called()
        capture.assert_not_called()
        post.assert_not_called()

    def test_guardrails(self):
        for title in ("HDFC Bank", "Personal Banking", "Passwords - Chrome"):
            self.assertTrue(vision.is_private_window(title, "chrome"))
        for text in ("explain Java in IntelliJ", "explain Chrome"):
            self.assertIsNone(vision.route(text))
        with patch.dict(os.environ, {"GWEN_PROVIDER":"openrouter"}):
            self.assertEqual(ai_settings.vision_target()[0], "groq")
        with patch.object(vision, "_window_bounds", return_value=(0,0,300,300)), patch.object(vision, "_print_window_image", return_value=None):
            with self.assertRaises(vision.VisionError):
                vision.capture_window(1)

    def test_exact_window(self):
        windows=[(1,"Notepad tutorial","chrome"),(2,"Untitled","notepad")]
        with patch.object(vision,"enumerate_windows",return_value=windows), patch("ctypes.windll.user32.IsIconic",return_value=0):
            self.assertEqual(vision.select_window("notepad"),windows[1])
            windows.append((3,"Other","notepad"))
            with self.assertRaises(vision.VisionError):
                vision.select_window("notepad")

    def test_revalidate_before_capture_and_send(self):
        vision.set_enabled(True)
        for count in (1,2):
            sequence=[(1,"Test","notepad")]*count+[(1,"Changed","notepad")]
            with patch.object(vision,"select_window",side_effect=sequence), patch.object(vision,"capture_window",return_value=b"test") as capture, patch.object(vision,"ask_vision") as send:
                reply=vision.run({"target":"notepad"},self.approve,self.stop,self.progress)
                self.assertIn("changed",reply)
                self.assertEqual(capture.call_count,count-1)
                send.assert_not_called()

    def test_route_matching_and_non_collision(self):
        hits = [
            ("look at chrome", "chrome"),
            ("look at vs code and explain the error", "vs code"),
            ("what's on my screen", None),
            ("read the error in intellij", "intellij"),
            ("describe notepad window", "notepad"),
            ("what's in spotify", "spotify"),
            ("explain this screen", None),
        ]
        for text, expected_target in hits:
            with self.subTest(hit=text):
                parsed = vision.route(text)
                self.assertIsNotNone(parsed)
                self.assertEqual(parsed["target"], expected_target)

        non_hits = [
            "take a screenshot",
            "read my notes",
            "read my clipboard",
            "read this page",
            "read selected text",
            "open chrome",
            "what apps are open",
            "what is the capital of France?",
            "is notepad open",
        ]
        for text in non_hits:
            with self.subTest(non_hit=text):
                self.assertIsNone(vision.route(text))

        targets = task_context.Targets()
        routed = command_router.classify("look at chrome", targets)
        self.assertEqual(routed.kind, "vision")
        self.assertTrue(routed.cancellable)

    def test_opt_in_required_before_any_capture(self):
        with patch.object(vision, "select_window") as select, patch.object(vision, "capture_window") as cap:
            reply = vision.run({"target": "chrome", "question": "Describe"}, self.approve, self.stop, self.progress)
            self.assertIn("opt-in", reply.lower())
            select.assert_not_called()
            cap.assert_not_called()
            self.approve.assert_not_called()

    def test_no_silent_cloud_fallback_when_offline(self):
        vision.set_enabled(True)
        with patch.dict(os.environ, {"GWEN_PROVIDER": "local", "GWEN_VISION_MODEL": ""}):
            self.assertIsNone(ai_settings.vision_target())
            reply = vision.run({"target": None, "question": "Describe"}, self.approve, self.stop, self.progress)
            self.assertIn("never falls back to cloud", reply.lower())
            self.approve.assert_not_called()

        with patch.dict(os.environ, {"GWEN_PROVIDER": "local", "GWEN_VISION_MODEL": "qwen2.5vl:7b"}):
            target = ai_settings.vision_target()
            self.assertIsNotNone(target)
            self.assertEqual(target[0], "ollama")
            self.assertEqual(target[2], "qwen2.5vl:7b")

    def test_private_content_blocked_before_approval_or_capture(self):
        vision.set_enabled(True)
        private_cases = [
            ("1Password - Vault", "1password"),
            ("My Vault - Bitwarden", "chrome"),
            ("Google Chrome (Incognito)", "chrome"),
            ("InPrivate - Microsoft Edge", "msedge"),
            ("Sign in - Google Accounts - Google Chrome", "chrome"),
            ("HDFC NetBanking Payment - Google Chrome", "chrome"),
            (".env - GWEN - Visual Studio Code", "code"),
            ("OpenRouter API Keys - Google Chrome", "chrome"),
            ("GWEN", "pythonw"),
        ]
        for title, proc in private_cases:
            with self.subTest(title=title, proc=proc):
                self.assertTrue(vision.is_private_window(title, proc))
                with patch.object(vision, "enumerate_windows", return_value=[(101, title, proc)]), \
                     patch.object(vision, "capture_window") as cap, \
                     patch("requests.post") as post:
                    reply = vision.run({"target": None, "question": "Read this"}, self.approve, self.stop, self.progress)
                    self.assertIn("blocked", reply.lower())
                    cap.assert_not_called()
                    post.assert_not_called()
                    self.approve.assert_not_called()

    def test_approval_disclosure_and_veto(self):
        vision.set_enabled(True)
        self.approve.return_value = False
        with patch.object(vision, "select_window", return_value=(42, "README.md - Visual Studio Code", "code")), \
             patch.object(vision, "capture_window") as cap, \
             patch("requests.post") as post:
            reply = vision.run(
                {"target": "vs code", "question": "Explain the error"},
                self.approve,
                self.stop,
                self.progress,
            )
            self.assertIn("Cancelled", reply)
            self.approve.assert_called_once()
            steps = self.approve.call_args.args[0]
            joined = "\n".join(steps)
            self.assertIn("README.md - Visual Studio Code", joined)
            self.assertIn("Groq Qwen 3.8 27B Vision", joined)
            self.assertIn("qwen/qwen3.8-27b", joined)
            cap.assert_not_called()
            post.assert_not_called()

    def test_missing_permissions_and_minimized_window(self):
        vision.set_enabled(True)
        with patch.object(vision, "select_window", return_value=(42, "Untitled - Notepad", "notepad")), \
             patch.object(vision, "capture_window", side_effect=PermissionError("Access denied")), \
             patch("requests.post") as post:
            reply = vision.run({"target": "notepad", "question": "Read it"}, self.approve, self.stop, self.progress)
            self.assertIn("denied", reply.lower())
            post.assert_not_called()

        with patch.object(vision, "enumerate_windows", return_value=[(42, "Untitled - Notepad", "notepad")]), \
             patch("ctypes.windll.user32.IsIconic", return_value=1):
            reply = vision.run({"target": "notepad", "question": "Read it"}, self.approve, self.stop, self.progress)
            self.assertIn("minimized", reply.lower())

    def test_cancellation_stops_before_sending(self):
        vision.set_enabled(True)
        def cancel_during_capture(_hwnd):
            self.stop.set()
            return b"\xff\xd8\xff"

        with patch.object(vision, "select_window", return_value=(42, "Untitled - Notepad", "notepad")), \
             patch.object(vision, "capture_window", side_effect=cancel_during_capture), \
             patch("requests.post") as post:
            reply = vision.run({"target": "notepad", "question": "Read it"}, self.approve, self.stop, self.progress)
            self.assertIn("Stopped", reply)
            post.assert_not_called()

    @patch("requests.post")
    def test_approved_vision_request_payload(self, post):
        vision.set_enabled(True)
        post.return_value.json.return_value = {
            "choices": [{"message": {"content": "Notepad shows a short todo list."}}]
        }
        with patch.object(vision, "select_window", return_value=(42, "todo.txt - Notepad", "notepad")), \
             patch.object(vision, "capture_window", return_value=b"fake-jpeg-bytes"):
            reply = vision.run({"target": "notepad", "question": "What is in Notepad?"}, self.approve, self.stop, self.progress)
        self.assertEqual(reply, "Notepad shows a short todo list.")
        post.assert_called_once()
        req = post.call_args
        self.assertEqual(req.args[0], "https://api.groq.com/openai/v1/chat/completions")
        self.assertFalse(req.kwargs["allow_redirects"])
        self.assertEqual(req.kwargs["json"]["model"], "qwen/qwen3.8-27b")
        self.assertEqual(req.kwargs["json"]["reasoning_effort"], "none")
        self.assertEqual(req.kwargs["json"]["max_completion_tokens"], 512)
        self.assertEqual(req.kwargs["headers"]["Authorization"], "Bearer " + self.vision_key)
        user_content = req.kwargs["json"]["messages"][1]["content"]
        self.assertTrue(user_content[1]["image_url"]["url"].startswith("data:image/jpeg;base64,"))

    @patch("requests.post")
    def test_reasoning_mode_instruct_and_thinking(self, post):
        post.return_value.json.return_value = {"choices": [{"message": {"content": "ok"}}]}
        target = ("groq", "Groq Qwen 3.8 27B Vision", "qwen/qwen3.8-27b", "https://api.groq.com/openai/v1")

        # Default instruct mode
        vision.ask_vision(b"img", "q?", target, self.stop)
        body_i = post.call_args.kwargs["json"]
        self.assertEqual(body_i["reasoning_effort"], "none")
        self.assertNotIn("reasoning_format", body_i)

        # Explicit thinking mode
        vision.ask_vision(b"img", "q?", target, self.stop, reasoning_mode="thinking")
        body_t = post.call_args.kwargs["json"]
        self.assertEqual(body_t["reasoning_effort"], "high")
        self.assertEqual(body_t["reasoning_format"], "parsed")

        # Invalid mode rejected
        with self.assertRaises(ValueError):
            vision.ask_vision(b"img", "q?", target, self.stop, reasoning_mode="invalid")


if __name__ == "__main__":
    unittest.main()
