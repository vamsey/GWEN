import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch

import agent_tasks as a
import task_context as context
import recovery


class PhaseThree(unittest.TestCase):
    def setUp(self):
        self.box=a.tool_bridge.registry()
        self.targets=context.Targets()
        self.stop=threading.Event()
        self.ask=self.enterContext(patch.object(a.planner.worker,"ask",return_value={"steps":["1"]}))
        self.approve=Mock(return_value=True)

    def plan(self,text):
        return a.run(text,self.stop,Mock(),self.approve,Mock(),targets=self.targets)

    def test_session(self):
        self.targets.observed("spotify_play",{},report="Playback unverified.")
        with self.assertRaises(context.Clarify):self.targets.resolve("reduce its volume to 20%")
        self.targets.observed("spotify_play",{},report="Playing After Hours on Spotify.")
        self.assertEqual(self.targets.resolve("reduce its volume to 20%"),"spotify volume to 20%")
        self.targets.observed("desktop",{},"open notepad")
        self.assertEqual(self.targets.resolve("minimize it"),"minimize notepad")
        self.assertEqual(self.targets.resolve("pause it"),"pause spotify")
        with patch("time.monotonic",return_value=10**12):
            with self.assertRaises(context.Clarify):self.targets.resolve("mute it")
        self.targets.clear()
        with self.assertRaises(context.Clarify):self.targets.resolve("pause it")

    def test_compound_context(self):
        steps=a.propose("open spotify and play after hours then reduce its volume to 20%",self.box,self.stop)
        self.assertEqual(steps[-1].args,dict(app="spotify",action="set",percent=20))
        self.ask.assert_not_called()

    def test_project(self):
        with tempfile.TemporaryDirectory() as path:
            folder=Path(path)
            memory=Mock()
            memory.facts=[{"fact":"my coding project is "+path}]
            with patch.dict(self.box.context,{"memory":memory}),patch.object(context,"open_project",return_value=(True,"Opened.")) as show:
                self.approve.return_value=False
                self.plan("open my coding project")
                show.assert_not_called()
                self.approve.return_value=True
                self.assertEqual(self.plan("open my coding project"),"Opened.")
                show.assert_called_once_with(folder.resolve(),self.stop)
                memory.facts.append({"fact":"my project is "+str(folder.parent)})
                self.assertIn("Several",self.plan("open my coding project"))
                self.ask.assert_not_called()

    def test_reorder(self):
        visited=[]
        def perform(step,*_):
            visited.append(step.tool)
            return (False,"No mixer session. Waiting.") if len(visited)==2 else (True,"OK")
        with patch.object(a,"perform",side_effect=perform):
            self.plan("open notepad then set spotify volume to 25% then play after hours then start a 20 minute timer")
        self.assertEqual(visited,["desktop","mixer","spotify_play","mixer","timer"])
        self.assertEqual(self.approve.call_count,2)

    def test_new_failure(self):
        self.ask.return_value={"steps":["2","3"]}
        with patch.object(a,"perform",side_effect=[(True,"Opened."),(False,"Unexpected failure."),(True,"OK"),(True,"OK")]) as run:
            result=self.plan("open chrome then play private track then set spotify volume to 25% then open notepad then start a 20 minute timer")
        self.assertIn("revised",result)
        self.assertEqual([c.args[0].tool for c in run.call_args_list],["desktop","spotify_play","desktop","timer"])
        self.assertNotIn("private track",self.ask.call_args.args[0])
        self.assertEqual(self.approve.call_count,2)

    def test_model_selects_prerequisite(self):
        self.ask.return_value={"steps":["0"]}
        with patch.object(a,"perform",side_effect=[(False,"I couldn't find a matching window."),(True,"Opened."),(True,"Updated."),(True,"Done.")]) as execute:
            self.plan("maximize notepad then list timers")
        self.assertEqual([c.args[0].tool for c in execute.call_args_list],["window_action","desktop","window_action","list_timers"])
        self.assertEqual(execute.call_args_list[1].args[0].label,"open notepad")
        self.assertEqual(self.approve.call_count,2)

    def test_invalid_replanning(self):
        for ids in (["1","1"],["0"],["open chrome"],["2","1"],[],[1],["9"]):
            self.ask.return_value={"steps":ids}
            with patch.object(a,"perform",return_value=(False,"Unknown.")) as execute:
                self.plan("open paint then open notepad then list timers")
                execute.assert_called_once()

    def test_recovery_veto(self):
        self.approve.side_effect=[True,False]
        with patch.object(a,"perform",return_value=(False,"Failed.")) as execute:
            self.plan("open spotify then open notepad")
            execute.assert_called_once()

    def test_cancel_replan(self):
        def cancel(*args,**kw):
            self.stop.set()
            return {"steps":["1"]}
        self.ask.side_effect=cancel
        with patch.object(a,"perform",return_value=(False,"Unavailable.")) as execute:
            self.plan("open paint then open notepad")
            execute.assert_called_once()
            self.approve.assert_called_once()

    def test_alternative_launch_observes_first(self):
        with patch.object(a.planner.desktop,"execute",return_value="Spotify is open."),patch("os.startfile") as launch:
            self.assertTrue(recovery.alternative_launch(self.stop)[0])
            launch.assert_not_called()

    def test_desktop_chat(self):
        from gwen import QApplication,Notch
        import time
        app=QApplication.instance() or QApplication([])
        n=Notch(False)
        n.timer.stop()
        def send(text):
            n.run_command(text,False,chat_only=True)
            deadline=time.monotonic()+5
            while n.thinking and time.monotonic()<deadline:
                app.processEvents()
                time.sleep(.01)
            self.assertFalse(n.thinking)
        with patch.object(a.integrations,"run",return_value="Playing After Hours on Spotify."),patch("jarvis_tools.appvolume.control",return_value=(True,"20%")) as audio:
            send("play after hours")
            send("reduce its volume to 20%")
            expected = [call("spotify", "get"), call(app="spotify",action="set",percent=20)]
            self.assertEqual(audio.call_args_list, expected)
            n.chat.reset()
            send("reduce its volume to 20%")
            self.assertEqual(audio.call_args_list, expected)
        n.close()
