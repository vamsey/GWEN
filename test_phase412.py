"""Offline Phase 4.12 regression tests. Synthetic memory and simulated effects only."""
import json
import tempfile
from pathlib import Path
from threading import Event
from unittest import TestCase
from unittest.mock import patch, Mock

import benchmark_411 as bench
import general_reasoner as gr
import run_scope
import semantic_intent
from execution_policy import Ledger, order_steps
from memory import MemoryManager
from memory.schemas import TaskStatus
from test_hardening import proposal


class ExecutionTests(TestCase):
    def setUp(self):
        self.enterContext(patch.object(gr.aa,"get_mode",return_value=gr.aa.AgentMode.AGENT))
        self.enterContext(patch.object(gr.tool_bridge,"registry",return_value=None))
        self.enterContext(patch.object(gr,"record_last_verified_trace"))
        self.enterContext(patch.object(gr,"_active_cloud_provider",return_value=None))
        self.snapshot = self.enterContext(patch.object(gr,"collect_environment_snapshot",return_value={}))
        self.model = self.enterContext(patch.object(gr,"_call_cloud_json",side_effect=AssertionError))
        self.action = self.enterContext(patch.object(gr,"execute_step",side_effect=AssertionError))
        self.opts = dict(cancel=Event(),progress=Mock(),approve=lambda _:True,notify=Mock())

    def test_repair_missing_conditional_before_any_dispatch(self):
        text = "bro run my maven tests n if they mess up pull up intellij"
        first = proposal("dev_project", action="run_tests", stack="maven")
        second = dict(proposal("dev_project", action="open_intellij"),
                      depends_on=["s1"], condition="on_fail")
        for ok in (True, False):
            with self.subTest(passing=ok):
                self.action.reset_mock()
                self.model.reset_mock()
                self.model.side_effect = [
                    dict(mode="execute", steps=[first]),
                    dict(matches=False, issue="missing_step"),
                    dict(mode="execute", steps=[first, second]),
                    dict(matches=True)]
                self.action.side_effect = [gr.StepEvidence(ok,"test result",0 if ok else 1),
                                           (True,"Opened")]
                out = gr.reason_and_execute(text, **self.opts)
                self.assertEqual(out.status, TaskStatus.COMPLETED, out.reply)
                self.assertEqual(self.action.call_count, 1 if ok else 2)
                self.assertEqual(self.model.call_count, 4)
                self.assertEqual(self.model.call_args_list[0].args[1], self.model.call_args_list[2].args[1])
                self.assertEqual(json.loads(self.model.call_args.args[1])["step_order"], ["s1","s2"])

    def test_coverage_repair_is_bounded_and_veto_only(self):
        draft = dict(mode="execute", steps=[proposal("timer_start", seconds=120)])
        for verdict, calls in [(dict(matches=False,issue="wrong_dependency"),4),
                               (dict(matches=False,issue="missing_step",steps=[]),2),
                               (dict(matches=True,issue="missing_step"),2)]:
            self.model.reset_mock()
            self.model.side_effect = [draft, verdict]*2
            out = gr.reason_and_execute("timer for 2 minutes n mute spotify too", **self.opts)
            self.assertEqual(out.status, TaskStatus.WAITING_FOR_USER)
            self.assertEqual(self.model.call_count,calls)
            self.action.assert_not_called()

    def test_shared_verb_missing_target_repaired_before_launch(self):
        first = proposal("desktop_app", action="open", app="paint")
        second = proposal("desktop_app", action="open", app="notepad")
        self.model.side_effect = [dict(mode="execute",steps=[first]),
                                  dict(mode="execute",steps=[first,second]),dict(matches=True)]
        self.action.side_effect = [(True,"Opened"),(True,"Opened")]
        out = gr.reason_and_execute("get paint n notepad up pls", **self.opts)
        self.assertEqual(out.status,TaskStatus.COMPLETED,out.reply)
        self.assertEqual([c.args[0].args["app"] for c in self.action.call_args_list],["paint","notepad"])

    def test_blind_audio_check_can_request_full_repair(self):
        audio = proposal("app_volume", app="spotify", action="mute")
        timer = proposal("timer_start", seconds=120)
        self.model.side_effect = [dict(mode="execute",steps=[audio]), dict(issue="missing_step"),
                                  dict(mode="execute",steps=[audio,timer]),dict(matches=True)]
        self.action.side_effect = [(True,"Muted"),(True,"Timer set")]
        out = gr.reason_and_execute("mute spotify n timer for two mins pls", **self.opts)
        self.assertEqual(out.status, TaskStatus.COMPLETED, out.reply)
        self.assertNotIn("proposal", json.loads(self.model.call_args_list[1].args[1]))
        self.assertEqual([c.args[0].tool for c in self.action.call_args_list],["app_volume","timer_start"])

    def test_missing_action_field_requires_fresh_validated_plan(self):
        draft = dict(mode="execute",steps=[proposal("desktop_app",app="paint")])
        valid = dict(mode="execute",steps=[proposal("desktop_app",app="paint",action="open")])
        self.model.side_effect = [draft,valid,dict(matches=True)]
        self.action.side_effect = [(True,"Opened")]
        out = gr.reason_and_execute("get paint up pls", **self.opts)
        self.assertEqual(out.status,TaskStatus.COMPLETED,out.reply)
        self.assertIn("missing required fields: action", self.model.call_args_list[1].args[0])
        self.action.assert_called_once()

    def test_system_wide_mute_draft_never_dispatched_for_one_app(self):
        timer = proposal("timer_start", seconds=120)
        wrong = proposal("system_volume", action="mute")
        right = proposal("app_volume", app="spotify", action="mute")
        self.model.side_effect = [dict(mode="execute",steps=[wrong,timer]),
                                  dict(mode="execute",steps=[right,timer]),dict(matches=True)]
        self.action.side_effect = [(True,"Muted"),(True,"Timer set")]
        out = gr.reason_and_execute("mute spotify for me n put a timer for 2 mins", **self.opts)
        self.assertEqual(out.status, TaskStatus.COMPLETED, out.reply)
        self.assertEqual([c.args[0].tool for c in self.action.call_args_list],["app_volume","timer_start"])

    def test_negation_even_if_review_agrees(self):
        for text in ["please don't set system volume to 25",
                     "set a timer and don't change the system volume to 25",
                     "I need a system volume reading"]:
            self.model.side_effect = [dict(mode="execute",steps=[
                proposal("system_volume",action="set",percent=25)]),dict(matches=True)]
            out = gr.reason_and_execute(text,**self.opts)
            self.assertEqual(out.status,TaskStatus.WAITING_FOR_USER)
            self.action.assert_not_called()

    def test_verified_failure_is_not_an_invitation_to_repeat(self):
        text = "test my project with Maven and if it breaks bring up VS Code"
        first = proposal("dev_project",action="run_tests",stack="maven")
        conditional = dict(proposal("dev_project",action="open_vscode"),depends_on=["s1"],condition="on_fail")
        plan = gr.validate_plan(dict(mode="execute",steps=[first,conditional],needs_eval=True),text)
        self.action.side_effect = [gr.StepEvidence(False,"failed",1),(True,"Opened")]
        out = gr.reason_and_execute(text,plan=plan,**self.opts)
        self.assertEqual(out.status,TaskStatus.COMPLETED)
        self.assertEqual(self.action.call_count,2)
        self.model.assert_not_called()

    def test_shared_ledger_and_interruption(self):
        ledger=Ledger()
        self.assertTrue(ledger.reserve("mixer",{"app":"chrome","action":"mute"}))
        self.assertFalse(ledger.reserve("app_volume",{"action":"mute","app":"chrome"}))
        scope=run_scope.Scope(Event(),None,gr.aa.RunBudget())
        with run_scope.bind(scope):
            with self.assertRaises(TimeoutError):
                run_scope.dispatch("dev_project", {"action":"run_tests","stack":"maven"}, Mock(side_effect=TimeoutError))
            again=Mock()
            with self.assertRaises(InterruptedError):
                run_scope.dispatch("dev_project",{"action":"run_tests","stack":"auto"},again)
            again.assert_not_called()

    def test_dependency_order_and_cycles(self):
        graph=[dict(id="join",depends_on=["b","a"]),dict(id="b"),dict(id="a")]
        self.assertEqual([s["id"] for s in order_steps(graph)],["b","a","join"])
        graph[1]["depends_on"]=["join"]
        with self.assertRaises(ValueError):
            order_steps(graph)

    def test_removed_adapter_never_advertised_or_executed(self):
        real=gr.adapter_registry.get_adapter
        with patch.object(gr.adapter_registry,"get_adapter",side_effect=lambda k: None if k=="timer_start" else real(k)):
            for prompt in (gr._SYSTEM_PROMPT,gr._EVAL_SYSTEM_PROMPT,gr._REPLAN_SYSTEM_PROMPT):
                self.assertNotIn("- timer_start:",gr.live_prompt(prompt))
            with self.assertRaises(ValueError):
                gr.validate_plan(dict(mode="execute",steps=[proposal("timer_start",seconds=45)]),"timer 45 seconds")

    def test_long_sessions_and_project_switch(self):
        for length in (10,20,30):
            with self.subTest(length=length), tempfile.TemporaryDirectory() as td:
                root=Path(td)
                mem=MemoryManager(db_path=root/"db",facts_path=root/"facts.dpapi")
                try:
                    mem.project.upsert_project(root=root/"demo",name="demo",build_system="maven",activate=True)
                    for i in range(length-2):
                        t=mem.begin_turn(f"Explain Java concept {i}",provider="groq")
                        if i==4:
                            mem.cancel_turn(t.turn_id,reason="Stopped.")
                        elif i==5:
                            mem.complete_turn(t.turn_id,"LOCAL_BROWSER_MARKER",local_only=True)
                        else:
                            mem.complete_turn(t.turn_id,f"Example {i} " + "syntax "*55)
                    for text in ("Run Maven tests", "Run them again"):
                        t=mem.begin_turn(text,provider="groq",route_kind="brain")
                        self.action.side_effect=[gr.StepEvidence(True,"Tests passed",0)]
                        self.model.side_effect=[dict(mode="execute",steps=[
                            proposal("dev_project",action="run_tests",stack="maven")]),{"matches":True}]
                        self.model.reset_mock()
                        out=gr.reason_and_execute(text,memory=mem,turn_id=t.turn_id,**self.opts)
                        self.assertEqual(out.status,TaskStatus.COMPLETED,out.reply)
                        self.assertEqual(self.model.call_count,2)
                        payload=self.model.call_args_list[0].args[1]
                        self.assertNotIn("LOCAL_BROWSER_MARKER",payload)
                        if text=="Run them again":
                            self.assertIn("last_verified_tests",payload)
                            self.assertEqual(json.loads(self.model.call_args.args[1])["last_verified_tests"],"maven")
                    mem.project.upsert_project(root=root/"other",name="other",build_system="maven",activate=True)
                    self.assertIsNone(semantic_intent.last_tests(mem))
                finally:
                    mem.close()

    def test_timeout_prunes_descendants_but_keeps_independent_chain(self):
        text="Play music on Spotify, set Spotify to 22, start a 60 second timer and open Paint"
        raw=[dict(proposal("spotify_play",query="music",kind="track"),id="song"),
             dict(proposal("app_volume",app="spotify",action="set",percent=22),id="volume",depends_on=["song"]),
             dict(proposal("timer_start",seconds=60),id="timer",independent=True),
             dict(proposal("desktop_app",app="paint",action="open"),id="art",depends_on=["timer"])]
        plan=gr.validate_plan({"mode":"execute","steps":raw},text)
        self.assertEqual(plan.mode,"execute",plan.message)
        self.action.side_effect=[TimeoutError(),(True,"timer"),(True,"paint")]
        out=gr.reason_and_execute(text,plan=plan,**self.opts)
        self.assertEqual(out.status,TaskStatus.PARTIAL,out.reply)
        self.assertEqual([call.args[0].id for call in self.action.call_args_list],["song","timer","art"])

    def test_model_cannot_swap_read_for_write_or_invent_interval(self):
        for text,step in [
                ("Check the current Notepad window",proposal("window_action",app="notepad",action="maximize")),
                ("Please do not start a 40 second timer",proposal("timer_start",seconds=40)),
                ("Countdown for a quarter of an hour", proposal("timer_start",seconds=90)),
                ("Start a one minute and thirty second timer",proposal("timer_start",seconds=30))]:
            plan=gr.validate_plan(dict(mode="execute",steps=[step]),text,_review=lambda p:p)
            self.assertEqual(plan.mode,"clarify",text)

    def test_old_grader_false_positives_and_negatives(self):
        env=bench.SimOS()
        for assertion in (dict(type="ide_open",ide="intellij"),dict(type="youtube_not_opened")):
            self.assertFalse(bench.check_assertions(env,"Which action?","waiting_for_user",
                dict(outcome="execute",assertions=[assertion]))[0])
        self.assertTrue(bench.check_assertions(env,"Okay","completed",dict(assertions=[
            dict(type="app_not_open",app="chrome")]))[0])
        with self.assertRaises(ValueError):
            bench.check_assertions(env,"Okay","completed",dict(assertions=[dict(type="typo")]))
