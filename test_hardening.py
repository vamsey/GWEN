"""Offline fault injection. No tool dispatch, credential access or network clients."""
from threading import Event
from unittest import TestCase
from unittest.mock import Mock, patch
import general_reasoner as gr
import command_router as router
import semantic_intent as semantic
from memory.schemas import TaskStatus
from task_context import Targets


def proposal(name, **args):
    return {"tool": name, "args": args}


class Hardening(TestCase):
    def setUp(self):
        self.enterContext(patch.object(gr.aa, "get_mode", return_value=gr.aa.AgentMode.AGENT))
        self.enterContext(patch.object(gr.tool_bridge, "registry", return_value=None))
        self.enterContext(patch.object(gr, "is_available", return_value=True))
        self.enterContext(patch.object(gr, "_active_cloud_provider", return_value=None))
        self.snap = self.enterContext(patch.object(gr, "collect_environment_snapshot", return_value={}))
        self.model = self.enterContext(patch.object(gr, "_call_cloud_json", side_effect=AssertionError))
        self.action = self.enterContext(patch.object(gr, "execute_step", side_effect=AssertionError))
        self.enterContext(patch.object(gr, "record_last_verified_trace"))
        self.args = dict(cancel=Event(),progress=Mock(),approve=Mock(return_value=True),notify=Mock())

    def plan(self,text,*steps,**extra):
        return gr.validate_plan(dict(mode="execute",steps=list(steps),**extra), text)

    def test_legacy_mixer_preserves_absolute_and_corrected_amounts(self):
        for cmd, action, value in [
            ("turn chrome down to thirty percent", "down", 30),
            ("spotify 60 percent no i meant 24", "set", 24),
        ]:
            result = semantic.reconcile_mixer(cmd, {"action":action,"percent":60})
            self.assertEqual(result, {"action":"set","percent":value})
        with self.assertRaises(semantic.Clarify):
            semantic.reconcile_mixer("spotify 30 i meant 200", {"action":"set"})

    def test_intent_veto(self):
        cases = [
            ("please make Spotify 20 percent",proposal("system_volume",action="set",percent=95)),
            ("please make Spotify 20 percent",proposal("app_volume",app="spotify",action="set",percent=90)),
            ("check whether Chrome is running",proposal("desktop_app",action="open",app="notepad")),
            ("check whether Chrome is running",proposal("desktop_app",action="open",app="chrome")),
            ("actually open IntelliJ not VS Code",proposal("dev_project",action="open_vscode")),
            ("start a 4 minute timer",proposal("timer_start",seconds=4)),
            ("set volume to thirty",proposal("system_volume",action="set",percent=60)),
            ("make spotify softer",proposal("app_volume",action="up",app="spotify",percent=10)),
        ]
        for text,step in cases:
            with self.subTest(text=text):
                self.assertNotEqual(self.plan(text,step).mode,"execute")

    def conditional(self, result):
        text="run Maven tests and if they fail open IntelliJ"
        plan=self.plan(text,proposal("dev_project",action="run_tests",stack="maven"),
                       dict(proposal("dev_project",action="open_intellij"),depends_on=["s1"],condition="on_fail"))
        self.assertEqual(plan.mode,"execute")
        self.action.side_effect=[result,(True,"Opened")]
        return gr.reason_and_execute(text,plan=plan,**self.args)

    def test_unknown_never_activates_failure(self):
        for failure in (PermissionError(),ConnectionError(),TimeoutError(),RuntimeError(),
                        (False,"1 test failed."),gr.StepEvidence(False,"Unavailable",-1)):
            with self.subTest(failure=failure):
                self.action.reset_mock()
                out=self.conditional(failure)
                self.assertEqual(self.action.call_count,1)
                self.assertEqual(out.status,TaskStatus.FAILED)

    def test_verified_negative(self):
        self.assertEqual(self.conditional(gr.StepEvidence(False,"Tests failed.",1)).status,TaskStatus.COMPLETED)
        self.assertEqual(self.action.call_count,2)

    def test_verified_pass(self):
        self.assertEqual(self.conditional(gr.StepEvidence(True,"Tests passed.",0)).status,TaskStatus.COMPLETED)
        self.assertEqual(self.action.call_count,1)

    def test_checkpoint_fault_returns_terminal_outcome(self):
        text="start a 60 second timer"
        plan=self.plan(text,proposal("timer_start",seconds=60))
        store=Mock()
        store.save_state.side_effect=[None,OSError()]
        self.action.side_effect=[(True,"Timer set.")]
        out=gr.reason_and_execute(text,plan=plan,checkpoint_store=store,**self.args)
        self.assertEqual(out.status,TaskStatus.PARTIAL)
        self.action.assert_called_once()
        self.assertEqual(store.save_state.call_count,2)

    def test_veto_cannot_substitute(self):
        text="open chrome"
        self.model.side_effect=[dict(mode="execute",steps=[proposal("desktop_app",action="open",app="chrome")]),
                                dict(matches=True,steps=[proposal("desktop_app",action="open",app="paint")])]
        out=gr.reason_and_execute(text,**self.args)
        self.assertEqual(out.status,TaskStatus.WAITING_FOR_USER)
        self.action.assert_not_called()

    def test_followup_and_exclusion(self):
        self.assertEqual(semantic.resolve("actually open intellij not vs code",None).text,"ensure intellij is open")
        with patch.object(semantic,"last_control",return_value="spotify"):
            self.assertEqual(semantic.resolve("mute it instead",None).text,"mute spotify")
        self.assertEqual(router.classify("mute it instead",Targets()).kind,"clarify")

    def test_implicit_unique_target(self):
        text="I cannot hear my professor because the music is too loud"
        raw=dict(mode="execute",steps=[proposal("app_volume",app="spotify",action="down",percent=10)])
        env=dict(active_audio_apps={"spotify":{"playing":True}})
        self.assertEqual(gr.validate_plan(raw,text,env_snapshot=env).mode,"execute")
        env["active_audio_apps"]["chrome"]={"playing":True}
        self.assertEqual(gr.validate_plan(raw,text,env_snapshot=env).mode,"clarify")

    def test_desktop_binding_checks_every_clause(self):
        for commands in (["open paint","check paint"], ["open paint","focus paint","check chrome"],
                         ["open chrome","check paint"]):
            self.assertEqual(gr.desktop_plan("open paint then check chrome",commands).mode,"clarify")
        self.assertEqual(gr.desktop_plan("open paint then check chrome",["open paint","check chrome"]).mode,"execute")

    def test_local_dispatch(self):
        self.action.side_effect=[(True,"Chrome is open.")]
        route=router.classify("open chrome",Targets())
        self.assertEqual(route.kind,"desktop")
        reply,_=router.execute_async(route,brain=None,targets=Targets(),on_fragment=None,**self.args)
        self.assertIn("Chrome",reply)
        self.action.assert_called_once()
        self.model.assert_not_called()

    def test_alias_maps_to_actual_mixer(self):
        plan=gr.control_plan("app_volume",dict(action="set",app="browser",percent=65))
        self.assertEqual(plan.steps[0].args["app"],"chrome")

    def test_local_controls_do_not_use_cloud(self):
        self.action.side_effect=[(True,"Muted."),(True,"Reduced.")]
        for route in [router.Route("tool","mute",(False,("volume",{"action":"mute"}))),
                      router.Route("media","quieter",("app_volume",{"action":"down","app":"spotify"}))]:
            router.execute_async(route,brain=None,targets=Targets(),on_fragment=None,**self.args)
        self.assertEqual([c.args[0].tool for c in self.action.call_args_list],["system_volume","app_volume"])
        self.model.assert_not_called()
        self.snap.assert_not_called()

    def test_no_fallback_through_router_after_dispatch(self):
        text="I need a 60 second timer"
        plan=self.plan(text,proposal("timer_start",seconds=60))
        brain=Mock()
        store=Mock()
        store.save_state.side_effect=[None,OSError()]
        self.action.side_effect=[(True,"Timer set.")]
        with patch.object(gr,"propose_plan",return_value=plan), patch("checkpoint_store.CheckpointStore",return_value=store):
            reply,_=router.execute_async(router.Route("brain",text),brain=brain,targets=Targets(),on_fragment=None,**self.args)
        brain.answer.assert_not_called()
        self.action.assert_called_once()
        self.assertIn("did not retry",reply)

    def test_evaluation_refreshes_and_namespaces(self):
        text="open chrome then open paint"
        plan=self.plan(text,proposal("desktop_app",action="open",app="chrome"),needs_eval=True)
        self.action.side_effect=[(True,"PRIVATE_FIXTURE"),(True,"done")]
        self.snap.side_effect=[{},{"system_volume":10},{"system_volume":20}]
        self.model.side_effect=[dict(status="continue",steps=[proposal("desktop_app",action="open",app="paint")]),
                                dict(matches=True),dict(status="done")]
        out=gr.reason_and_execute(text,plan=plan,**self.args)
        self.assertEqual(out.status,TaskStatus.COMPLETED)
        self.assertEqual(self.action.call_count,2)
        self.assertNotEqual(*[c.args[0].id for c in self.action.call_args_list])
        self.assertNotIn("PRIVATE_FIXTURE",str(self.model.call_args_list))
        self.assertIn("20",self.model.call_args.args[1])

    def test_observations_are_structured(self):
        step=gr.control_plan("system_volume",{"action":"set","percent":22}).steps[0]
        ev=gr.StepEvidence(True,"PRIVATE_FIXTURE",readback={"title":"SECRET","muted":False})
        self.assertEqual(gr.observation_for_evaluation(step,ev),
                         dict(id="s1",tool="system_volume",verified=True,percent=22,muted=False))

    def test_action_rejected_before_dispatch_when_model_disagrees(self):
        self.model.side_effect=[dict(mode="execute",steps=[proposal("desktop_app",action="open",app="chrome")]),
                                {"matches":False}]
        out=gr.reason_and_execute("Open Chrome",**self.args)
        self.assertEqual(out.status,TaskStatus.WAITING_FOR_USER)
        self.action.assert_not_called()

    def test_evaluation_over_budget(self):
        text="open chrome then open paint"
        plan=self.plan(text,proposal("desktop_app",action="open",app="chrome"),needs_eval=True)
        self.action.side_effect=[(True,"done")]
        with patch.object(gr,"MAX_STEPS",1):
            out=gr.reason_and_execute(text,plan=plan,**self.args)
        self.assertEqual(out.status,TaskStatus.PARTIAL)
        self.model.assert_not_called()
