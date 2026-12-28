"""Phase 4.9.5 fault-injection tests for evidence-based failure classification & safe replanning.

Covers disconnection, refusal, uncertainty, timeouts, target drift, readback mismatch,
confirmed safe prerequisites, independent-step continuation, and the hard invariant:
NEVER replay a possibly completed write.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import time
import unittest
from unittest.mock import Mock, patch

import agent_tasks
import autonomous_agent as aa
import failure_recovery as fr
import general_reasoner as gr
import recovery
from memory import MemoryManager
from memory.schemas import TaskStatus
from task_context import Targets


def _mock_cloud_json(payload: dict) -> Mock:
    resp = Mock()
    resp.status_code = 200
    resp.text = ""
    resp.raise_for_status = Mock()
    resp.json.return_value = {
        "choices": [{"message": {"content": json.dumps(payload)}}],
        "usage": {"total_tokens": 110},
    }
    return resp


class FailureClassificationTests(unittest.TestCase):
    def test_classification_matrix_enforces_write_safety(self):
        cases = [
            ("spotify_play", "Stopped by user.", False, None, fr.FailureCategory.CANCELLED, True, False, False, False),
            ("spotify_play", "Cancelled.", False, InterruptedError(), fr.FailureCategory.CANCELLED, True, False, False, False),
            ("app_volume", "Windows denied audio access.", False, PermissionError(), fr.FailureCategory.REFUSAL, False, False, False, True),
            ("desktop_app", "Observe mode allows inspection only.", False, None, fr.FailureCategory.REFUSAL, False, False, False, False),
            ("spotify_play", "Request timed out.", False, TimeoutError(), fr.FailureCategory.TIMEOUT, True, False, False, True),
            ("spotify_play", "Playback could not be verified.", False, None, fr.FailureCategory.UNCERTAIN_WRITE, True, False, False, True),
            ("chrome_video", "The active tab changed. Please ask again.", False, None, fr.FailureCategory.TARGET_DRIFT, True, False, False, True),
            ("system_volume", "Volume mismatch: still at 80%.", False, None, fr.FailureCategory.READBACK_MISMATCH, True, False, False, True),
            ("desktop_app", "I don't see an open Notepad window.", False, None, fr.FailureCategory.MISSING_PREREQUISITE, False, True, True, True),
            ("app_volume", "No mixer session for Spotify.", False, None, fr.FailureCategory.MISSING_PREREQUISITE, False, True, True, True),
            ("chrome_tab", "Chrome extension isn't connected.", False, None, fr.FailureCategory.DISCONNECTED, False, False, True, True),
            ("spotify_play", "Spotify isn't linked.", False, ConnectionError(), fr.FailureCategory.DISCONNECTED, True, False, False, True),
        ]
        for tool, rep, ro, exc, cat, unc, retry, prereq, indep in cases:
            with self.subTest(tool=tool, rep=rep):
                a = fr.classify_failure(tool, rep, read_only=ro, exc=exc)
                self.assertEqual(a.category, cat)
                self.assertEqual(a.write_outcome_uncertain, unc)
                self.assertEqual(a.may_retry_step, retry)
                self.assertEqual(a.may_insert_prerequisite, prereq)
                self.assertEqual(a.may_continue_independent, indep)

    def test_resource_independence_protects_shared_apps_and_media(self):
        self.assertFalse(fr.is_step_independent("spotify_play", {}, "", "app_volume", {"app": "spotify"}, ""))
        self.assertFalse(fr.is_step_independent("spotify_play", {}, "", "media_control", {"action": "pause"}, ""))
        self.assertFalse(fr.is_step_independent("chrome_tab", {"name": "youtube"}, "", "chrome_video", {"action": "pause"}, ""))
        self.assertTrue(fr.is_step_independent("spotify_play", {}, "", "system_volume", {"action": "set", "percent": 40}, ""))
        self.assertTrue(fr.is_step_independent("chrome_tab", {"name": "youtube"}, "", "timer_start", {"seconds": 300}, ""))
        self.assertTrue(fr.is_step_independent("chrome_tab", {"name": "youtube"}, "", "theme_set", {"mode": "dark"}, ""))


class FaultInjectionTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.mem = MemoryManager(db_path=root / "fr.db", facts_path=root / "facts.dpapi")
        self.addCleanup(self.mem.close)
        self.targets = Targets(memory=self.mem)
        self.cancel = threading.Event()
        self.approve = Mock(return_value=True)
        self.progress = Mock()
        self.notify = Mock()
        self.mode = self.enterContext(patch.object(aa, "get_mode", return_value=aa.AgentMode.AGENT))
        self.env = self.enterContext(
            patch.dict(os.environ, {"GWEN_PROVIDER": "groq", "GROQ_API_KEY": "gsk_" + "r" * 28})
        )
        self.enterContext(patch.object(gr, "collect_environment_snapshot", return_value={"execution_mode": "AGENT"}))

    def test_fault_injection_timeout_never_replays_write_and_continues_independent(self):
        plan = gr.validate_plan({
            "mode": "execute",
            "steps": [
                {"id": "s1", "tool": "spotify_play", "args": {"kind": "track", "query": "After Hours"}},
                {"id": "s2", "tool": "app_volume", "args": {"app": "spotify", "action": "set", "percent": 25}, "depends_on": ["s1"]},
                {"id": "s3", "tool": "system_volume", "args": {"action": "set", "percent": 35}, "independent": True},
            ],
        }, "play after hours, set spotify to 25 and set volume to 35")

        ran = []
        def fake_exec(step, *args, **kwargs):
            ran.append(step.tool)
            if step.tool == "spotify_play":
                raise TimeoutError("Spotify API timed out")
            return True, "Volume is 35%."

        with patch.object(gr, "execute_step", side_effect=fake_exec):
            out = gr.reason_and_execute(
                "play after hours, set spotify to 25 and set volume to 35",
                cancel=self.cancel, progress=self.progress, approve=self.approve,
                notify=self.notify, targets=self.targets, memory=self.mem, plan=plan,
            )
        # spotify_play ran ONCE (NEVER replayed!), dependent app_volume skipped, independent system_volume succeeded!
        self.assertEqual(ran, ["spotify_play", "system_volume"])
        self.assertEqual(out.status, TaskStatus.PARTIAL)
        self.assertIn("35%", out.reply)
        task = self.mem.working.get_task()
        obs = [o for o in task.observations if o.get("source") == "failure_classifier"]
        self.assertEqual(obs[0]["metadata"]["category"], "timeout")
        self.assertTrue(obs[0]["metadata"]["write_outcome_uncertain"])

    @patch("requests.post")
    def test_fault_injection_uncertain_write_blocks_llm_replan_replay(self, mock_post):
        # Adversarial LLM replan tries to replay completed notepad open AND uncertain spotify_play!
        mock_post.return_value = _mock_cloud_json({
            "mode": "execute",
            "message": "Retry everything",
            "steps": [
                {"id": "r1", "tool": "desktop_app", "args": {"action": "open", "app": "notepad"}},
                {"id": "r2", "tool": "spotify_play", "args": {"kind": "track", "query": "Blinding Lights"}},
                {"id": "r3", "tool": "timer_start", "args": {"seconds": 300}},
            ],
        })
        plan = gr.validate_plan({
            "mode": "execute",
            "steps": [
                {"id": "s1", "tool": "desktop_app", "args": {"action": "open", "app": "notepad"}},
                {"id": "s2", "tool": "spotify_play", "args": {"kind": "track", "query": "Blinding Lights"}},
                # Not explicitly marked independent -> exercises LLM replan branch!
                {"id": "s3", "tool": "app_volume", "args": {"app": "spotify", "action": "set", "percent": 20}, "depends_on": ["s2"]},
            ],
        }, "open notepad, play blinding lights and set spotify to 20 and start a 5 minute timer")

        ran = []
        def fake_exec(step, *args, **kwargs):
            ran.append((step.tool, step.args))
            if step.tool == "desktop_app":
                return True, "Notepad is open."
            if step.tool == "spotify_play":
                return False, "Playback could not be verified."
            if step.tool == "timer_start":
                return True, "Timer set for 5 minutes."
            raise AssertionError(f"Unexpected step: {step}")

        with patch.object(gr, "execute_step", side_effect=fake_exec):
            out = gr.reason_and_execute(
                "open notepad, play blinding lights and set spotify to 20 and start a 5 minute timer",
                cancel=self.cancel, progress=self.progress, approve=self.approve,
                notify=self.notify, targets=self.targets, memory=self.mem, plan=plan,
            )
        # Neither desktop_app(open, notepad) nor uncertain spotify_play was replayed! Only fresh timer_start ran!
        self.assertEqual(ran, [
            ("desktop_app", {"action": "open", "app": "notepad"}),
            ("spotify_play", {"kind": "track", "query": "Blinding Lights"}),
            ("timer_start", {"seconds": 300}),
        ])
        self.assertEqual(out.status, TaskStatus.PARTIAL)

    def test_fault_injection_disconnection_recovers_closed_chrome_once_never_loops(self):
        plan = gr.validate_plan({
            "mode": "execute",
            "steps": [
                {"id": "s1", "tool": "chrome_tab", "args": {"name": "github"}},
                {"id": "s2", "tool": "theme_set", "args": {"mode": "dark"}, "independent": True},
            ],
        }, "switch to github tab and enable dark mode")

        ran = []
        def fake_exec(step, *args, **kwargs):
            ran.append((step.tool, step.args))
            if step.tool == "chrome_tab":
                return False, "Chrome extension isn't connected."
            if step.tool == "desktop_app":
                return True, "Chrome is open."
            if step.tool == "theme_set":
                return True, "Dark mode enabled."
            return False, "failed"

        # Chrome is confirmed closed -> safe prerequisite Open chrome inserted ONCE, retry still disconnected -> does NOT loop, continues theme_set!
        with patch.object(gr.windows_agent, "execute", return_value="I don't see an open Chrome window."), \
             patch.object(gr, "execute_step", side_effect=fake_exec):
            out = gr.reason_and_execute(
                "switch to github tab and enable dark mode",
                cancel=self.cancel, progress=self.progress, approve=self.approve,
                notify=self.notify, targets=self.targets, memory=self.mem, plan=plan,
            )
        self.assertEqual(ran, [
            ("chrome_tab", {"name": "github"}),
            ("desktop_app", {"action": "open", "app": "chrome"}),
            ("chrome_tab", {"name": "github"}),
            ("theme_set", {"mode": "dark"}),
        ])
        self.assertEqual(out.status, TaskStatus.PARTIAL)
        self.assertIn("Dark mode enabled.", out.reply)

    def test_fault_injection_refusal_never_retries_continues_unrelated_step(self):
        plan = gr.validate_plan({
            "mode": "execute",
            "steps": [
                {"id": "s1", "tool": "app_volume", "args": {"app": "spotify", "action": "set", "percent": 20}},
                {"id": "s2", "tool": "theme_set", "args": {"mode": "dark"}, "independent": True},
            ],
        }, "set spotify volume to 20 and enable dark mode")

        ran = []
        def fake_exec(step, *args, **kwargs):
            ran.append(step.tool)
            if step.tool == "app_volume":
                raise PermissionError("Windows denied audio access")
            return True, "Dark mode enabled."

        with patch.object(gr, "execute_step", side_effect=fake_exec):
            out = gr.reason_and_execute(
                "set spotify volume to 20 and enable dark mode",
                cancel=self.cancel, progress=self.progress, approve=self.approve,
                notify=self.notify, targets=self.targets, memory=self.mem, plan=plan,
            )
        self.assertEqual(ran, ["app_volume", "theme_set"])
        self.assertEqual(out.status, TaskStatus.PARTIAL)
        obs = [o for o in self.mem.working.get_task().observations if o.get("source") == "failure_classifier"]
        self.assertEqual(obs[0]["metadata"]["category"], "refusal")

    def test_fault_injection_target_drift_and_readback_mismatch_never_replay(self):
        plan = gr.validate_plan({
            "mode": "execute",
            "steps": [
                {"id": "s1", "tool": "chrome_video", "args": {"action": "pause", "youtube": True}},
                {"id": "s2", "tool": "system_volume", "args": {"action": "set", "percent": 50}, "independent": True},
                {"id": "s3", "tool": "timer_start", "args": {"seconds": 120}, "independent": True},
            ],
        }, "pause youtube video, set volume to 50 and start a 2 minute timer")

        ran = []
        def fake_exec(step, *args, **kwargs):
            ran.append(step.tool)
            if step.tool == "chrome_video":
                return False, "The active tab changed. Please ask again."
            if step.tool == "system_volume":
                return False, "Volume mismatch: still at 80%."
            return True, "Timer set for 2 minutes."

        with patch.object(gr, "execute_step", side_effect=fake_exec):
            out = gr.reason_and_execute(
                "pause youtube video, set volume to 50 and start a 2 minute timer",
                cancel=self.cancel, progress=self.progress, approve=self.approve,
                notify=self.notify, targets=self.targets, memory=self.mem, plan=plan,
            )
        # Neither drifted chrome_video nor mismatched system_volume was replayed; independent timer still succeeded!
        self.assertEqual(ran, ["chrome_video", "system_volume", "timer_start"])
        self.assertEqual(out.status, TaskStatus.PARTIAL)
        cats = [o["metadata"]["category"] for o in self.mem.working.get_task().observations if o.get("source") == "failure_classifier"]
        self.assertEqual(cats, ["target_drift", "readback_mismatch"])

    def test_recovery_revise_refuses_retry_on_timeout_or_observe_refusal(self):
        failed = agent_tasks.Step("window_action", {"app": "notepad", "action": "minimize"}, "minimize notepad")
        indep = agent_tasks.Step("volume", {"action": "set", "percent": 40}, "Set system volume to 40%")
        # Observe mode refusal -> returns None immediately (never asks planner or continues)
        with patch.object(recovery.planner.worker, "ask", side_effect=AssertionError):
            res = recovery.revise(
                failed, "Observe mode allows inspection only.", [indep], [],
                self.cancel, time.monotonic() + 30, self.approve,
            )
        self.assertIsNone(res)

        # Timeout on window_action -> NEVER offers "0=open notepad" retry, only independent volume step!
        with patch.object(recovery.planner.worker, "ask", return_value={"steps": ["1"]}) as ask:
            res2 = recovery.revise(
                failed, "Timed out.", [indep], [],
                self.cancel, time.monotonic() + 30, self.approve,
            )
        self.assertEqual(res2, [indep])
        self.assertNotIn("0=open notepad", ask.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
