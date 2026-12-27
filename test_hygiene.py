"""Regression tests for Stage 0 bug fixes, shared app registry, and command routing."""
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import agent_tasks
import app_registry
import command_router
import core
import planner
import task_context
import tool_bridge
import tools_gwen
import windows_agent


class HygieneAndArchitectureTests(unittest.TestCase):
    def test_single_source_app_registry(self):
        self.assertEqual(planner.TARGETS, tuple(windows_agent.APPS.keys()))
        self.assertIs(tools_gwen.APPS, app_registry.LAUNCH_TARGETS)
        self.assertIs(tools_gwen.ALIASES, app_registry.APP_ALIASES)
        self.assertEqual(app_registry.canonical_app("visual studio code"), "vs code")
        self.assertEqual(app_registry.canonical_app("google chrome"), "chrome")
        self.assertEqual(app_registry.display_name("vs code"), "VS Code")
        self.assertEqual(app_registry.display_name("notepad"), "Notepad")

    def test_shortcuts_ignores_permission_errors(self):
        tools_gwen.shortcuts.cache_clear()
        self.addCleanup(tools_gwen.shortcuts.cache_clear)
        with patch.object(Path, "is_dir", side_effect=PermissionError("Access denied")):
            self.assertEqual(tools_gwen.shortcuts(), {})

    def test_whisper_model_ready_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            self.assertFalse(core._whisper_model_ready(folder))
            for name in ("config.json", "tokenizer.json", "vocabulary.txt"):
                (folder / name).write_text("{}", encoding="utf-8")
            (folder / "model.bin").write_bytes(b"")
            self.assertFalse(core._whisper_model_ready(folder))
            (folder / "model.bin").write_bytes(b"weights")
            self.assertTrue(core._whisper_model_ready(folder))

    def test_scoped_block_allows_media_titles_and_blocks_dangerous_intents(self):
        box = tool_bridge.registry()
        stop = threading.Event()
        allowed_requests = [
            "play Never Gonna Give You Up then start a 5 minute timer",
            "play Close to You on Spotify then set Spotify volume to 25%",
            "play Don't Stop Me Now by Queen then open Notepad",
        ]
        for req in allowed_requests:
            with self.subTest(allowed=req):
                self.assertFalse(agent_tasks.has_blocked_request(req))
                steps = agent_tasks.propose(req, box, stop)
                self.assertEqual(len(steps), 2)
                self.assertEqual(steps[0].tool, "spotify_play")

        blocked_requests = [
            "open chrome and delete files",
            "close notepad then open chrome",
            "don't open chrome and notepad",
            "never open spotify then list apps",
            "play Never Gonna Give You Up and delete files",
            "open notepad then run powershell",
        ]
        for req in blocked_requests:
            with self.subTest(blocked=req):
                self.assertTrue(agent_tasks.has_blocked_request(req))
                with self.assertRaises(ValueError):
                    agent_tasks.propose(req, box, stop)

    def test_command_router_precedence(self):
        targets = task_context.Targets()

        self.assertEqual(command_router.classify("open calculator", targets).kind, "calculator")
        self.assertEqual(command_router.classify("reduce its volume to 10%", targets).kind, "clarify")

        targets.observed("spotify_play", {}, report="Playing After Hours on Spotify.")
        followup = command_router.classify("reduce its volume to 10%", targets)
        self.assertEqual(followup.kind, "media")
        self.assertEqual(followup.text, "spotify volume to 10%")

        agent_route = command_router.classify("open chrome and notepad", targets)
        self.assertEqual(agent_route.kind, "agent")
        self.assertTrue(agent_route.cancellable)

        self.assertEqual(command_router.classify("list memories", targets).kind, "integration")
        routine_route = command_router.classify("list routines", targets)
        self.assertEqual(routine_route.kind, "integration")
        self.assertTrue(routine_route.cancellable)

        self.assertEqual(command_router.classify("check permissions", targets).kind, "tool")
        self.assertEqual(command_router.classify("maximize chrome", targets).kind, "tool")
        self.assertEqual(command_router.classify("what's playing", targets).kind, "media")
        self.assertEqual(command_router.classify("what apps are open", targets).kind, "desktop")
        self.assertEqual(command_router.classify("what is the capital of France?", targets).kind, "local_or_brain")


if __name__ == "__main__":
    unittest.main()
