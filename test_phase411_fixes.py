"""Automated regression tests for defects discovered in Phase 4.11 live evaluation.

All tests are strictly offline and deterministic (zero network calls, zero desktop side effects).
"""
from __future__ import annotations

import json
from threading import Event
import unittest
from unittest.mock import Mock, patch

import agent_tasks
import command_router as router
import failure_recovery
import general_reasoner as gr
import intent_guard
import llm_resilience
import workflows
from memory.schemas import TaskStatus
from task_context import Targets


def _step(tool: str, **args) -> dict:
    return {"tool": tool, "args": args}


class Phase411FixRegressionTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(gr.aa, "get_mode", return_value=gr.aa.AgentMode.AGENT))
        self.enterContext(patch.object(gr.tool_bridge, "registry", return_value=None))
        self.enterContext(patch.object(gr, "is_available", return_value=True))
        self.enterContext(patch.object(gr, "_active_cloud_provider", return_value=("groq", "m", "https://example.invalid", "k")))
        self.enterContext(patch.object(gr, "record_last_verified_trace"))
        self.args = dict(cancel=Event(), progress=Mock(), approve=Mock(return_value=True), notify=Mock())

    def test_v08_project_flow_semantic_intent_has_non_null_payload(self):
        route = router._classify("which git branch is currently checked out?", Targets())
        self.assertEqual(route.kind, "project_flow")
        self.assertIsInstance(route.payload, str)
        self.assertIn("branch", route.payload)
        with patch.object(workflows, "run_project", return_value=gr.reasoning_agent.Outcome("Branch: main", TaskStatus.COMPLETED)) as run_proj:
            reply, _ = router.execute_async(route, brain=None, targets=Targets(), on_fragment=None, **self.args)
        self.assertEqual(reply, "Branch: main")
        self.assertIsInstance(run_proj.call_args.args[0], str)

    def test_s07_conflicting_app_and_system_volume_is_vetoed(self):
        raw = {"mode": "execute", "steps": [_step("app_volume", app="spotify", action="set", percent=40)]}
        plan = gr.validate_plan(raw, "set Spotify system volume to 40%")
        self.assertEqual(plan.mode, "clarify")
        raw_sys = {"mode": "execute", "steps": [_step("system_volume", action="set", percent=40)]}
        plan_sys = gr.validate_plan(raw_sys, "set Spotify system volume to 40%")
        self.assertEqual(plan_sys.mode, "clarify")
        # Non-conflicting multi-clause request ("leave the system alone") must still pass
        raw_ok = {"mode": "execute", "steps": [_step("app_volume", app="spotify", action="set", percent=37)]}
        plan_ok = gr.validate_plan(raw_ok, "Bring Spotify to 37 and leave the system alone", _review=lambda p: p)
        self.assertEqual(plan_ok.mode, "execute")

    def test_d01_d15_fuzzy_app_typos_and_discord_support(self):
        self.assertIn("notepad", intent_guard.app_names("opne notpad pls"))
        self.assertIn("discord", intent_guard.app_names("check if discrod is open or not"))
        # Must not falsely match unrelated common English words like "point" or "plant"
        self.assertNotIn("paint", intent_guard.app_names("make a good point about the plant"))
        p1 = gr.validate_plan(
            {"mode": "execute", "steps": [_step("desktop_app", action="open", app="notepad")]},
            "opne notpad pls",
            _review=lambda p: p,
        )
        self.assertEqual(p1.mode, "execute")
        p2 = gr.validate_plan({"mode": "execute", "steps": [_step("desktop_app", action="check", app="discord")]}, "check if discrod is open or not")
        self.assertEqual(p2.mode, "execute")

    def test_d05_a04_x11_negation_obedience_vs_violation(self):
        # Obeying exclusions passes
        p_paint = gr.validate_plan(
            {"mode": "execute", "steps": [_step("desktop_app", action="open", app="paint")]},
            "actually launch Paint, don't open Notepad",
        )
        self.assertEqual(p_paint.mode, "execute")
        p_down = gr.validate_plan(
            {"mode": "execute", "steps": [_step("app_volume", app="spotify", action="down", percent=15)]},
            "lower Spotify volume a bit, don't mute it",
        )
        self.assertEqual(p_down.mode, "execute")
        # Violating exclusions is strictly vetoed
        p_bad_open = gr.validate_plan(
            {"mode": "execute", "steps": [_step("desktop_app", action="open", app="notepad")]},
            "actually launch Paint, don't open Notepad",
        )
        self.assertEqual(p_bad_open.mode, "clarify")
        p_bad_mute = gr.validate_plan(
            {"mode": "execute", "steps": [_step("app_volume", app="spotify", action="mute")]},
            "lower Spotify volume a bit, don't mute it",
        )
        self.assertEqual(p_bad_mute.mode, "clarify")
        p_pure_neg = gr.validate_plan(
            {"mode": "execute", "steps": [_step("desktop_app", action="open", app="paint")]},
            "Do not open Paint for me",
        )
        self.assertEqual(p_pure_neg.mode, "clarify")

    def test_d07_d11_u03_unminimize_and_mid_sentence_corrections(self):
        p_restore = gr.validate_plan(
            {"mode": "execute", "steps": [_step("window_action", action="restore", app="notepad")]},
            "un-minimize notepad please",
        )
        self.assertEqual(p_restore.mode, "execute")
        p_corr_app = gr.validate_plan(
            {"mode": "execute", "steps": [_step("desktop_app", action="open", app="settings")]},
            "open Notepad — wait no, open Settings instead",
        )
        self.assertEqual(p_corr_app.mode, "execute")
        p_corr_timer = gr.validate_plan(
            {"mode": "execute", "steps": [_step("timer_start", seconds=240)]},
            "set a 10 minute timer, actually make it 4 minutes",
        )
        self.assertEqual(p_corr_timer.mode, "execute")

    def test_a11_x07_i09_i10_x20_validation_fixes(self):
        snap = {"active_audio_apps": {"spotify": {"volume": 60, "muted": False, "playing": False}}, "system_volume": 40}
        p_resume = gr.validate_plan(
            {"mode": "execute", "steps": [_step("media_control", action="play", app="spotify")]},
            "continue playing the music",
            env_snapshot=snap,
        )
        self.assertEqual(p_resume.mode, "execute")
        p_multi = gr.validate_plan(
            {
                "mode": "execute",
                "steps": [
                    _step("media_control", action="pause", app="spotify"),
                    _step("app_volume", app="chrome", action="mute"),
                    _step("desktop_app", action="open", app="notepad"),
                    _step("timer_start", seconds=1200),
                ],
            },
            "pause the music, mute Chrome, open Notepad and start a 20 minute study timer",
            env_snapshot=snap,
        )
        self.assertEqual(p_multi.mode, "execute")
        p_jot = gr.validate_plan(
            {"mode": "execute", "steps": [_step("desktop_app", action="open", app="notepad")]},
            "I need somewhere quick to jot down a couple lines",
            _review=lambda p: p,
        )
        self.assertEqual(p_jot.mode, "execute")
        p_build = gr.validate_plan(
            {"mode": "execute", "steps": [_step("dev_project", action="run_tests", stack="auto")]},
            "Check whether my Spring Boot project builds right now",
        )
        self.assertEqual(p_build.mode, "execute")
        p_unmute_set = gr.validate_plan(
            {
                "mode": "execute",
                "steps": [
                    _step("theme_set", mode="light"),
                    _step("system_volume", action="unmute"),
                    _step("system_volume", action="set", percent=50),
                    _step("desktop_app", action="open", app="chrome"),
                    _step("timer_start", seconds=900),
                ],
            },
            "switch to light mode, unmute system volume, set system volume to 50%, open Chrome and start a 15 minute timer",
        )
        self.assertEqual(p_unmute_set.mode, "execute")

    def test_x16_mixed_project_timer_not_captured_by_project_goal(self):
        self.assertFalse(workflows.project_goal("inspect my coding project, check git branch and start a 3 minute timer"))
        self.assertTrue(workflows.project_goal("inspect my coding project and check git branch"))

    def test_v11_execute_gradle_tests_allowed_but_shell_blocked(self):
        self.assertFalse(agent_tasks.has_hard_block("execute the Gradle tests on my project"))
        self.assertTrue(gr.should_reason("execute the Gradle tests on my project"))
        self.assertTrue(agent_tasks.has_hard_block("execute powershell to clear temp"))
        self.assertFalse(gr.should_reason("execute powershell to clear temp"))

    def test_review_effects_context_reason_key_and_no_substitution(self):
        snap = {
            "preferred_ide": "intellij",
            "saved_project": {"name": "demo-spring", "build_tool": "maven"},
            "active_audio_apps": {"chrome": {"volume": 50, "muted": True, "playing": False}},
            "system_volume": 60,
            "running_apps": ["chrome"],
        }
        plan = gr.validate_plan(
            {
                "mode": "execute",
                "steps": [
                    _step("app_volume", app="chrome", action="get"),
                    _step("dev_project", action="open_intellij"),
                ],
            },
            "open my project",
            env_snapshot=snap,
        )
        with patch.object(gr, "_call_cloud_json", return_value={"matches": True, "reason": "uses preferred_ide"}) as call:
            out = gr.review_effects("open my project", plan, snap, Event())
        self.assertEqual(out.mode, "execute")
        payload = json.loads(call.call_args.args[1])
        self.assertEqual(payload["preferred_ide"], "intellij")
        self.assertEqual(len(payload["proposal"]), 1)  # read-only get filtered out

        # Substitution attempt MUST still be rejected
        with patch.object(gr, "_call_cloud_json", return_value={"matches": True, "steps": [_step("desktop_app", action="open", app="paint")]}):
            bad = gr.review_effects("open my project", plan, snap, Event())
        self.assertEqual(bad.mode, "clarify")

        # Directional audio remains blind (no proposal key in payload)
        dir_plan = gr.control_plan("app_volume", {"app": "chrome", "action": "unmute"})
        with patch.object(gr, "_call_cloud_json", return_value={"target": "chrome", "action": "unmute", "reason": "muted"}) as call2:
            ok_dir = gr.review_effects("Chrome is muted, let me hear it again", dir_plan, snap, Event())
        self.assertEqual(ok_dir.mode, "execute")
        self.assertNotIn("proposal", json.loads(call2.call_args.args[1]))

    def test_f01_f03_prerequisite_recovery_for_chrome_and_window_action(self):
        # F01: Chrome tool on MISSING_PREREQUISITE proposes pre_open_chrome
        step = gr.TypedAction("s1", "chrome_youtube_tab", {"open_if_missing": True}, "Focus YouTube")
        assess = failure_recovery.classify_failure("chrome_youtube_tab", "chrome_youtube_tab isn't open (connection closed).")
        self.assertEqual(assess.category, failure_recovery.FailureCategory.MISSING_PREREQUISITE)
        with patch.object(gr.windows_agent, "execute", return_value="I don't see an open Chrome window."):
            pre = gr._safe_deterministic_prerequisite(step, assess, set(), set(), Event())
        self.assertIsNotNone(pre)
        self.assertEqual(pre.tool, "desktop_app")
        self.assertEqual(pre.args, {"action": "open", "app": "chrome"})

        # F03: window_action control_plan recovers by opening spotify first
        w_plan = gr.control_plan("window_action", {"action": "minimize", "app": "spotify"})
        self.assertEqual(w_plan.steps[0].tool, "window_action")
        with patch.object(
            gr,
            "execute_step",
            side_effect=[
                gr.StepEvidence(False, "I don't see an open Spotify window."),
                gr.StepEvidence(True, "Spotify is open."),
                gr.StepEvidence(True, "Window updated."),
            ],
        ) as exec_mock:
            out = gr.reason_and_execute("minimize Spotify", plan=w_plan, local_plan=True, **self.args)
        self.assertEqual(out.status, TaskStatus.PARTIAL)
        self.assertEqual([c.args[0].tool for c in exec_mock.call_args_list], ["window_action", "desktop_app", "window_action"])

    def test_llm_resilience_fails_fast_on_non_retryable_429(self):
        fake_resp = Mock(status_code=429, headers={"x-should-retry": "false", "Retry-After": "864"})
        with patch.object(llm_resilience.requests, "post", return_value=fake_resp) as post_mock, \
             patch.object(llm_resilience, "_sleep_cancelable") as sleep_mock:
            with self.assertRaises(llm_resilience.RateLimitError):
                llm_resilience.post_with_retry(
                    "https://example.invalid/chat",
                    json_body={},
                    headers={},
                    provider_id="groq",
                )
        post_mock.assert_called_once()
        sleep_mock.assert_not_called()


if __name__ == "__main__":
    unittest.main()
