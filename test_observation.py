"""4.9.4 structured readback tests. No desktop, capture or network effects."""
from contextlib import nullcontext
from threading import Event
from unittest import TestCase
from unittest.mock import Mock, patch

import autonomous_agent as aa
import browser_control as bc
import desktop_control as dc
from jarvis_tools import appvolume
import observation
import run_scope
import tool_bridge
import vision


class ObservationTests(TestCase):
    def setUp(self):
        self.cancel = Event()
        self.tab = dict(id=7, windowId=42, active=True, url="https://example.org/a", title="Fixture")
        self.bridge = Mock()
        self.scope = run_scope.Scope(self.cancel, Event(), aa.RunBudget())
        self.enterContext(run_scope.bind(self.scope))
        self.enterContext(patch.object(vision, "capture_window", side_effect=AssertionError))
        self.enterContext(patch.object(vision, "ask_vision", side_effect=AssertionError))
        self.enterContext(patch.object(observation.time, "sleep"))
        self.enterContext(patch.object(self.cancel, "wait", side_effect=lambda _: self.cancel.is_set()))

    def test_delayed_video_read_only_retries(self):
        actions = []
        def call(op, args=None):
            if op == "tabs":
                return [self.tab]
            self.assertEqual(args["tabId"], 7)
            actions.append(args["args"]["action"])
            return dict(ok=True, paused=len(actions) == 3)
        self.bridge.call.side_effect = call
        self.assertTrue(bc.control_video(self.bridge, "pause", self.cancel)[0])
        self.assertEqual(actions, ["pause", "status", "status"])

    def test_wrong_tab_or_window_no_dispatch(self):
        for change in [dict(id=8), dict(windowId=51), dict(active=False),
                       dict(url="https://example.org/another"), dict(title="Login")]:
            self.scope.active_tab = bc.bind_tab(self.tab)
            self.bridge.call.reset_mock()
            self.bridge.call.return_value = [dict(self.tab, **change)]
            self.assertFalse(bc.control_video(self.bridge, "pause", self.cancel)[0])
            self.assertIsNone(self.scope.active_tab)
            self.bridge.call.assert_called_once_with("tabs")

    def test_redirect_after_positive_video_reply(self):
        self.scope.active_tab = bc.bind_tab(self.tab)
        self.bridge.call.side_effect = [[self.tab], dict(ok=True), [self.tab],
                                        dict(ok=True, paused=False), [dict(self.tab,url="https://other.org/")]]
        self.assertFalse(bc.control_video(self.bridge, "play", self.cancel)[0])
        self.assertIsNone(self.scope.active_tab)

    def test_navigation_waits_for_exact_destination(self):
        destination = dict(self.tab, url="https://example.org/next")
        binding = bc.bind_tab(self.tab)
        step = aa.TypedStep("next", "browser_click", "chrome", "Next", risk="mutate",
                            target_origin=binding.origin, payload=dict(label="Next",expected_url=destination["url"]))
        ctx = {"tabs":{"default":binding}, "expected_urls":{}}
        self.bridge.call.side_effect = [[self.tab],[self.tab],dict(clicked="Next"),[self.tab],[destination]]
        runner = aa.AgentRunner(mode=aa.AgentMode.AGENT,cancel=self.cancel)
        with patch.object(runner,"_get_bridge",return_value=self.bridge):
            res = runner._default_execute(step,ctx)
        self.assertTrue(res["verified"])
        self.assertEqual(ctx["tabs"]["default"].url,destination["url"])
        self.assertEqual(sum(c.args[0]=="run" for c in self.bridge.call.call_args_list),1)

    def test_navigation_no_change_or_unexpected_redirect(self):
        binding = bc.bind_tab(self.tab)
        self.bridge.call.return_value = [self.tab]
        self.assertIsNone(bc.observe_navigation(self.bridge,binding,"https://example.org/next",self.cancel))
        self.bridge.call.return_value = [dict(self.tab,url="https://example.org/other")]
        with self.assertRaises(bc.BrowserError):
            bc.observe_navigation(self.bridge,binding,"https://example.org/next",self.cancel)

    def test_no_change_or_missing_media_state(self):
        for paused in (False, None, 1):
            def call(op, args=None):
                return [self.tab] if op == "tabs" else dict(ok=True, paused=paused)
            self.bridge.call.side_effect = call
            self.assertFalse(bc.control_video(self.bridge, "pause", self.cancel)[0])

    def test_cancel_during_read(self):
        def read():
            self.cancel.set()
            return True
        self.assertIsNone(observation.observe(read, bool, self.cancel))

    def test_mixer_all_sessions_one_write(self):
        for delayed in (True, False):
            a, b = Mock(), Mock()
            a.GetMasterVolume.side_effect = [.1, .3, .3, .3, .3]
            b.GetMasterVolume.side_effect = [.1, .3 if delayed else .1, .1, .1]
            with patch.object(appvolume, "_com", return_value=nullcontext()), patch.object(
                    appvolume, "_matching", return_value=([("x",a,1),("x",b,2)], "Fixture")):
                self.assertEqual(appvolume.control("fixture","set",30)[0], delayed)
            for session in (a,b):
                session.SetMasterVolume.assert_called_once_with(.3, None)

    def test_window_swap_discards_cached_text(self):
        step = aa.TypedStep("s","observe_window","paint","Read",
                            payload=dict(hwnd=5,title="Fixture",process="paint",artifact_key="note"))
        targets = Mock()
        ctx = {"artifacts":{}}
        with patch.object(vision,"_pid_for_hwnd",side_effect=[33,44]), patch.object(
                vision,"enumerate_windows",return_value=[(5,"Fixture","paint")]), patch.object(
                aa.screen_context,"observe_window",return_value=dict(resolved=True,answer="STALE_TEXT")):
            response = aa.AgentRunner(mode=aa.AgentMode.OBSERVE,targets=targets)._default_execute(step,ctx)
        self.assertFalse(response["verified"])
        targets.observations.clear.assert_called_once()
        self.assertNotIn("note",ctx["artifacts"])
        self.assertNotIn("STALE_TEXT",response["detail"])

    def uia(self, op, result, drift=False):
        scope = dc.ActionScope(5,33,"paint","Fixture",(0,0,100,100),())
        action = dc.DesktopAction("type_text" if op=="set_value" else "click",
            selector_label="Field",uia_action=op,text="hello" if op=="set_value" else "")
        with patch.object(dc,"release_held_inputs"), patch.object(dc,"revalidate_scope",
                side_effect=[None,dc.ControlError("changed") if drift else None]), patch.object(
                dc.windows_agent,"invoke_control",return_value=dict(ok=True,verified=True,**result)) as send:
            res = dc.execute_action(action,scope,approve=lambda _:True,cancel=self.cancel)
        send.assert_called_once()
        return res

    def test_uia_ack_and_wrong_value(self):
        self.assertFalse(self.uia("invoke",{})["verified"])
        self.assertFalse(self.uia("set_value",dict(readback="other"))["verified"])
        self.assertTrue(self.uia("set_value",dict(readback="hello"))["verified"])

    def test_uia_drift_after_action(self):
        result = self.uia("set_value",dict(readback="hello"),True)
        self.assertFalse(result["verified"])
        self.assertTrue(result["stale"])

    def test_no_form_receipt_from_ack(self):
        binding = bc.bind_tab(self.tab)
        for response in [dict(typed=True,field="name"),dict(typed=True,field="name",readback="wrong")]:
            self.bridge.call.side_effect = [[self.tab],[self.tab],response,[self.tab]]
            res = bc.fill_form(self.bridge,binding,{"name":"Fixture"},self.cancel)
            self.assertFalse(res["verified"])

    def test_unconfirmed_fill_blocks_submission(self):
        binding = bc.bind_tab(self.tab)
        fill = aa.TypedStep("fill","browser_fill","chrome","Fill field",risk="mutate",
                            payload={"fields":{"name":"Fixture"}}, target_origin=binding.origin)
        submit = aa.TypedStep("send","browser_submit","chrome","Submit",risk="consequential",
                              payload={"submit_label":"Submit"},preconditions=("fill",),target_origin=binding.origin)
        plan = aa.AgentPlan("form",(fill,submit),frozenset({"chrome"}),frozenset({binding.origin}),"receipt")
        self.bridge.call.side_effect = [[self.tab],[self.tab],dict(typed=True,field="name"),[self.tab]]
        runner = aa.AgentRunner(mode=aa.AgentMode.AGENT, approve=lambda _:True)
        with patch.object(runner,"_get_bridge",return_value=self.bridge), patch.object(
                dc,"release_held_inputs"), patch.object(bc,"submit_form") as send:
            report = runner.run(plan,initial_tabs={"default":binding})
        self.assertEqual(report.status, aa.RunStatus.PARTIAL)
        self.assertEqual([s.step_id for s in report.unverified],["fill"])
        send.assert_not_called()

    def test_spotify_wrong_item_then_expected_without_replay(self):
        import integrations
        client = Mock()
        client.find.return_value = dict(uri="track:1",name="Fixture")
        client.state.side_effect = [dict(is_playing=True,item=dict(uri="track:2")),
                                    dict(is_playing=True,item=dict(uri="track:1"))]
        reply = integrations.playback(client, dict(query="Fixture",kind="track"), self.cancel)
        self.assertTrue(reply.startswith("Playing Fixture"))
        self.assertEqual(client.state.call_count,2)
        client._player.assert_called_once()

    def test_win32_changed_process_before_minimize(self):
        tool_bridge.registry()
        from jarvis.tools import windows
        with patch.object(windows,"find_window",return_value=(5,"Fixture")), patch.object(
                windows,"_visible_windows",return_value=[(5,"Fixture")]), patch(
                "win32process.GetWindowThreadProcessId",side_effect=[(1,123456),(1,222222)]), patch(
                "ctypes.windll.user32.ShowWindow") as send:
            reply = tool_bridge.window_tool("window_action",dict(action="minimize",name="paint"),lambda _:True)
        self.assertIn("changed",reply)
        send.assert_not_called()
