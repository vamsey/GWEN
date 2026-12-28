"""Route-to-memory tests. All desktop, browser and media effects are simulated."""
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import Mock, patch

import agent_tasks as a
import autonomous_agent as aa
import command_router as router
import reasoning_agent as agent
from memory import MemoryManager
from memory.schemas import TaskStatus
from task_context import Targets

F1 = ("open spotify and play brooklyn baby,then minimize spotify and then open chrome "
      "and switch to youtube tab also set system volume to 72%")
F2 = F1.replace(" also ", " and ")


class CoordinatorTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.mem = MemoryManager(db_path=root/"test.db", facts_path=root/"facts.dpapi")
        self.addCleanup(self.mem.close)
        self.targets = Targets(memory=self.mem)
        self.cancel = Event()
        self.approve = Mock(return_value=True)
        self.mode = self.enterContext(patch.object(aa, "get_mode", return_value=aa.AgentMode.AGENT))
        self.ask = self.enterContext(patch.object(a.planner.worker, "ask", side_effect=AssertionError))
        self.box = a.tool_bridge.registry()
        from jarvis import chrome_bridge, spotify
        self.bridge = self.enterContext(patch.object(chrome_bridge, "get")).return_value
        self.bridge.connected = True
        self.tabs = []
        self.bridge.call.side_effect = self.chrome
        self.enterContext(patch.object(spotify, "client"))
        self.play = self.enterContext(patch.object(a.integrations, "playback",
                                                   return_value="Playing Brooklyn Baby on Spotify."))
        self.enterContext(patch.object(a.planner.desktop, "execute", return_value="Switched to Chrome."))
        self.enterContext(patch.object(a.planner.desktop, "verified", return_value=True))
        self.tool = self.enterContext(patch.object(a.tool_bridge, "run", side_effect=self.control))

    def chrome(self, op, args=None):
        if op == "tabs":
            return self.tabs
        if op == "open":
            tab = dict(id=9, url=args["url"], active=True, title="YouTube")
            self.tabs.append(tab)
            return tab
        if op == "activate":
            self.tabs[0]["active"] = True
            return
        raise AssertionError(op)

    @staticmethod
    def control(name, args, *_):
        if name == "window_action":
            return "Window updated."
        return f"Volume is {args['percent']}%."

    def send(self, text):
        route = router.classify(text, self.targets)
        self.assertEqual(route.kind, "agent")
        turn = self.mem.begin_turn(text, route_kind=route.kind, resolved_text=route.text)
        reply, _ = router.execute_async(route, brain=None, targets=self.targets, cancel=self.cancel,
                                        progress=Mock(), approve=self.approve, notify=Mock(),
                                        on_fragment=None, memory=self.mem, turn_id=turn.turn_id)
        self.ask.assert_not_called()
        return reply, self.mem.working.get_task()

    def test_f1_connectors(self):
        for join in ("also", "plus", "and also", ", also"):
            with self.subTest(join=join):
                reply, task = self.send(F1.replace("also", join))
                self.assertTrue(task.verified, reply)
                self.assertEqual([s.kind for s in task.completed_steps],
                                 ["desktop", "spotify_play", "window_action", "desktop",
                                  "ensure_youtube", "volume"])
                self.assertEqual(self.play.call_args.args[1]["query"], "brooklyn baby")
                self.assertEqual(len(task.plan_steps), 6)
                self.assertFalse(task.pending_steps)
                self.assertIn("72%", reply)

    def test_f2_create_once_then_activate(self):
        self.assertTrue(self.send(F2)[1].verified)
        self.tabs[0]["active"] = False
        self.assertTrue(self.send("switch to youtube tab")[1].verified)
        self.assertEqual(len(self.tabs), 1)
        self.assertEqual(self.tabs[0]["url"], "https://www.youtube.com/")
        self.assertTrue(self.tabs[0]["active"])

    def test_f2_failed_navigation_continues_independent_volume(self):
        self.bridge.call.side_effect = [[], dict(id=5, url="https://example.org/")]
        reply, task = self.send(F2)
        self.assertIn("72%", reply)
        self.assertEqual(task.status, TaskStatus.PARTIAL)
        self.assertFalse(task.verified)
        self.assertEqual(self.play.call_count, 1)

    def test_f2_video_negative(self):
        reply, task = self.send("switch to youtube tab and pause youtube video then set system volume to 72%")
        self.assertEqual(task.status, TaskStatus.PARTIAL, reply)
        self.assertEqual([c.args[0] for c in self.bridge.call.call_args_list], ["tabs"])
        self.assertIn("72%", reply)

    def test_f3_followup_and_reset(self):
        self.assertTrue(self.send("raise system volume to 94")[1].verified)
        self.assertTrue(self.send("now make it 22")[1].verified)
        self.assertEqual([c.args[1]["percent"] for c in self.tool.call_args_list], [94, 22])
        self.mem.clear_session()
        self.assertEqual(router.classify("now make it 22", self.targets).kind, "clarify")

    def test_readback_mismatch_and_expiry(self):
        self.tool.side_effect = None
        self.tool.return_value = "Volume is 41%."
        self.assertFalse(self.send("set system volume to 94%")[1].verified)
        self.assertEqual(router.classify("now make it 22", self.targets).kind, "clarify")
        self.send("set system volume to 41%")
        with patch("time.time", return_value=10**12):
            self.assertEqual(router.classify("now make it 22", self.targets).kind, "clarify")

    def test_mode_and_limits(self):
        self.send("set system volume to 20%")
        self.assertEqual(router.classify("now make it 101", self.targets).kind, "clarify")
        self.mode.return_value = aa.AgentMode.OBSERVE
        self.assertEqual(router.classify("now make it 22", self.targets).kind, "clarify")
        self.assertEqual(self.tool.call_count, 1)
        with self.assertRaises(ValueError):
            agent.prepare([a.Step("volume", {"action":"set","percent":99}, "volume")],
                          "set system volume to 19%")

    def test_cancel_during_lookup(self):
        def stop(*args):
            self.cancel.set()
            return []
        self.bridge.call.side_effect = stop
        self.send(F2)
        self.assertEqual(self.bridge.call.call_count, 1)
        self.assertFalse(any(c.args[0] == "volume" for c in self.tool.call_args_list))

    def test_recovery_counts_towards_limit(self):
        with patch.object(a, "perform", return_value=(False, "No mixer session")), \
             patch.object(a.recovery, "revise", return_value=[a.Step("clock", {}, "time")]*8):
            reply, task = self.send(F1)
        self.assertIn("limit", reply)
        self.assertFalse(task.verified)

    def test_ambiguous_tab_inventory_does_not_open(self):
        self.bridge.call.side_effect = None
        self.bridge.call.return_value = None
        reply, task = self.send("switch to youtube tab")
        self.assertFalse(task.verified, reply)
        self.assertEqual(self.bridge.call.call_count, 1)

    def test_cross_app_control_cannot_change_system_level(self):
        with self.assertRaises(ValueError):
            agent.prepare([a.Step("volume", {"action": "set", "percent": 25}, "volume")],
                          "set spotify volume to 25%")

    def test_denied_revision_has_no_effect(self):
        self.approve.side_effect = [True, False]
        self.bridge.call.side_effect = RuntimeError
        reply, task = self.send(F2)
        self.assertIn("skipped", reply)
        self.assertEqual(task.status, TaskStatus.PARTIAL)
        self.assertFalse(any(c.args[0] == "volume" for c in self.tool.call_args_list))

    def test_structured_planner_contract(self):
        ids = [{"slot": 1, "tool": "desktop"}, {"slot": 2, "tool": "timer"}]
        req = "open chrome then give me a twenty minute timer"
        steps = a.validate_proposal(ids, req, self.box)
        self.assertEqual(steps[1].args, {"seconds": 1200})
        for bad in (ids[:1], ids[::-1], ids + ids, ["open chrome", "timer"],
                    [dict(ids[0], slot=True), ids[1]], [ids[0], dict(ids[1], seconds=1)],
                    [ids[0], dict(ids[1], tool="volume")], [ids[0], ids[0]]):
            with self.subTest(proposal=bad), self.assertRaises(ValueError):
                a.validate_proposal(bad, req, self.box)

    def test_native_batch_must_match_source(self):
        from jarvis_tools.base import ToolCall
        calls = [ToolCall("1", "volume", {"action":"set", "percent":23}),
                 ToolCall("2", "set_timer", {"seconds":30})]
        with self.assertRaises(ValueError):
            a.model_steps(calls, "set volume to 23 then start a 2 minute timer", self.box)

    def test_shared_budget_and_no_partial_start(self):
        route = router.classify(F1, self.targets)
        answer, _ = router.execute_async(route, brain=None, targets=self.targets, cancel=self.cancel,
            progress=Mock(), approve=self.approve, notify=Mock(), on_fragment=None,
            budget=aa.RunBudget(max_steps=2))
        self.assertIn("limit", answer)
        self.play.assert_not_called()
        self.tool.assert_not_called()

    def test_scope_usage_and_deadline(self):
        import run_scope
        scope = run_scope.Scope(self.cancel, None, aa.RunBudget(max_tokens=100, max_cost_usd=.01))
        scope.model()
        scope.charge({"total_tokens": 17, "cost": .02}, "")
        self.assertEqual(scope.stats()["tokens"], 17)
        with self.assertRaises(InterruptedError):
            scope.action()
        scope = run_scope.Scope(self.cancel, None, aa.RunBudget(max_seconds=0))
        with self.assertRaises(InterruptedError):
            scope.checkpoint()

    def test_pause_cancel_before_effect(self):
        pause = Event()
        pause.set()
        self.cancel.set()
        route = router.classify("set system volume to 45", self.targets)
        answer, _ = router.execute_async(route, brain=None, targets=self.targets, cancel=self.cancel,
            pause=pause, progress=Mock(), approve=self.approve, notify=Mock(), on_fragment=None)
        self.assertEqual(answer, "Stopped.")
        self.tool.assert_not_called()

    def test_usage_record_matches_actions(self):
        reply, task = self.send(F1)
        self.assertTrue(task.verified, reply)
        stats = [o["metadata"] for o in task.observations if o["source"] == "runtime"]
        self.assertEqual((stats[0]["steps"], stats[0]["calls"]), (6, 0))

    def test_single_tool_requires_positive_evidence(self):
        self.assertFalse(a.tool_bridge.verified("window_action", {"action":"restore"}, "Window changed."))
        self.assertFalse(a.tool_bridge.verified("volume", {"action":"set", "percent":22}, "Volume is 23%."))
        self.assertTrue(a.tool_bridge.verified("volume", {"action":"set", "percent":22}, "Volume is 22%."))

    def test_single_model_tool_cannot_retarget(self):
        from jarvis_tools.base import ToolCall
        from jarvis_tools.cloud import ChatAgent
        chat = ChatAgent([], "minimize chrome", self.approve)
        chat._request = "minimize chrome"
        chat._execute(ToolCall("1", "window_action", {"action":"minimize", "name":"spotify"}))
        self.tool.assert_not_called()
        self.assertEqual(chat.tool_outcomes, [])

    def test_project_and_goal_contract_without_memory(self):
        import goal_engine
        import workflows
        self.assertEqual(goal_engine.execute("unsupported verb", self.cancel, Event(), Mock(),
            self.approve, Mock(), None, structured=True).status, TaskStatus.FAILED)
        with patch.object(workflows, "project_plan", return_value=("project",)), \
             patch.object(workflows.dev, "resolve_project", return_value=Mock(build_system="maven")):
            outcome = workflows.run_project("inspect project", self.cancel, Event(), Mock(),
                                            self.approve, structured=True)
        self.assertTrue(outcome.verified)
        self.assertIn("maven", outcome.reply)

    def test_overspend_stops_before_effect(self):
        import run_scope
        def answer(*args, **kwargs):
            scope = run_scope.current()
            scope.model()
            scope.charge({"total_tokens": 501}, "", local=True)
            return {"steps": [{"tool": "desktop", "slot": 1}, {"tool": "timer", "slot": 2}]}
        self.ask.side_effect = answer
        route = router.classify("Launch Chrome then give me a twenty minute timer", self.targets)
        with patch.object(a, "perform") as effects:
            reply, _ = router.execute_async(route, brain=None, targets=self.targets, cancel=self.cancel,
                progress=Mock(), approve=self.approve, notify=Mock(), on_fragment=None,
                budget=aa.RunBudget(max_tokens=500))
        self.assertIn("token limit", reply)
        effects.assert_not_called()

    def test_pause_before_next_step(self):
        pause = Event()
        def progress(label):
            if label.startswith("1/"):
                pause.set()
        def interrupt(wait):
            self.cancel.set()
            return True
        route = router.classify(F1, self.targets)
        with patch.object(self.cancel, "wait", side_effect=interrupt), patch.object(a, "perform") as effects:
            reply, _ = router.execute_async(route, brain=None, targets=self.targets, cancel=self.cancel,
                pause=pause, progress=progress, approve=self.approve, notify=Mock(), on_fragment=None)
        effects.assert_not_called()
        self.assertIn("Stopped", reply)
