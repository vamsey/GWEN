"""Phase 4.9.3 graph acceptance. All effects simulated."""
from dataclasses import replace
from threading import Event
from unittest import TestCase
from unittest.mock import Mock, patch

import autonomous_agent as aa
import command_router
import goal_engine as g
import reasoning_agent
import run_scope
from task_context import Targets


class GraphTests(TestCase):
    def setUp(self):
        self.mode = aa.AgentMode.AGENT
        self.enterContext(patch.object(aa, "get_mode", return_value=self.mode))
        self.enterContext(patch.object(g.tool_bridge, "registry", return_value=Mock()))
        self.approve = Mock(return_value=True)
        self.execute = Mock(return_value=g.result(True, "observed", "fixture"))

    def compile(self, text):
        return g.compile_plan(text, Event(), mode=self.mode)

    def run_plan(self, plan, **kw):
        return g.GoalRunner(mode=self.mode, approve=self.approve,
                            step_executor=self.execute, **kw).run(plan)

    def test_fork_and_join(self):
        text = "ensure paint is open then focus it and independently show git status then save the report"
        self.assertEqual(command_router.classify(text, Targets()).kind, "goal")
        plan = self.compile(text)
        self.assertEqual([s.preconditions for s in plan.steps], [(), ("g0",), (), ("g0","g1","g2")])
        self.assertTrue(all(s.completion_check and s.expected_effect for s in plan.steps))
        self.assertEqual(self.run_plan(plan).status, aa.RunStatus.FINISH)

    def test_failed_chain_cannot_feed_note(self):
        plan = self.compile("open paint then focus it and independently start a 4 minute timer then save the report")
        self.execute.side_effect = [g.result(False,"missing","fixture"), g.result(True,"timer","fixture")]
        report = self.run_plan(plan)
        self.assertEqual(report.status, aa.RunStatus.PARTIAL)
        self.assertEqual([c.args[0].id for c in self.execute.call_args_list], ["g0","g2"])
        self.assertEqual([s.step_id for s in report.skipped], ["g1","g3"])

    def test_sensitive_failure_stops_all(self):
        plan = self.compile("read this page and independently open paint")
        self.execute.return_value = g.result(False,"private","fixture",sensitive=True)
        self.assertEqual(self.run_plan(plan).status, aa.RunStatus.FAIL)
        self.assertEqual(self.execute.call_count, 1)

    def test_branches(self):
        text = "run maven tests then if they pass open paint and if they fail open notepad"
        route = command_router.classify(text, Targets())
        self.assertEqual(route.kind, "goal")
        plan = self.compile(route.text)
        self.assertEqual([s.preconditions for s in plan.steps], [(), ("g0",), ("g0",)])
        with patch.object(g.dev,"resolve_project",return_value=Mock(build_system="maven")),              patch.object(g.dev,"run_build") as build, patch.object(g.windows,"execute") as win:
            for code, app in [(0,"paint"), (1,"notepad"), (-1,None)]:
                win.reset_mock()
                build.return_value = Mock(ok=code==0, exit_code=code,
                                          diagnostics=Mock(root_cause_explanation="failure"))
                if app:
                    win.return_value = g.windows.display_name(app) + " is open."
                report = g.GoalRunner(mode=self.mode,approve=self.approve).run(plan)
                if not app:
                    win.assert_not_called()
                    self.assertEqual(report.status, aa.RunStatus.FAIL)
                else:
                    self.assertEqual(report.status, aa.RunStatus.FINISH)
                    self.assertEqual(len(report.completed), 2)
                    self.assertEqual(len(report.not_needed), 1)
                    self.assertEqual(win.call_args.args[0], ("check", app))
                    self.assertEqual(win.call_count, 1)

    def test_otherwise_reverses_condition(self):
        route = command_router.classify(
            "Run Gradle tests, if they fail launch Notepad otherwise bring up Chrome", Targets())
        self.assertEqual(route.kind, "goal")
        a, b, c = self.compile(route.text).steps
        self.assertEqual((a.payload["value"], b.payload["condition"], c.payload["condition"]),
                         ("gradle", "fail", "pass"))
        self.assertEqual((b.target_app, c.target_app), ("notepad", "chrome"))

    def test_recovery_failure_does_not_replay(self):
        plan = self.compile("ensure paint is open and independently check chrome")
        self.execute.side_effect = [dict(g.result(False, "closed", "fixture"), missing=True),
                                    g.result(False, "launch failed", "fixture"),
                                    g.result(True, "checked", "fixture")]
        report = self.run_plan(plan)
        self.assertEqual(report.status, aa.RunStatus.PARTIAL)
        self.assertEqual([c.args[0].id for c in self.execute.call_args_list], ["g0", "launch_g0", "g1"])

    def test_unknown_exit_never_dispatches_branch(self):
        plan = self.compile("run tests then if they pass open chrome")
        self.assertEqual(self.run_plan(plan).status, aa.RunStatus.PARTIAL)
        self.assertEqual(self.execute.call_count, 1)

    def test_reject_graph_before_approval(self):
        plan = self.compile("open paint then focus it")
        a,b = plan.steps
        for steps in [(a,), (a,replace(b,preconditions=())), (a,replace(b,preconditions=("missing",))),
                      (replace(a,preconditions=(b.id,)),b), (a,replace(b,id=a.id)),
                      (a,replace(b,expected_effect="")), (a,replace(b,target_app="chrome"))]:
            self.assertEqual(self.run_plan(replace(plan,steps=steps)).status, aa.RunStatus.BLOCKED)
        self.execute.assert_not_called()
        self.approve.assert_not_called()

    def test_invalid_and_contradictory(self):
        for text in ["if they pass open paint", "run tests then if they pass open paint then if they pass open chrome",
                     "open chrome and independently check chrome", "open paint then set volume to 150%",
                     "set system volume to 11% then set system volume to 20%", "save the report"]:
            with self.subTest(text=text), self.assertRaises(ValueError):
                self.compile(text)

    def test_compound_conflicts(self):
        text = "set system volume to 11% then set system volume to 20%"
        actions = [g.agent_tasks.compile_step(c, Mock()) for c in g.parts(text)]
        with self.assertRaisesRegex(ValueError,"Conflicting"):
            reasoning_agent.prepare(actions,text)

    def test_changed_control(self):
        plan = self.compile("open paint then start a 5 minute timer")
        plan.steps[-1].payload["step"].args["seconds"] = 400
        self.assertEqual(self.run_plan(plan).status, aa.RunStatus.BLOCKED)
        self.execute.assert_not_called()

    def test_remaining_budget_preflight(self):
        plan = self.compile("open paint and independently show git branch")
        self.assertEqual(self.run_plan(plan,budget=aa.RunBudget(max_steps=1)).status, aa.RunStatus.BLOCKED)
        with run_scope.bind(run_scope.Scope(Event(), Event(), aa.RunBudget(max_steps=3), steps=2)):
            self.assertEqual(self.run_plan(plan).status, aa.RunStatus.BLOCKED)
        self.approve.assert_not_called()
        self.execute.assert_not_called()
