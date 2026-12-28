"""Simulated planner integration. Labels are injected, so this measures execution coverage only."""
from collections import Counter
import json
from pathlib import Path
from threading import Event
from unittest import TestCase
from unittest.mock import Mock, patch
import command_router as router
import general_reasoner as gr
import semantic_intent
from task_context import Targets


def plan_for(label):
    if label == "clarify":
        return {"mode":"clarify", "message":"Please clarify."}
    target, value = label.split(":")
    if target == "timer":
        tool, args = "timer_start", {"seconds":int(value)}
    elif value == "open":
        tool, args = "desktop_app", {"action":"open", "app":target}
    else:
        tool = "system_volume" if target == "system" else "app_volume"
        args = {"action":value}
        if value.isdigit():
            args = {"action":"set", "percent":int(value)}
        if tool == "app_volume":
            args["app"] = target
    return {"mode":"execute", "steps":[{"tool":tool, "args":args}]}


class Interpretation(TestCase):
    def setUp(self):
        self.enterContext(patch.object(gr.aa, "get_mode", return_value=gr.aa.AgentMode.AGENT))
        self.enterContext(patch.object(gr.tool_bridge,"registry",return_value=None))
        self.enterContext(patch.object(gr.tool_bridge,"route",return_value=None))
        self.enterContext(patch.object(router.integrations,"route",return_value=None))
        self.enterContext(patch("checkpoint_store.CheckpointStore",return_value=None))
        self.enterContext(patch.object(gr,"record_last_verified_trace"))
        self.enterContext(patch.object(gr,"_active_cloud_provider",return_value=("groq","fixture","https://example.invalid","stub")))
        self.enterContext(patch.object(gr.ai_settings,"read",return_value="mock-token"))
        self.send = self.enterContext(patch.object(gr.llm_resilience,"post_with_retry",side_effect=AssertionError))
        self.action = self.enterContext(patch.object(gr,"execute_step",return_value=(True,"Simulated.")))
        self.snapshot = self.enterContext(patch.object(gr,"collect_environment_snapshot",return_value={}))
        self.approve = Mock(return_value=True)
        self.brain = Mock(memory=None)
        self.brain.answer.return_value = ("chat","")

    def dispatch(self, text, prior=None):
        self.snapshot.return_value = {"recent_control":prior} if prior else {}
        with patch.object(semantic_intent, "last_control",return_value=prior):
            targets = Targets()
            route = router.classify(text, targets)
            if route.kind == "local_or_brain":
                local = router.tools_gwen.local
                with patch.object(router.tools_gwen,"shortcuts",return_value={}), patch.object(
                        router.tools_gwen, "local", side_effect=lambda t: local(t, launch=Mock(side_effect=AssertionError))):
                    self.assertIsNone(router.try_local(text))
                route = router.Route("brain",route.text)
            if route.kind == "clarify":
                return route.payload
            self.assertEqual(route.kind,"brain",text)
            self.assertEqual(route.text,text)
            return router.execute_async(route,brain=self.brain,targets=targets,cancel=Event(),
                progress=Mock(),approve=self.approve,notify=Mock(),on_fragment=None)[0]

    def test_control_corpus(self):
        counts = Counter()
        corpus = Path(__file__).with_name("phase410_holdout.txt").read_text(encoding="utf8")
        for line in corpus.splitlines():
            expected,text,*prior = line.split("|")
            with self.subTest(text=text):
                self.action.reset_mock()
                plan = plan_for(expected)
                review = {"matches":True}
                if expected.endswith((":up",":down",":mute",":unmute")):
                    target, action = expected.split(":")
                    review = {"target":target, "action":action}
                with patch.object(gr,"_call_cloud_json",side_effect=[plan,review]) as model:
                    reply = self.dispatch(text,prior[0] if prior else None)
                if expected == "clarify":
                    self.action.assert_not_called()
                    self.assertTrue(reply)
                    counts["withheld"] += 1
                else:
                    self.assertEqual(self.action.call_count,1,reply)
                    step = self.action.call_args.args[0]
                    self.assertEqual(step.tool,plan["steps"][0]["tool"])
                    for key,value in plan["steps"][0]["args"].items():
                        self.assertEqual(step.args[key],value)
                    self.assertEqual(model.call_count,2)
                    counts["executed"] += 1
        self.brain.answer.assert_not_called()
        self.assertEqual(counts, {"executed":90, "withheld":11})

    def test_rate_limit_keeps_review_on_approved_provider_for_one_turn(self):
        def response(payload):
            r = Mock(status_code=200)
            r.json.return_value = {"choices":[{"message":{"content":json.dumps(payload)}}]}
            return r
        self.send.side_effect = [gr.llm_resilience.RateLimitError("groq"),
            response(plan_for("spotify:down")),response({"target":"spotify","action":"down"}),response({"mode":"chat"})]
        self.dispatch("Spotify is drowning out the lecture. Ease it off a little.")
        self.action.assert_called_once()
        self.dispatch("My headphones are fine today")
        self.assertEqual([c.kwargs["provider_id"] for c in self.send.call_args_list],
                         ["groq","openrouter","openrouter","groq"])
        self.assertTrue(self.brain.answer.call_args.kwargs["chat_only"])

    def test_blind_reviewer_cannot_reverse_action(self):
        with patch.object(gr,"_call_cloud_json",side_effect=[
                plan_for("chrome:mute"), {"target":"chrome","action":"unmute"}]) as model:
            self.dispatch("Let Chrome be audible again")
            self.assertNotIn("proposal", json.loads(model.call_args.args[1]))
            self.action.assert_not_called()
        with patch.object(gr,"_call_cloud_json",side_effect=[plan_for("chrome:mute")]) as model:
            self.dispatch("Let Chrome be heard again, it is muted.")
            model.assert_called_once()
            self.action.assert_not_called()

    def test_declined_fallback_never_dispatches(self):
        self.approve.return_value = False
        self.send.side_effect = gr.llm_resilience.RateLimitError("groq")
        self.dispatch("Spotify is drowning out the lecture. Ease it off a little.")
        self.send.assert_called_once()
        self.action.assert_not_called()

    def test_rate_limit_during_review_only(self):
        def response(payload):
            r = Mock(status_code=200)
            r.json.return_value = {"choices":[{"message":{"content":json.dumps(payload)}}]}
            return r
        self.send.side_effect = [response(plan_for("spotify:down")),
            gr.llm_resilience.RateLimitError("groq"), response({"target":"spotify","action":"down"})]
        self.dispatch("Could Spotify take it down a notch?")
        self.assertEqual([c.kwargs["provider_id"] for c in self.send.call_args_list],
                         ["groq","groq","openrouter"])
        self.action.assert_called_once()

    def test_chat_verdict_cannot_trigger_second_executor(self):
        import os
        from jarvis_tools.cloud import ChatAgent
        from jarvis_tools.base import Turn, ToolCall
        with patch.dict(os.environ, {"GWEN_PROVIDER":"groq"}), patch.object(router.tool_bridge,"schemas",return_value=[]):
            agent = ChatAgent([], request="Spotify history", chat_only=True)
            self.assertEqual(agent.provider.tools, [])
            with patch.object(agent.provider,"step",return_value=Turn(tool_calls=[
                    ToolCall("id","plan_actions",{})])), patch.object(agent,"_execute") as run:
                self.assertIn("No steps ran",agent._run("Spotify history"))
                run.assert_not_called()

    def test_correction_and_implicit_compound_preserve_original_text(self):
        text = "I need Chrome on stage, then give Spotify a little less room in the mix"
        plan = {"mode":"execute","steps":[
            {"id":"s1","tool":"desktop_app","args":{"app":"chrome","action":"focus"}},
            {"id":"s2","tool":"app_volume","args":{"app":"spotify","action":"down","percent":15},
             "depends_on":["s1"]}]}
        with patch.object(gr,"_call_cloud_json",side_effect=[plan,{"matches":True}]) as model:
            self.dispatch(text)
            self.assertIn(text,model.call_args_list[0].args[1])
            self.assertEqual([c.args[0].tool for c in self.action.call_args_list],["desktop_app","app_volume"])

    def test_offline_and_local_only_routes_stay_local(self):
        original = router.Route("tool", "copy into clipboard", (False, ("copy_to_clipboard",{})))
        self.assertFalse(router._needs_interpretation(original.text,original))
        with patch.object(gr,"_active_cloud_provider",return_value=None):
            self.assertEqual(router.classify("turn Spotify down to twenty percent",Targets()).kind,"agent")
        self.send.assert_not_called()

    def test_mismatched_models_and_invented_targets(self):
        for text,label,verdict in [
            ("Ease Spotify back to twelve percent", "spotify:17", True),
            ("Make Chrome less distracting", "spotify:down", True),
            ("Mute that instead", "system:mute", True),
            ("Give Paint the stage", "paint:open", False),
            ("Keep Chrome down to 19 percent", "chrome:down", True),
        ]:
            with self.subTest(text=text), patch.object(gr,"_call_cloud_json",side_effect=[plan_for(label),{"matches":verdict}]):
                self.dispatch(text)
                self.action.assert_not_called()
