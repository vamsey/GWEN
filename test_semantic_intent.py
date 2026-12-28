"""Phase 4.9.2. Real routing, compilation and session memory, simulated effects."""
import tempfile
import unittest
from pathlib import Path
from threading import Event
from unittest.mock import Mock, patch

import agent_tasks
import autonomous_agent as aa
import command_router as router
import goal_engine as goals
import semantic_intent as intent
import workflows
from memory import MemoryManager
from task_context import Targets


class SemanticTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.mem = MemoryManager(db_path=root/"fixture.db", facts_path=root/"facts.dpapi")
        self.addCleanup(self.mem.close)
        self.targets = Targets(memory=self.mem)
        self.mode = self.enterContext(patch.object(aa, "get_mode", return_value=aa.AgentMode.AGENT))
        self.enterContext(patch.object(router.tool_bridge, "registry", return_value=Mock()))
        self.ask = self.enterContext(patch.object(router.planner.worker, "ask", side_effect=AssertionError))
        self.stop = Event()

    def route(self, text):
        return router.classify(text, self.targets)

    def send(self, text, kind="agent"):
        route = self.route(text)
        self.assertEqual(route.kind, kind, text)
        turn = self.mem.begin_turn(text, route_kind=kind, resolved_text=route.text)
        return router.execute_async(route, brain=None, targets=self.targets, memory=self.mem,
            turn_id=turn.turn_id, cancel=self.stop, progress=Mock(), approve=lambda _: True,
            notify=Mock(), on_fragment=None)[0]

    def test_volume_slots(self):
        cases = [
            ("Could you put the system sound at thirty five percent?", "system", 35),
            ("turn Spotify down to twenty percent", "spotify", 20),
            ("set the volume for Chrome to ninety-nine per cent", "chrome", 99),
            ("bring the laptop audio down to zero", "system", 0),
            ("raise the master volume to one hundred percent", "system", 100),
            ("set volume to 50, no make that 25", "system", 25),
            ("set VLC's volume to 30 actually make it forty", "vlc", 40),
        ]
        for phrase, target, n in cases:
            with self.subTest(phrase=phrase):
                route = self.route(phrase)
                self.assertEqual(route.kind, "agent")
                steps = agent_tasks.propose(route.text, Mock(), self.stop)
                self.assertEqual(len(steps), 1)
                self.assertEqual(steps[0].args.get("app", "system"), target)
                self.assertEqual(steps[0].args["percent"], n)
        self.ask.assert_not_called()

    def test_timer_units(self):
        for text, n in (("give me a timer for a minute and a half", 90),
                        ("set a timer for two hours and ten minutes", 7800),
                        ("start a timer for half an hour", 1800),
                        ("create a 24-hour timer", 86400),
                        ("set a timer for 1 hr 15 mins", 4500),
                        ("start a forty-five minute timer", 2700)):
            with self.subTest(text=text):
                route = self.route(text)
                self.assertEqual(route.kind, "agent")
                steps = agent_tasks.propose(route.text, Mock(), self.stop)
                self.assertEqual(steps[0].args, {"seconds": n})

    def test_followup_uses_last_verified_target(self):
        with patch.object(agent_tasks, "perform", return_value=(True, "fixture")) as run:
            self.send("turn spotify down to thirty percent")
            self.send("actually, make it eighteen")
            self.assertEqual(run.call_args.args[0].args, {"action":"set", "app":"spotify", "percent":18})
            self.send("set master volume to forty")
            self.send("now make it twenty two")
            self.assertEqual(run.call_args.args[0].args, {"action":"set", "percent":22})
            run.return_value = (False, "unverified")
            self.send("set system volume to twenty")
            self.assertEqual(self.route("actually make it fifty").kind, "clarify")

    def test_active_worker_can_only_skip_its_own_turn(self):
        with patch.object(agent_tasks, "perform", return_value=(True, "fixture")):
            self.send("put Chrome volume at 23")
        turn = self.mem.begin_turn("Make it quieter", route_kind="brain")
        self.assertIsNone(intent.last_control(self.mem))
        self.assertIsNone(intent.last_control(self.mem, current_turn_id="another"))
        self.assertEqual(intent.last_control(self.mem, current_turn_id=turn.turn_id), "chrome")
        self.mem.cancel_turn(turn.turn_id, reason="Stopped.")
        self.assertIsNone(intent.last_control(self.mem, current_turn_id=turn.turn_id))

    def test_expiry_reset_and_cancel(self):
        with patch.object(agent_tasks, "perform", return_value=(True, "fixture")):
            self.send("put Chrome volume at 23")
        with patch.object(intent.time, "time", return_value=10**12):
            self.assertEqual(self.route("make that seventy").kind, "clarify")
        self.mem.cancel_turn(self.mem.begin_turn("unrelated").turn_id)
        self.assertEqual(self.route("make it thirty").kind, "clarify")
        self.mem.clear_session()
        self.assertEqual(self.route("make it ten").kind, "clarify")

    def test_compound_preserves_targets(self):
        with patch.object(agent_tasks, "perform", return_value=(True, "fixture")) as run:
            self.send("set Spotify volume to twenty then put the system volume at sixty")
            self.assertEqual([call.args[0].tool for call in run.call_args_list], ["mixer", "volume"])

    def test_no_partial_or_unbounded_effects(self):
        for text in ("do not open chrome and raise volume to 70", "open Chrome unless Spotify is running",
                     "set system volume to -2", "set volume to 101 percent",
                     "turn spotify down to 12 minutes", "make it twenty", "start a timer for 25 hours",
                     "set a timer for five", "set a timer for zero minutes",
                     "if maven tests pass open unsupportedapp", "open paint only when chrome closes",
                     "set system volume for Spotify to 15"):
            with self.subTest(text=text):
                self.assertEqual(self.route(text).kind, "clarify")
        self.ask.assert_not_called()

    def test_app_and_page_goals(self):
        for text, kinds in (
            ("open notepad if it is closed and bring it to the front", ["ensure_app", "focus_app"]),
            ("bring notepad to the foreground and launch it if needed", ["ensure_app", "focus_app"]),
            ("give me the highlights of this tab and write them to a file", ["observe_page", "write_document"]),
            ("turn the current webpage into a short note", ["observe_page", "write_document"])):
            with self.subTest(text=text):
                route = self.route(text)
                self.assertEqual(route.kind, "goal")
                plan = goals.compile_plan(route.text, self.stop, mode=aa.AgentMode.AGENT)
                self.assertEqual([s.kind for s in plan.steps], kinds)

    def test_condition_variations(self):
        for text, stack, expected in (
            ("if my Maven tests fail bring up IntelliJ", "maven", "fail"),
            ("run maven tests and launch intellij only on failure", "maven", "fail"),
            ("run the gradle tests then launch chrome on success", "gradle", "pass"),
            ("run Gradle tests then pull up Paint only if they pass", "gradle", "pass")):
            with self.subTest(text=text):
                route = self.route(text)
                self.assertEqual(route.kind, "goal")
                plan = goals.compile_plan(route.text, self.stop, mode=aa.AgentMode.AGENT)
                self.assertEqual(plan.steps[0].payload["value"], stack)
                self.assertEqual(plan.steps[1].payload["condition"], expected)

    def test_condition_uses_verified_exit(self):
        proj = Mock(root=Path.cwd(), build_system="maven")
        with patch.object(goals.dev, "resolve_project", return_value=proj), \
             patch.object(goals.dev, "run_build") as build, \
             patch.object(goals.windows, "execute", return_value="Notepad is open.") as win:
            for code in (0, -1, 1):
                win.reset_mock()
                build.return_value = Mock(ok=code == 0, exit_code=code,
                    diagnostics=Mock(root_cause_explanation="fixture"))
                route = self.route("run maven tests and launch notepad only on failure")
                router.execute_async(route, brain=None, targets=Targets(), cancel=self.stop, progress=Mock(),
                                     approve=lambda _:True, notify=Mock(), on_fragment=None)
                self.assertEqual(win.call_count, int(code == 1))

    def test_observe_and_literal_content(self):
        self.assertIsNone(intent.resolve("have you seen my project", self.mem))
        for text in ("play never gonna give you up", "remember that I set volume to 80",
                     "take a note set volume to forty", "type set volume to 48 into notepad"):
            self.assertIsNone(intent.resolve(text, self.mem))
        self.mode.return_value = aa.AgentMode.OBSERVE
        self.assertEqual(self.route("put laptop sound at thirty").kind, "clarify")

    def test_only_bounded_reads_for_unknown_git_phrasing(self):
        req = "what have i been working on in my repo lately"
        self.assertEqual(self.route(req).kind, "project_flow")
        self.ask.side_effect = None
        self.ask.return_value = {"steps":["log"]}
        self.assertEqual(workflows.project_plan(req, self.stop, memory=self.mem), ("log",))
        self.ask.return_value = {"steps":["tests"]}
        with self.assertRaises(workflows.WorkflowError):
            workflows.project_plan(req, self.stop, memory=self.mem)

    def test_additional_routing_samples(self):
        # Originally 19/20. The "on success" case is now a regression.
        examples = [
            ("please put my computer audio at sixty-three percent","set system volume to 63%"),
            ("dial the windows volume down to seventy six","set system volume to 76%"),
            ("set the sound for discord to ninety","set discord volume to 90%"),
            ("drop chrome to nine percent","set chrome volume to 9%"),
            ("bump spotify up to eleven","set spotify volume to 11%"),
            ("change the master sound level to 12%","set system volume to 12%"),
            ("start a timer for an hour and five minutes","start a 3900 second timer"),
            ("create a timer for forty seconds","start a 40 second timer"),
            ("give me an eight minute timer","start a 480 second timer"),
            ("begin a timer for three minutes and four seconds","start a 184 second timer"),
            ("bring paint to the front and open it if needed","ensure paint is open then focus it"),
            ("open chrome if it is not running","ensure chrome is open"),
            ("turn this tab into a brief note","summarize this chrome tab then save the summary"),
            ("run the gradle tests then launch chrome on success","run gradle tests then if they pass open chrome"),
            ("if the maven tests succeed then start paint","run maven tests then if they pass open paint"),
            ("put pc volume at 170","clarify"),
            ("set a timer for three days","clarify"),
            ("never launch chrome","clarify"),
            ("open notepad unless chrome is open","clarify"),
            ("make that nineteen","clarify")
        ]
        for phrase, expected in examples:
            with self.subTest(phrase=phrase):
                route = self.route(phrase)
                if expected == "clarify":
                    self.assertEqual(route.kind, "clarify")
                else:
                    self.assertIn(route.kind, ("goal", "agent"))
                    self.assertEqual(route.text, expected)
