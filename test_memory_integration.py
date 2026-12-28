"""Deterministic end-to-end integration tests for GWEN Phase 4.8.5 Unified Memory.

Tests real wiring through gwen.Notch, desktop.Chat, command_router, goal_engine,
integrations (DPAPI Vault), and MemoryManager without modifying user personal data.
"""
from __future__ import annotations

from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch

import autonomous_agent as aa
import command_router as cr
import goal_engine
import integrations
from memory import MemoryManager
import task_context
import tool_bridge


class MemoryIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(self.tmp)
        self.db_path = self.root / "memory.db"
        self.enterContext(patch.object(integrations, "DATA", self.root))
        self.addCleanup(tool_bridge.registry.cache_clear)
        tool_bridge.registry.cache_clear()
        self.mem = MemoryManager(db_path=self.db_path, facts_path=self.root / "facts.dpapi")
        self.addCleanup(self.mem.close)
        self.enterContext(patch.object(aa, "get_mode", return_value=aa.AgentMode.AGENT))

    def test_integrations_secret_refusal_and_legacy_facts_bridge(self):
        box = tool_bridge.registry()
        self.assertIsNotNone(box)
        stop = threading.Event()
        # Secret refused before touching facts.dpapi
        refused = integrations.run(
            ("remember", {"fact": "my api key is gsk_1234567890abcdefghijkl"}),
            box, lambda _: True, Mock(), stop, Mock(),
        )
        self.assertIn("can't save", refused.lower())
        self.assertFalse((self.root / "facts.dpapi").exists())

        # Normal fact saved via legacy Vault AND readable by SemanticMemory
        ok = integrations.run(
            ("remember", {"fact": "my favourite framework is Spring Boot"}),
            box, lambda _: True, Mock(), stop, Mock(),
        )
        self.assertTrue((self.root / "facts.dpapi").exists())
        self.assertNotIn(b"Spring Boot", (self.root / "facts.dpapi").read_bytes())
        hits = self.mem.semantic.search("Spring Boot framework")
        self.assertTrue(any("Spring Boot" in h.text for h in hits))

    def test_goal_engine_saves_note_and_followup_resolves_file(self):
        stop = threading.Event()
        targets = task_context.Targets(memory=self.mem)
        notes_dir = self.root / "notes"
        bridge = Mock()
        tab = {"id": 5, "url": "https://docs.example.org/boot", "title": "Boot Guide", "active": True}
        bridge.call.side_effect = [
            [tab],
            [tab],
            {"url": tab["url"], "title": tab["title"], "text": "Spring Boot simplifies starter dependencies."},
            [tab],
            [tab],
        ]
        route = cr.classify("Summarize this page and save it to a file", targets)
        self.assertEqual(route.kind, "goal")
        turn = self.mem.begin_turn(route.text, route_kind=route.kind, provider="direct")
        with patch.object(aa, "NOTES_DIR", notes_dir), \
             patch.object(goal_engine.GoalRunner, "_get_bridge", return_value=bridge):
            reply, _ = cr.execute_async(
                route, brain=None, targets=targets, cancel=stop,
                progress=Mock(), approve=Mock(return_value=True), notify=Mock(),
                on_fragment=Mock(), memory=self.mem, turn_id=turn.turn_id,
            )
        self.assertIn("FINISH", reply)

        # Follow-up 1: "Where did you save it?"
        r_file = cr.classify("Where did you save it?", targets)
        self.assertEqual(r_file.kind, "memory_answer")
        self.assertIn(str(notes_dir), r_file.payload)

        # Follow-up 2: "What did that page say?"
        r_page = cr.classify("What did that page say?", targets)
        self.assertEqual(r_page.kind, "memory_answer")
        self.assertIn("starter dependencies", r_page.payload)

    def test_qt_notch_unified_turn_lifecycle_and_new_chat_reset(self):
        from gwen import Notch, QApplication

        app = QApplication.instance() or QApplication([])
        with patch("memory.MemoryManager", return_value=self.mem):
            n = Notch(False)
        n.timer.stop()
        self.addCleanup(n.close)

        def send(text: str):
            n.run_command(text, False, chat_only=True)
            deadline = time.monotonic() + 5.0
            while n.thinking and time.monotonic() < deadline:
                app.processEvents()
                time.sleep(0.01)
            self.assertFalse(n.thinking)

        # 1. Direct local command enters unified conversation memory
        send("what time is it")
        turns = self.mem.conversation.all_turns()
        self.assertEqual(len(turns), 1)
        self.assertEqual(turns[0].status, "completed")
        self.assertTrue(turns[0].assistant_text)

        # 2. Follow-up question answered from unified memory
        send("What did you just do?")
        turns = self.mem.conversation.all_turns()
        self.assertEqual(len(turns), 2)
        self.assertIn("what time is it", turns[1].assistant_text.lower())

        # 3. Preserve permanent memory across Chat.reset() while clearing session turns
        self.mem.remember("I prefer IntelliJ for Java projects", permanent=True)
        n.chat.reset()
        self.assertEqual(n.chat.feed.count(), 3)
        self.assertEqual(len(self.mem.conversation.all_turns()), 0)
        self.assertTrue(any("IntelliJ" in r.text for r in self.mem.inspect_memories(include_legacy=False)))


if __name__ == "__main__":
    unittest.main()
