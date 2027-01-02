"""End-to-end routing and memory checks. Never dispatch a real desktop action."""
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import Mock, patch

import command_router as r
import general_reasoner as gr
import informal_language as language
from memory import MemoryManager
from task_context import Targets


class InformalTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.mem = MemoryManager(db_path=root/"memory.db", facts_path=root/"facts.dpapi")
        self.addCleanup(self.mem.close)
        self.targets = Targets(memory=self.mem)
        self.mode = self.enterContext(patch.object(gr.aa, "get_mode", return_value=gr.aa.AgentMode.AGENT))
        self.enterContext(patch.object(gr.tool_bridge, "registry", return_value=None))
        self.enterContext(patch.object(gr, "_active_cloud_provider", return_value=None))
        self.run_step = self.enterContext(patch.object(gr, "execute_step", return_value=gr.StepEvidence(True, "Verified.")))
        self.cloud = self.enterContext(patch.object(gr, "_call_cloud_json", side_effect=AssertionError))

    def send(self, text):
        route = r.classify(text, self.targets)
        self.assertIn(route.kind, ("desktop","informal","music_source","language_alias"), (text, route))
        turn = self.mem.begin_turn(text, route_kind=route.kind, resolved_text=route.text)
        self.run_step.reset_mock()
        r.execute_async(route, brain=None, targets=self.targets, turn_id=turn.turn_id,
                        cancel=Event(), approve=lambda _:True, progress=Mock(), notify=Mock(),
                        on_fragment=None, memory=self.mem)
        self.cloud.assert_not_called()
        return [(c.args[0].tool, c.args[0].args) for c in self.run_step.call_args_list]

    def test_conversation(self):
        self.assertEqual(self.send("open spotify"), [("desktop_app", {"app":"spotify","action":"open"})])
        for text, app, pct in [("make it 30","spotify",30), ("nah little more","spotify",40),
                              ("now do same for chrome","chrome",40), ("a little less","chrome",30)]:
            self.assertEqual(self.send(text), [("app_volume",{"app":app,"action":"set","percent":pct})])

    def test_context_bound_to_last_verified_turn(self):
        self.send("set spotfy vol to 45")
        self.run_step.return_value = gr.StepEvidence(False, "Could not verify.")
        self.send("set spotfy vol to 55")
        self.assertEqual(r.classify("do same for chrome",self.targets).kind,"clarify")
        self.run_step.return_value = gr.StepEvidence(True, "Verified.")
        self.send("set spotfy vol to 45")
        with patch("semantic_intent.time.time", return_value=10**11):
            self.assertEqual(r.classify("nah little more",self.targets).kind,"clarify")

    def test_media_slots(self):
        self.assertEqual(self.send("ven opn spotfy nd ply After Hrs"), [
            ("desktop_app",{"action":"open","app":"spotify"}),("spotify_play",{"kind":"track","query":"After Hrs"})])
        self.assertEqual(self.send("opn yt search springbot tut and ply frst one"),
                         [("youtube_search_play", {"query":"spring boot tutorial"})])
        self.assertEqual(self.send("opn spotfy nd ply Chorme Vol")[1][1]["query"],"Chorme Vol")

    def test_scoped_adjustments(self):
        for text, app, action in [("dont close spotfy just make it silent","spotify","mute"),
                                  ("chorme lo sound tagginchu","chrome","down"),
                                  ("spotify volume kam karo","spotify","down")]:
            [(tool,args)] = self.send(text)
            self.assertEqual((tool,args["app"],args["action"]),("app_volume",app,action))

    def test_music_does_not_lower_call(self):
        with patch.object(gr,"collect_environment_snapshot") as snap:
            audio = {"discord":{"playing":True},"spotify":{"playing":True}}
            snap.return_value = {"active_audio_apps":audio}
            text = "i cant hear my frnds properly music is loud"
            [(tool,args)] = self.send(text)
            self.assertEqual((tool,args["app"],args["action"]),("app_volume","spotify","down"))
            audio["vlc"] = {"playing":True}
            self.assertEqual(self.send(text),[])
            self.assertEqual(self.send("bro this music is too damn loud"),[])

    def test_typed_chain(self):
        self.assertEqual(self.send("opn chorme nd notpad"), [
            ("desktop_app",{"action":"open","app":"chrome"}),("desktop_app",{"action":"open","app":"notepad"})])
        self.assertEqual(self.send("opn spotfy nd set it to 33")[1],
                         ("app_volume",{"action":"set","app":"spotify","percent":33}))
        self.assertEqual(self.send("strt timr 3 mins"), [("timer_start",{"seconds":180})])
        self.assertEqual(self.send("opn chorme wait no spotfy"), [("desktop_app",{"action":"open","app":"spotify"})])

    def test_everyday_chains_without_planning_calls(self):
        self.assertEqual(self.send("Gwen, open Chrome and Notepad, then minimize Notepad."), [
            ("desktop_app", {"action":"open","app":"chrome"}),
            ("desktop_app", {"action":"open","app":"notepad"}),
            ("window_action", {"action":"minimize","app":"notepad"})])
        self.assertEqual(self.send("opn spotfy then set its volume to twenty seven percent and minimize it"), [
            ("desktop_app", {"action":"open","app":"spotify"}),
            ("app_volume", {"action":"set","app":"spotify","percent":27}),
            ("window_action", {"action":"minimize","app":"spotify"})])
        self.assertEqual(self.send("chrome kholo aur notepad kholo phir notepad minimize karo")[-1],
            ("window_action", {"action":"minimize","app":"notepad"}))
        self.assertEqual(self.send("open paint then start a timer for two and a half minutes")[-1],
                         ("timer_start", {"seconds":150}))

    def test_unverified_prerequisite_stops_chain(self):
        self.run_step.return_value = gr.StepEvidence(False, "Not open.")
        self.assertEqual(self.send("open chrome then maximize it"), [
            ("desktop_app", {"action":"open","app":"chrome"})])

    def test_everyday_idioms(self):
        for text, tool, action in [
            ("Take Chrome off mute", "app_volume", "unmute"),
            ("Remove Chrome's mute setting", "app_volume", "unmute"),
            ("Send Notepad to the task bar", "window_action", "minimize"),
            ("Find out if Notepad is up", "desktop_app", "check"),
            ("Chrome ko mute karo", "app_volume", "mute"),
            ("Find my current speaker percentage", "system_volume", "get")]:
            with self.subTest(text=text):
                [(name, args)] = self.send(text)
                self.assertEqual((name, args["action"]), (tool, action))
        for text in ("send notepad to Sam", "remove Chrome", "don't send Chrome to the taskbar",
                     "send Chrome to the taskbar then delete my files", "if chrome is open mute it"):
            self.assertIsNone(language.control_idiom(text))
        self.mode.return_value = gr.aa.AgentMode.OBSERVE
        self.assertEqual(r.classify("send chrome to the taskbar", self.targets).kind, "clarify")
        self.assertEqual(r.classify("remove chrome's mute setting", self.targets).kind, "clarify")

    def test_no_new_action_on_unsafe_or_ambiguous_input(self):
        for text in ["dont opn chorme", "dnt opn spotfy", "how do i opn chorme", "opn chorme if tests pass",
                     "remember opn spotfy", "type opn notpad", "opn chorme nd delete files",
                     "opn spotfy nd ply hello then mute discord","opn spotfy nd set chrome volume to 20",
                     "opn chorme or notpad", "make spotify too loud", "opn chorme and dont open notepad"]:
            result = language.interpret(text)
            self.assertFalse(result and result.steps, text)
        self.assertEqual(r.classify("set spotfy vol 150",self.targets).kind,"clarify")
        self.mode.return_value = gr.aa.AgentMode.OBSERVE
        self.assertEqual(r.classify("opn spotfy",self.targets).kind,"clarify")

    def test_taught_alias_is_local_and_resettable(self):
        self.assertEqual(self.send("when i say jukebox i mean spotify"),[])
        self.assertEqual(self.send("open jukebox"),[("desktop_app",{"app":"spotify","action":"open"})])
        self.assertEqual(r.classify("when i say chrome i mean spotify",self.targets).kind,"clarify")
        self.mem.clear_session()
        self.assertIsNone(language.interpret("open jukebox",self.mem))
        self.assertIsNone(self.mem.last_language_control)

    def test_ambiguous_or_interrupted_source_is_not_reused(self):
        self.send("set chorme vol to 45")
        turn = self.mem.begin_turn("unrelated")
        self.mem.cancel_turn(turn.turn_id,reason="Stopped.")
        self.assertEqual(r.classify("do same for spotify",self.targets).kind,"clarify")

    def test_snapshot_recognizes_executable_names(self):
        with (patch("psutil.process_iter",return_value=[Mock(info={"name":"Chrome.exe"})]),
              patch.object(gr.appvolume, "_com", side_effect=OSError)):
            self.assertEqual(gr.collect_environment_snapshot()["running_apps"],["chrome"])
