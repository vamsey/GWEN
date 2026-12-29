"""Run real transport parsing and validation with synthetic local HTTP replies only."""
import json
from unittest import TestCase
from unittest.mock import patch
import agent_protocol
import benchmark_cloud_acceptance as acceptance
import general_reasoner as gr
from test_phase413 import call, response


class CloudAcceptance(TestCase):
    def test_both_providers_keep_values_targets_and_units(self):
        for provider in ("groq","openrouter","deepseek"):
            for i in (0,1,2,4,6,9,10):
                with self.subTest(provider=provider,index=i):
                    calls = [call(n,tool,**args) for n,(tool,args) in enumerate(acceptance.CASES[i][1],1)]
                    replies=iter([response(calls),response({"matches":True}),response({"status":"done"})])
                    def send(url,**kw):
                        self.assertEqual(kw["provider_id"],provider)
                        self.assertEqual(url,"https://example.invalid/chat/completions")
                        return next(replies)
                    row=acceptance.evaluate(i,provider,(provider,"fixture","https://example.invalid","dummy"),send)
                    self.assertTrue(row["ok"],row)
                    self.assertFalse(row["duplicate"])

    def test_missing_second_app_rebuilt_as_one_plan(self):
        draft={"mode":"execute","steps":[{"tool":tool,"args":args} for tool,args in acceptance.CASES[2][1]]}
        replies=iter([response([call(1,"desktop_app",action="open",app="paint")]),
                      response(draft),response({"matches":True})])
        requests=[]
        def send(url,**kw):
            requests.append(kw["json_body"])
            return next(replies)
        row=acceptance.evaluate(2,"groq",("groq","fixture","https://example.invalid","dummy"),send)
        self.assertTrue(row["ok"],row)
        self.assertIn("tools",requests[0])
        self.assertNotIn("tools",requests[1])

    def test_partial_or_wrong_numbers_never_execute(self):
        for i,wrong in [(0,call(1,"app_volume",app="spotify",action="set",percent=1)),
                        (1,call(1,"timer_start",seconds=60))]:
            row=acceptance.evaluate(i,"openrouter",("openrouter","fixture","https://example.invalid","dummy"),
                                    lambda *a,**kw:response([wrong]))
            self.assertEqual(row["trace"],[])

    def test_shortlist_keeps_unknown_and_mixed_requests(self):
        catalog=gr.TOOL_SPECS
        for text in ("what was i doing", "mute spotify and start a timer", "if tests fail open intellij"):
            self.assertEqual(agent_protocol.planning_catalog(catalog,text),catalog)
        for text in ("Tuck Notepad away for a second", "Silence the Spotify app for a minute",
                     "Show me which pages are open in Chrome", "Start Paint first and Notepad second",
                     "Silence Spotify first, launch Paint next", "Mute Spotify followed by opening Paint",
                     "Turn off Spotify sound and then load Paint"):
            self.assertEqual(agent_protocol.planning_catalog(catalog,text),catalog)
        audio=agent_protocol.planning_catalog(catalog,"lower the volume")
        self.assertIn("app_volume",audio)
        self.assertNotIn("dev_project",audio)

    def test_mixed_language_preserve_playback(self):
        for source in ("groq","openrouter"):
            requests=[]
            responses=iter([response([call(1,"app_volume",app="spotify",action="mute")]),
                            response(dict(target="spotify",action="mute")),response(dict(status="done"))])
            def send(url,**kw):
                requests.append(kw["json_body"])
                return next(responses)
            result=acceptance.evaluate(5,source,(source,"fixture","https://example.invalid","fake"),send)
            self.assertTrue(result["ok"],result)
            self.assertEqual([tool["function"]["name"] for tool in requests[0]["tools"]],["app_volume"])
            self.assertNotIn("proposal",json.loads(requests[1]["messages"][1]["content"]))
        for tool, args in [("media_control",dict(action="pause",app="spotify")),
                           ("system_volume",dict(action="mute")),("app_volume",dict(action="mute",app="chrome"))]:
            plan=gr.validate_plan(dict(mode="execute",steps=[dict(tool=tool,args=args)]),acceptance.CASES[5][0])
            self.assertNotEqual(plan.mode,"execute")
