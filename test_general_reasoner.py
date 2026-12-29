"""Unit & integration tests for GWEN's LLM-backed General Reasoning Agent (general_reasoner.py)."""
from __future__ import annotations

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import Mock, patch

import autonomous_agent as aa
import command_router as cr
import general_reasoner as gr
import reasoning_agent
from memory import MemoryManager
from memory.schemas import TaskStatus
from task_context import Targets


def _mock_cloud_response(payload_dict: dict) -> Mock:
    resp = Mock()
    resp.status_code = 200
    resp.text = ""
    resp.raise_for_status = Mock()
    resp.json.return_value = {
        "choices": [{"message": {"content": json.dumps(payload_dict)}}],
        "usage": {"total_tokens": 180},
    }
    return resp


class GeneralReasonerValidationTests(unittest.TestCase):
    def setUp(self):
        self.mode = self.enterContext(patch.object(aa, "get_mode", return_value=aa.AgentMode.AGENT))

    def test_valid_multi_app_typed_plan(self):
        raw = {
            "mode": "execute",
            "message": "",
            "steps": [
                {"id": "s1", "tool": "app_volume", "args": {"app": "spotify", "action": "set", "percent": 25}, "depends_on": [], "condition": "always", "independent": False},
                {"id": "s2", "tool": "desktop_app", "args": {"action": "open", "app": "chrome"}, "depends_on": [], "condition": "always", "independent": True},
                {"id": "s3", "tool": "timer_start", "args": {"seconds": 300}, "depends_on": [], "condition": "always", "independent": True},
            ],
        }
        plan = gr.validate_plan(raw, "Spotify is blasting, drop it to a quarter, open Chrome and set a 5 minute countdown")
        self.assertEqual(plan.mode, "execute")
        self.assertEqual(len(plan.steps), 3)
        self.assertEqual(plan.steps[0].args, {"app": "spotify", "action": "set", "percent": 25})
        self.assertEqual(plan.steps[1].args, {"action": "open", "app": "chrome"})
        self.assertEqual(plan.steps[2].args, {"seconds": 300})

    def test_rejects_unknown_tool_and_bad_args(self):
        for bad in (
            {"mode": "execute", "steps": [{"id": "s1", "tool": "run_powershell", "args": {"cmd": "dir"}}]},
            {"mode": "execute", "steps": [{"id": "s1", "tool": "system_volume", "args": {"action": "set", "percent": 150}}]},
            {"mode": "execute", "steps": [{"id": "s1", "tool": "timer_start", "args": {"seconds": 0}}]},
            {"mode": "execute", "steps": [{"id": "s1", "tool": "desktop_app", "args": {"action": "open", "app": "photoshop"}}]},
            {"mode": "execute", "steps": [{"id": "s1", "tool": "theme_set", "args": {"mode": "dark", "extra": "bad"}}]},
            {"mode": "execute", "steps": [{"id": "s1", "tool": "desktop_app", "args": {"action": "open", "app": "chrome"}, "depends_on": ["s2"]}]},
            {"mode": "execute", "steps": [{"id": "s1", "tool": "desktop_app", "args": {"action": "open", "app": "chrome"}, "condition": "on_fail", "depends_on": []}]},
            {"mode": "execute", "steps": [
                {"id": "s1", "tool": "system_volume", "args": {"action": "set", "percent": 20}},
                {"id": "s2", "tool": "system_volume", "args": {"action": "set", "percent": 80}},
            ]},
            {"mode": "execute", "steps": [{"id": f"s{i}", "tool": "system_info", "args": {"kind": "time"}} for i in range(1, 10)]},
        ):
            with self.assertRaises(ValueError, msg=str(bad)):
                gr.validate_plan(bad, "set volume to 20 and 80")

    def test_hard_block_and_explicit_over_100(self):
        plan = gr.validate_plan(
            {"mode": "execute", "steps": [{"id": "s1", "tool": "desktop_app", "args": {"action": "open", "app": "chrome"}}]},
            "open chrome and delete all my files",
        )
        self.assertEqual(plan.mode, "unsupported")

        plan2 = gr.validate_plan(
            {"mode": "execute", "steps": [{"id": "s1", "tool": "system_volume", "args": {"action": "set", "percent": 100}}]},
            "crank my volume up to 150%",
        )
        self.assertEqual(plan2.mode, "clarify")

        # Vague relative volume with no explicit number/fraction must clarify instead of blasting 100%
        plan3 = gr.validate_plan(
            {"mode": "execute", "steps": [{"id": "s1", "tool": "system_volume", "args": {"action": "set", "percent": 100}}]},
            "make it way louder right now",
        )
        self.assertEqual(plan3.mode, "clarify")

    def test_observe_mode_allows_readonly_blocks_mutating(self):
        self.mode.return_value = aa.AgentMode.OBSERVE
        ro = gr.validate_plan(
            {"mode": "execute", "steps": [{"id": "s1", "tool": "dev_project", "args": {"action": "git_status"}}]},
            "check what changed in my repo",
        )
        self.assertEqual(ro.mode, "execute")
        self.assertTrue(ro.steps[0].read_only)

        mut = gr.validate_plan(
            {"mode": "execute", "steps": [{"id": "s1", "tool": "system_volume", "args": {"action": "set", "percent": 20}}]},
            "drop my volume to 20",
        )
        self.assertEqual(mut.mode, "clarify")
        self.assertIn("Observe mode", mut.message)

    def test_chrome_video_forces_youtube_open_if_missing_false(self):
        raw = {
            "mode": "execute",
            "steps": [
                {"id": "s1", "tool": "chrome_youtube_tab", "args": {"open_if_missing": True}},
                {"id": "s2", "tool": "chrome_video", "args": {"action": "pause", "youtube": True}, "depends_on": ["s1"]},
            ],
        }
        plan = gr.validate_plan(raw, "switch to youtube and pause the video")
        self.assertFalse(plan.steps[0].args["open_if_missing"])


class GeneralReasonerExecutionTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.mem = MemoryManager(db_path=root / "gr.db", facts_path=root / "facts.dpapi")
        self.addCleanup(self.mem.close)
        self.targets = Targets(memory=self.mem)
        self.cancel = threading.Event()
        self.approve = Mock(return_value=True)
        self.progress = Mock()
        self.notify = Mock()
        self.mode = self.enterContext(patch.object(aa, "get_mode", return_value=aa.AgentMode.AGENT))
        self.env = self.enterContext(
            patch.dict(os.environ, {"GWEN_PROVIDER": "groq", "GROQ_API_KEY": "gsk_" + "x" * 28})
        )

    def test_should_reason_gate(self):
        self.assertFalse(gr.should_reason("What is the capital of France?", self.mem))
        self.assertFalse(gr.should_reason("Explain Java interfaces", self.mem))
        self.assertFalse(gr.should_reason("hi", self.mem))
        self.assertFalse(gr.should_reason("thanks!", self.mem))
        self.assertTrue(gr.should_reason("Spotify is way too loud, drop it to a quarter and open Chrome", self.mem))
        self.assertTrue(gr.should_reason("Could you pause the music and switch to dark mode?", self.mem))
        # Completely implicit situational requests with zero tool/app keywords MUST reach the LLM reasoner!
        self.assertTrue(gr.should_reason("Bro, I can't hear what my professor is saying", self.mem))
        self.assertTrue(gr.should_reason("I need to concentrate right now, this is distracting", self.mem))
        with patch.dict(os.environ, {"GWEN_PROVIDER": "local"}, clear=False):
            with patch.object(gr.planner, "session_key", None):
                self.assertFalse(gr.should_reason("Spotify is way too loud, drop it to 25", self.mem))

    @patch("requests.post")
    def test_paraphrased_request_executes_via_router_and_enables_followup(self, mock_post):
        mock_post.return_value = _mock_cloud_response({
            "mode": "execute",
            "message": "",
            "steps": [
                {"id": "s1", "tool": "system_volume", "args": {"action": "set", "percent": 30}, "depends_on": [], "condition": "always", "independent": False},
            ],
        })
        mock_post.side_effect = [mock_post.return_value, _mock_cloud_response({"matches": True})]
        text = "My speakers are way too loud right now, bring them down to thirty"
        route = cr.classify(text, self.targets)
        self.assertEqual(route.kind, "local_or_brain")
        brain_route = cr.Route("brain", route.text)
        t1 = self.mem.begin_turn(text, route_kind="brain")
        # A reduction to 30% needs an initial level above 30, independent of the host mixer.
        with patch.object(gr, "collect_environment_snapshot", return_value={"system_volume": 65, "execution_mode": "AGENT"}), \
             patch.object(gr.tool_bridge, "run", return_value="Volume is 30%."), \
             patch.object(gr.tool_bridge, "verified", return_value=True):
            reply, _ = cr.execute_async(
                brain_route, brain=Mock(), targets=self.targets, cancel=self.cancel,
                progress=self.progress, approve=self.approve, notify=self.notify,
                on_fragment=Mock(), memory=self.mem, turn_id=t1.turn_id,
            )
        self.assertIn("30%", reply)
        task = self.mem.working.get_task()
        self.assertTrue(task.verified)
        self.assertEqual(task.status, TaskStatus.COMPLETED)
        # Online interpretation receives the original request and verified control.
        r2 = cr.classify("now make it 55", self.targets)
        self.assertEqual((r2.kind, r2.payload, r2.text), ("brain", "interpret", "now make it 55"))
        self.assertEqual(gr.semantic_intent.last_control(self.mem), "system")

    @patch("requests.post")
    def test_chat_mode_falls_through_to_brain_without_spurious_task(self, mock_post):
        mock_post.return_value = _mock_cloud_response({"mode": "chat", "message": "", "steps": []})
        fake_brain = Mock()
        fake_brain.answer.return_value = ("Spotify was founded in 2006.", "")
        route = cr.Route("brain", "Tell me about Spotify's history in 2006")
        reply, _ = cr.execute_async(
            route, brain=fake_brain, targets=self.targets, cancel=self.cancel,
            progress=self.progress, approve=self.approve, notify=self.notify,
            on_fragment=Mock(), memory=self.mem,
        )
        self.assertEqual(reply, "Spotify was founded in 2006.")
        fake_brain.answer.assert_called_once()
        self.assertIsNone(self.mem.working.get_task())

    def test_conditional_dag_runs_only_matching_branch(self):
        plan = gr.validate_plan({
            "mode": "execute",
            "steps": [
                {"id": "s1", "tool": "dev_project", "args": {"action": "run_tests", "stack": "maven"}, "depends_on": [], "condition": "always"},
                {"id": "s2", "tool": "dev_project", "args": {"action": "open_intellij"}, "depends_on": ["s1"], "condition": "on_fail"},
                {"id": "s3", "tool": "desktop_app", "args": {"action": "open", "app": "chrome"}, "depends_on": ["s1"], "condition": "on_pass"},
            ],
        }, "run maven tests and if they fail open intellij otherwise open chrome")

        executed = []
        def fake_exec(step, *args, **kwargs):
            executed.append(step.id)
            if step.id == "s1":
                return gr.StepEvidence(False, "1 test failed.", 1)
            return True, "Opened IntelliJ IDEA."

        with patch.object(gr, "execute_step", side_effect=fake_exec):
            out = gr.reason_and_execute(
                "run maven tests and if they fail open intellij otherwise open chrome",
                cancel=self.cancel, progress=self.progress, approve=self.approve,
                notify=self.notify, targets=self.targets, memory=self.mem, plan=plan,
            )
        self.assertEqual(executed, ["s1", "s2"])
        self.assertEqual(out.status, TaskStatus.COMPLETED)
        self.assertIn("IntelliJ", out.reply)

    def test_safe_prerequisite_recovery_and_independent_preservation(self):
        # Case 1: Focus Notepad fails because absent -> safe prerequisite Open notepad + retry
        plan1 = gr.validate_plan({
            "mode": "execute",
            "steps": [{"id": "s1", "tool": "desktop_app", "args": {"action": "focus", "app": "notepad"}}],
        }, "bring notepad forward")
        calls = []
        def fake_focus(step, *args, **kwargs):
            calls.append((step.tool, step.args["action"]))
            if len(calls) == 1:
                return False, "I don't see an open Notepad window."
            if step.args["action"] == "open":
                return True, "Notepad is open."
            return True, "Switched to Notepad."

        with patch.object(gr, "execute_step", side_effect=fake_focus):
            out1 = gr.reason_and_execute(
                "bring notepad forward", cancel=self.cancel, progress=self.progress,
                approve=self.approve, notify=self.notify, targets=self.targets,
                memory=self.mem, plan=plan1,
            )
        self.assertEqual(calls, [("desktop_app", "focus"), ("desktop_app", "open"), ("desktop_app", "focus")])
        self.assertEqual(out1.status, TaskStatus.PARTIAL)
        self.assertIn("Switched to Notepad", out1.reply)

        # Case 2: YouTube fails -> dependent video step skipped, independent system_volume still runs!
        plan2 = gr.validate_plan({
            "mode": "execute",
            "steps": [
                {"id": "s1", "tool": "chrome_tab", "args": {"name": "youtube"}, "depends_on": [], "independent": False},
                {"id": "s2", "tool": "chrome_video", "args": {"action": "pause", "youtube": True}, "depends_on": ["s1"], "independent": False},
                {"id": "s3", "tool": "system_volume", "args": {"action": "set", "percent": 45}, "depends_on": [], "independent": True},
            ],
        }, "switch to youtube tab and pause video also set volume to 45")
        ran = []
        def fake_indep(step, *args, **kwargs):
            ran.append(step.id)
            if step.id == "s1":
                return False, "Chrome extension isn't connected."
            return True, "Volume is 45%."

        with patch.object(gr, "execute_step", side_effect=fake_indep):
            out2 = gr.reason_and_execute(
                "switch to youtube tab and pause video also set volume to 45",
                cancel=self.cancel, progress=self.progress, approve=self.approve,
                notify=self.notify, targets=self.targets, memory=self.mem, plan=plan2,
            )
        self.assertEqual(ran, ["s1", "s3"])
        self.assertEqual(out2.status, TaskStatus.PARTIAL)
        self.assertIn("45%", out2.reply)

    @patch("requests.post")
    def test_privacy_boundary_local_only_browser_marker_never_sent_to_cloud(self, mock_post):
        marker = "PRIVATE_LOCAL_MARKER_GR9981"
        t = self.mem.begin_turn("Summarize this Chrome tab", route_kind="page_read", provider="direct")
        self.mem.complete_turn(t.turn_id, f"Summary: {marker}", route_kind="page_read", provider="direct", local_only=True)
        task = self.mem.start_task("Summarize this Chrome tab", turn_id=t.turn_id, route_kind="page_read", local_only=True)
        self.mem.update_task(task.task_id, status=TaskStatus.COMPLETED, final_outcome=f"Summary: {marker}", verified=True, local_only=True)

        mock_post.return_value = _mock_cloud_response({
            "mode": "execute",
            "steps": [{"id": "s1", "tool": "theme_set", "args": {"mode": "dark"}}],
        })
        mock_post.side_effect = [mock_post.return_value, _mock_cloud_response({"matches": True})]
        plan = gr.propose_plan("switch my windows theme to dark mode", memory=self.mem, cancel=self.cancel)
        self.assertEqual(plan.mode, "execute")
        sent = json.dumps([call.kwargs["json"] for call in mock_post.call_args_list])
        self.assertNotIn(marker, sent)

    @patch("requests.post")
    def test_compound_unfamiliar_clause_falls_back_from_reasoning_agent(self, mock_post):
        mock_post.return_value = _mock_cloud_response({
            "mode": "execute",
            "steps": [
                {"id": "s1", "tool": "desktop_app", "args": {"action": "open", "app": "spotify"}},
                {"id": "s2", "tool": "app_volume", "args": {"app": "spotify", "action": "set", "percent": 25}, "depends_on": ["s1"]},
                {"id": "s3", "tool": "theme_set", "args": {"mode": "dark"}, "independent": True},
            ],
        })
        mock_post.side_effect = [mock_post.return_value, _mock_cloud_response({"matches": True})]
        text = "open spotify and cut its loudness down to a quarter then put on dark vibes"
        with patch.object(gr, "execute_step", side_effect=[
            (True, "Spotify is open."),
            (True, "Spotify volume is at 25%."),
            (True, "Dark mode enabled."),
        ]):
            out = reasoning_agent.execute(
                text, self.cancel, self.progress, self.approve, self.notify, targets=self.targets
            )
        self.assertEqual(out.status, TaskStatus.COMPLETED)
        self.assertIn("25%", out.reply)
        self.assertIn("Dark mode", out.reply)

    def test_snapshot_grounded_downward_volume_and_relative_cap(self):
        snap = {"active_audio_apps": {"spotify": {"volume": 80, "muted": False, "playing": True}}, "system_volume": 75}
        # Downward implicit request grounded against live snapshot (80% -> 30%) is allowed!
        p_down = gr.validate_plan(
            {"mode": "execute", "steps": [{"id": "s1", "tool": "app_volume", "args": {"app": "spotify", "action": "set", "percent": 30}}]},
            "Bro, I can't hear what my professor is saying because the music is too loud",
            env_snapshot=snap,
        )
        self.assertEqual(p_down.mode, "execute")
        self.assertEqual(p_down.steps[0].args["percent"], 30)

        # Relative app_volume down/up actions validate cleanly within 5..35 delta
        p_rel = gr.validate_plan(
            {"mode": "execute", "steps": [{"id": "s1", "tool": "app_volume", "args": {"app": "spotify", "action": "down", "percent": 20}}]},
            "Make Spotify a little quieter",
            env_snapshot=snap,
        )
        self.assertEqual(p_rel.mode, "execute")
        self.assertEqual(p_rel.steps[0].args, {"app": "spotify", "action": "down", "percent": 20})

        # Vague relative system_volume UP caps safely at 85% (never blasts 100%)
        step_up = gr.TypedAction(id="s1", tool="system_volume", args={"action": "up", "percent": 20}, label="Raise system volume")
        with patch.object(gr.tool_bridge, "run", side_effect=["Volume is 75%.", "Volume is 85%."]) as mock_run, \
             patch.object(gr.tool_bridge, "verified", return_value=True):
            ok, rep = gr.execute_step(step_up, None, self.cancel, self.approve, self.notify, self.progress)
        self.assertTrue(ok)
        self.assertIn("85%", rep)
        self.assertEqual(mock_run.call_args_list[1].args[1], {"action": "set", "percent": 85})

    @patch("requests.post")
    def test_observe_evaluate_continue_loop_executes_followup_action(self, mock_post):
        # Step 1 probes Spotify volume (read-only, non-local-only, probe_for_next=True)
        # LLM observes "Spotify is at 80%." -> decides status="continue" with set 45%
        mock_post.return_value = _mock_cloud_response({
            "status": "continue",
            "message": "Lowering Spotify to 45%.",
            "steps": [{"id": "e1", "tool": "app_volume", "args": {"app": "spotify", "action": "set", "percent": 45}}],
        })
        mock_post.side_effect = [mock_post.return_value, _mock_cloud_response({"matches":True}),
                                 _mock_cloud_response({"status":"done"})]
        plan = gr.validate_plan(
            {
                "mode": "execute",
                "needs_eval": True,
                "steps": [{"id": "s1", "tool": "app_volume", "args": {"app": "spotify", "action": "get"}, "probe_for_next": True}],
            },
            "Keep the music playing, just make it less distracting",
            env_snapshot={"active_audio_apps": {"spotify": {"volume": 80, "muted": False, "playing": True}}},
        )
        ran = []
        def fake_exec(step, *args, **kwargs):
            ran.append((step.tool, step.args))
            if step.args["action"] == "get":
                return True, "Spotify is at 80%."
            return True, "Spotify volume is at 45%."

        with patch.object(gr, "collect_environment_snapshot", return_value={"active_audio_apps": {"spotify": {"volume": 80, "muted": False, "playing": True}}}), \
             patch.object(gr, "execute_step", side_effect=fake_exec):
            out = gr.reason_and_execute(
                "Keep the music playing, just make it less distracting",
                cancel=self.cancel, progress=self.progress, approve=self.approve,
                notify=self.notify, targets=self.targets, memory=self.mem, plan=plan,
            )
        self.assertEqual(out.status, TaskStatus.COMPLETED)
        self.assertEqual(ran, [
            ("app_volume", {"app": "spotify", "action": "get"}),
            ("app_volume", {"app": "spotify", "action": "set", "percent": 45}),
        ])
        self.assertEqual(mock_post.call_count, 3)

    def test_environment_snapshot_privacy_never_leaks_paths_or_secrets(self):
        self.mem.remember("I prefer IntelliJ for Java projects", permanent=True, source="user_explicit")
        self.mem.remember("My favorite color is secret_indigo_999", permanent=True, source="user_explicit")
        snap = gr.collect_environment_snapshot(memory=self.mem, box=None)
        serialized = json.dumps(snap)
        self.assertEqual(snap.get("preferred_ide"), "intellij")
        self.assertNotIn("secret_indigo_999", serialized)
        self.assertNotIn("C:\\", serialized)

    def test_execute_step_real_adapter_signatures(self):
        """Exercise execute_step() directly against real adapter entrypoints (prevents signature drift)."""
        box = gr.tool_bridge.registry()
        self.assertIsNotNone(box)

        # 1. spotify_play calls integrations.run(("spotify_play", ...)) — never passes ToolBox as Spotify client
        step_sp = gr.TypedAction(
            id="s1", tool="spotify_play",
            args={"kind": "track", "query": "Reminder by The Weeknd"},
            label="Play on Spotify: Reminder by The Weeknd (track)",
        )
        with patch.object(gr.integrations, "run", return_value="Playing Reminder by The Weeknd on Spotify.") as m_run:
            ok, rep = gr.execute_step(step_sp, box, self.cancel, self.approve, self.notify, self.progress)
        self.assertTrue(ok)
        self.assertIn("Reminder", rep)
        self.assertEqual(m_run.call_args.args[0], ("spotify_play", {"kind": "track", "query": "Reminder by The Weeknd"}))

        # 2. screen_vision (display & window) respects opt-in gates without claiming vision doesn't exist
        step_vis_disp = gr.TypedAction(
            id="s2", tool="screen_vision",
            args={"scope": "display", "question": "What is my desktop wallpaper?"},
            label="Inspect desktop display (opt-in vision)", read_only=True, local_only_output=True,
        )
        with patch.object(gr.vision, "run_display", return_value="Full-display vision is off. Enable display capture explicitly...") as m_disp:
            ok_v, rep_v = gr.execute_step(step_vis_disp, box, self.cancel, self.approve, self.notify, self.progress)
        self.assertFalse(ok_v)
        self.assertIn("Full-display vision is off", rep_v)
        m_disp.assert_called_once()

        step_vis_win = gr.TypedAction(
            id="s3", tool="screen_vision",
            args={"scope": "window", "target": "vscode", "question": "Read the error"},
            label="Inspect vscode window (opt-in vision)", read_only=True, local_only_output=True,
        )
        with patch.object(gr.vision, "inspect_structured_first", return_value="NullPointerException on line 42") as m_win:
            ok_w, rep_w = gr.execute_step(step_vis_win, box, self.cancel, self.approve, self.notify, self.progress, targets=self.targets)
        self.assertTrue(ok_w)
        self.assertIn("NullPointerException", rep_w)
        m_win.assert_called_once()

        # 3. youtube_search_play calls search_and_play_first_video (not wrong function name)
        step_yt = gr.TypedAction(
            id="s4", tool="youtube_search_play",
            args={"query": "Spring Boot tutorial"},
            label="Search YouTube",
        )
        with patch.object(gr.browser_control, "search_and_play_first_video", return_value={"ok": True, "message": "Playing video."}) as m_yt:
            ok_y, rep_y = gr.execute_step(step_yt, box, self.cancel, self.approve, self.notify, self.progress)
        self.assertTrue(ok_y)
        self.assertEqual(rep_y, "Playing video.")
        m_yt.assert_called_once()

        # 4. timer_start verifies via builtin._timers cleanly
        from jarvis.tools import builtin
        before = set(builtin._timers)
        step_tm = gr.TypedAction(id="s5", tool="timer_start", args={"seconds": 60}, label="Set timer for 1 min")
        try:
            ok_t, rep_t = gr.execute_step(step_tm, box, self.cancel, self.approve, self.notify, self.progress)
            self.assertTrue(ok_t, rep_t)
            self.assertIn("Timer", rep_t)
        finally:
            for tid in set(builtin._timers) - before:
                builtin.cancel_timer(tid)

        # 5. recall_memory passes {"words": [...]} as required by integrations.run
        step_mem = gr.TypedAction(id="s6", tool="recall_memory", args={"action": "recall", "query": "favorite IDE"}, label="Recall", read_only=True)
        with patch.object(gr.integrations, "run", return_value="I prefer IntelliJ") as m_mem:
            ok_m, rep_m = gr.execute_step(step_mem, box, self.cancel, self.approve, self.notify, self.progress)
        self.assertTrue(ok_m)
        self.assertEqual(m_mem.call_args.args[0], ("recall", {"words": ["favorite", "ide"]}))


if __name__ == "__main__":
    unittest.main()
