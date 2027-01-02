"""Offline transport and event-loop acceptance. No OS actions, credentials or HTTP."""
import json
from threading import Event
from unittest import TestCase
from unittest.mock import Mock, patch

import agent_protocol as protocol
import general_reasoner as gr
import run_scope
import workflows
from memory.schemas import TaskStatus


def call(index, name, **args):
    return dict(id=f"call_{index}", type="function",
                function=dict(name=name, arguments=json.dumps(args)))


def response(payload, finish=None):
    native = isinstance(payload, list)
    message = dict(tool_calls=payload) if native else dict(content=json.dumps(payload))
    res = Mock(status_code=200)
    res.json.return_value = dict(choices=[dict(message=message,finish_reason=finish or ("tool_calls" if native else "stop"))])
    return res


class NativeLoop(TestCase):
    def setUp(self):
        self.enterContext(patch.object(gr.aa,"get_mode",return_value=gr.aa.AgentMode.AGENT))
        self.enterContext(patch.object(gr.tool_bridge,"registry",return_value=None))
        self.enterContext(patch.object(gr,"record_last_verified_trace"))
        self.enterContext(patch.object(gr,"_active_cloud_provider",return_value=("groq","mock","https://example.invalid","stub")))
        self.enterContext(patch.object(gr,"collect_environment_snapshot",return_value={}))
        self.send = self.enterContext(patch.object(gr.llm_resilience,"post_with_retry",side_effect=AssertionError))
        self.action = self.enterContext(patch.object(gr,"execute_step",side_effect=AssertionError))
        self.opts = dict(cancel=Event(),progress=Mock(),approve=Mock(return_value=True),notify=Mock())

    def check_task(self, text, replies, results=()):
        self.send.reset_mock()
        self.action.reset_mock()
        self.send.side_effect = [response(r) for r in replies]
        self.action.side_effect = list(results)
        return gr.reason_and_execute(text,**self.opts)

    def body(self,i):
        return self.send.call_args_list[i].kwargs["json_body"]

    def test_mixed_task(self):
        batch = [call(1,"app_volume",action="mute",app="spotify"),
                 call(2,"timer_start",seconds=120)]
        out = self.check_task("mute spotify n put a timer for two mins",
                              [batch,dict(matches=True),dict(status="done")],
                              [gr.StepEvidence(True,"PRIVATE"),gr.StepEvidence(True,"Started")])
        self.assertEqual(out.status,TaskStatus.COMPLETED,out.reply)
        self.assertEqual(self.action.call_count,2)
        self.assertEqual(self.send.call_count,3)
        self.assertNotIn("response_format", self.body(0))
        self.assertEqual({f["function"]["name"] for f in self.body(0)["tools"]},
                         set(gr.available_tools()) - {"web_agent_browse"})
        self.assertNotIn("tools",self.body(1))
        self.assertNotIn("PRIVATE",str(self.body(2)))
        events = json.loads(self.body(2)["messages"][1]["content"])["observed_results"]
        self.assertEqual([e["tool"] for e in events],["app_volume","timer_start"])

    def test_condition_both_outcomes(self):
        batch = [call(1,"dev_project",action="run_tests",stack="maven"),
                 call(2,"dev_project",action="open_intellij",after=[1],when="on_fail")]
        for passed in (False,True):
            out = self.check_task("run maven tests n if they fail open intellij",
                   [batch,dict(matches=True),dict(status="done")],
                   [gr.StepEvidence(passed,"PRIVATE",0 if passed else 1),(True,"opened")])
            self.assertEqual(out.status,TaskStatus.COMPLETED,out.reply)
            self.assertEqual(self.action.call_count,1 if passed else 2)
            self.assertEqual(self.send.call_count,3)
            events = json.loads(self.body(2)["messages"][1]["content"])["observed_results"]
            self.assertEqual(events[0]["passed"],passed)
            self.assertNotIn("PRIVATE",str(self.body(2)))
            if passed:
                self.assertEqual(events[1]["skipped"],"on_fail")

    def test_followup_uses_verified_results(self):
        query = [call(1,"system_volume",action="get")]
        extra = dict(status="continue",steps=[dict(tool="timer_start",args=dict(seconds=120))])
        out = self.check_task("check system volume n start a two minute timer",
                 [query,dict(matches=True),extra,dict(matches=True),dict(status="done")],
                 [gr.StepEvidence(True,"checked"),gr.StepEvidence(True,"started")])
        self.assertEqual(out.status,TaskStatus.COMPLETED,out.reply)
        self.assertEqual(self.send.call_count,5)
        self.assertEqual([c.args[0].tool for c in self.action.call_args_list],["system_volume","timer_start"])

    def test_review_veto_and_unverified_finish(self):
        batch = [call(1,"desktop_app",action="open",app="paint")]
        out = self.check_task("get paint up",[batch,dict(matches=False)])
        self.action.assert_not_called()
        self.assertEqual(out.status,TaskStatus.WAITING_FOR_USER)
        multi = [call(1,"desktop_app",action="open",app="paint"),
                 call(2,"timer_start",seconds=60)]
        out = self.check_task("get paint up and set a 1 minute timer",
                              [multi,dict(matches=True),dict(status="done",steps=[{}])],
                              [(True,"ok"),(True,"started")])
        self.assertNotEqual(out.status,TaskStatus.COMPLETED)
        self.assertEqual(self.action.call_count,2)

    def test_single_step_direct_write_skips_post_batch_evaluation(self):
        batch = [call(1,"desktop_app",action="open",app="paint")]
        out = self.check_task("get paint up",[batch,dict(matches=True)],[(True,"Paint is open.")])
        self.assertEqual(out.status,TaskStatus.COMPLETED,out.reply)
        self.assertEqual(self.action.call_count,1)
        self.assertEqual(self.send.call_count,2)

    def test_invalid_batches_do_not_dispatch(self):
        a = call(1,"desktop_app",action="open",app="paint")
        for batch in [[a,call(2,"desktop_app",app="paint",action="open")],
                      [a,call(1,"timer_start",seconds=2)], [call(1,"unknown")],
                      [a,call(2,"timer_start",seconds=2,after=[2])],
                      [call(1,"timer_start",seconds=3,when="on_fail")]]:
            self.check_task("open paint and set timer", [batch])
            self.action.assert_not_called()
        self.send.side_effect = [response([a], "length")]
        gr.reason_and_execute("open paint",**self.opts)
        self.action.assert_not_called()

    def test_json_transport_fallback(self):
        unsupported = Mock(status_code=400,text="model does not support tools")
        self.send.side_effect = [unsupported,response({"mode":"chat"})]
        self.assertIsNone(gr.reason_and_execute("How's it going?",**self.opts))
        self.assertNotIn("tools",self.body(1))
        self.assertIn("response_format",self.body(1))
        self.action.assert_not_called()

    def test_unrelated_bad_request_does_not_resend_prompt(self):
        bad = Mock(status_code=400, text="Maximum context length exceeded")
        bad.raise_for_status.side_effect = gr.requests.HTTPError(response=bad)
        self.send.side_effect = [bad]
        outcome = gr.reason_and_execute("open paint", **self.opts)
        self.assertEqual(outcome.status, TaskStatus.FAILED)
        self.send.assert_called_once()
        self.action.assert_not_called()

    def test_stuck_patterns(self):
        step = Mock(tool="system_volume",args={"action":"get"})
        for observations,expected in [([1,1,1],True),([1,2,1,2,1,2],True),([1,2,3],False)]:
            watch = protocol.ProgressWatch()
            results = [watch.repeated(step,dict(id=i,percent=value)) for i,value in enumerate(observations)]
            self.assertEqual(results[-1],expected)

    def test_skipped_ide_cannot_be_reactivated_by_continuation(self):
        batch = [call(1,"dev_project",action="run_tests",stack="maven"),
                 call(2,"dev_project",action="open_intellij",after=[1],when="on_fail")]
        extra = dict(status="continue",steps=[dict(tool="dev_project",args=dict(action="open_intellij"))])
        out = self.check_task("test with maven and only if it fails open intellij",
             [batch,dict(matches=True),extra,dict(matches=True)],[gr.StepEvidence(True,"Passed",0)])
        self.assertEqual(out.status,TaskStatus.PARTIAL)
        self.action.assert_called_once()

    def test_native_dispatch_obeys_observe_mode(self):
        with patch.object(gr.aa,"get_mode",return_value=gr.aa.AgentMode.OBSERVE):
            out = self.check_task("mute spotify",[[call(1,"app_volume",action="mute",app="spotify")]])
        self.assertNotEqual(out.status,TaskStatus.COMPLETED)
        self.action.assert_not_called()
        self.assertNotIn("timer_start",{t["function"]["name"] for t in self.body(0)["tools"]})

    def test_no_false_completion_after_budget_exhaustion(self):
        batch = [call(1,"desktop_app",action="open",app="paint"),
                 call(2,"timer_start",seconds=60)]
        with patch.object(gr,"MAX_REVISIONS",0):
            out = self.check_task("open paint and start a 1 minute timer",
                                  [batch,dict(matches=True)],[(True,"Opened"),(True,"Started")])
        self.assertEqual(out.status,TaskStatus.PARTIAL)
        self.assertEqual(self.action.call_count,2)

    def test_interrupted_goal_check_keeps_completed_report(self):
        batch = [call(1,"desktop_app",action="open",app="paint"),
                 call(2,"timer_start",seconds=60)]
        self.send.side_effect = [response(batch), response(dict(matches=True)), InterruptedError()]
        self.action.side_effect = [(True,"Paint opened."),(True,"Timer started.")]
        out = gr.reason_and_execute("open paint and start a 1 minute timer", **self.opts)
        self.assertEqual(out.status,TaskStatus.PARTIAL)
        self.assertIn("Paint opened.", out.reply)
        self.assertEqual(self.action.call_count,2)

    def test_browser_delivery_and_binding(self):
        self.assertTrue(protocol.holds_nothing({"text":["...", None]}))
        self.assertFalse(protocol.holds_nothing({"count":0}))
        self.assertFalse(protocol.holds_nothing("తెలుగు"))
        import sys
        chrome_bridge = Mock()
        tab = dict(id=3,url="https://example.org/docs",active=True)
        bridge = Mock(connected=True)
        bridge.call.side_effect = [[tab],[tab],dict(text="A useful page summary.",selection="..."),[tab],
                                   [dict(tab,id=4)]]
        scope = run_scope.Scope(Event(),None,gr.aa.RunBudget())
        with patch.dict(sys.modules,jarvis=Mock(chrome_bridge=chrome_bridge)), patch.object(workflows.tool_bridge,"registry",return_value=Mock()), \
             patch.object(chrome_bridge,"get",return_value=bridge), run_scope.bind(scope):
            self.assertIn("useful",workflows.summarize_tab(Event()))
            self.assertIn("active tab changed",workflows.summarize_tab(Event()))
        self.assertEqual(bridge.call.call_count,5)
