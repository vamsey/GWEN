import threading
import unittest
from unittest.mock import Mock, patch, call

import agent_tasks as agent
from jarvis_tools.base import ToolCall, Turn
from jarvis_tools.cloud import ChatAgent

EXAMPLE="Hey Gwen, open Chrome and Notepad, play After Hours by The Weeknd on Spotify, reduce Spotify volume to 25% and start a 30-minute timer."


class AgentTasks(unittest.TestCase):
    def setUp(self):
        self.box=agent.tool_bridge.registry()
        self.assertIsNotNone(self.box)
        self.stop=threading.Event()
        self.approve=Mock(return_value=True)
        self.progress=Mock()
        self.ask=self.enterContext(patch.object(agent.planner.worker,"ask",return_value={"steps":[]}))

    def run_plan(self,text=EXAMPLE):
        return agent.run(text,self.stop,self.progress,self.approve,Mock())

    def test_fast_route(self):
        for text in (EXAMPLE,EXAMPLE.replace(",",""),"play after hours, set spotify volume to 25%"):
            self.assertTrue(agent.requested(text))
            steps=agent.propose(text,self.box,self.stop)
            self.assertIn("mixer",[s.tool for s in steps])
        self.ask.assert_not_called()
        for text in ("open chrome","play after hours by the weeknd","list my playlists",
                     "save routine focus as open notepad then timer 25","remember this and that"):
            self.assertFalse(agent.requested(text))

    def test_full_workflow(self):
        from jarvis.tools import builtin
        from jarvis import spotify
        before=set(builtin._timers)
        client=Mock()
        client._guess_kind.return_value="track"
        client.find.return_value={"uri":"spotify:track:sample","name":"After Hours"}
        client.state.return_value={"is_playing":True,"item":{"uri":"spotify:track:sample"}}
        with patch.object(agent.planner.desktop,"execute",side_effect=["Chrome is open.","Notepad is open."]), \
             patch.object(spotify,"client",return_value=client), \
             patch("jarvis_tools.appvolume.control",side_effect=[(False,"waiting"),(True,"ready"),(True,"Spotify volume is at 25%.")]) as mixer:
            try:
                report=self.run_plan()
                self.assertIn("30 minutes",report)
                self.assertIn("25%",report)
                self.assertIn("Playing After Hours",report)
                self.assertEqual(len(set(builtin._timers)-before),1)
                self.assertEqual(len(self.approve.call_args.args[0]),5)
                self.assertEqual(mixer.call_args,call(app="spotify",action="set",percent=25))
                client._player.assert_called_once()
                self.ask.assert_not_called()
            finally:
                for tid in set(builtin._timers)-before:
                    builtin.cancel_timer(tid)

    def test_block_or_cancel(self):
        with patch.object(agent,"perform") as perform:
            self.approve.return_value=False
            self.assertIn("Cancelled",self.run_plan())
            for text in ("open chrome and delete files","open chrome then set spotify volume to 130%",
                         " then ".join(["open chrome"]*9)):
                self.assertIn("No steps",self.run_plan(text))
            self.stop.set()
            self.run_plan()
            perform.assert_not_called()

    def test_stop_between_steps(self):
        def first(*args):
            self.stop.set()
            return True,"done"
        with patch.object(agent,"perform",side_effect=first) as execute:
            self.assertIn("Stopped",self.run_plan())
            execute.assert_called_once()

    def test_recovery_requires_approval(self):
        absent="I don't see an open Notepad window."
        self.approve.side_effect=[True,False]
        with patch.object(agent.planner.desktop,"execute",side_effect=[absent,absent]) as execute:
            self.assertIn("Cancelled recovery",self.run_plan("focus notepad then open chrome"))
            self.assertEqual(execute.call_count,2)
        self.approve.side_effect=[True,True]
        results=[absent,absent,"Notepad is open.","Switched to Notepad.","Chrome is open."]
        with patch.object(agent.planner.desktop,"execute",side_effect=results):
            self.assertIn("Chrome is open",self.run_plan("focus notepad then open chrome"))

    def test_delayed_launch(self):
        with patch.object(agent.planner.desktop,"execute",side_effect=["Timed out","Chrome is open.","Notepad is open."]) as run:
            self.assertIn("Notepad is open",self.run_plan("open chrome and notepad"))
            self.assertEqual([x.args[0][0] for x in run.call_args_list],["open","check","open"])

    def test_unverified_playback(self):
        from jarvis import spotify
        with patch.object(spotify,"client"),patch.object(agent.integrations,"playback",return_value="Playback could not be verified."),patch("jarvis_tools.appvolume.control") as mixer:
            self.assertIn("Stopped",self.run_plan("play after hours then set spotify volume to 40%"))
            mixer.assert_not_called()

    def test_model_fallback(self):
        self.ask.return_value={"steps":[{"tool":"desktop","slot":1},{"tool":"timer","slot":2}]}
        self.approve.return_value=False
        self.assertIn("Cancelled",self.run_plan("Launch Chrome then give me a twenty minute timer"))
        self.ask.assert_called_once()
        self.ask.return_value={"steps":["open chrome","open paint"]}
        self.assertIn("No steps",self.run_plan("Launch Chrome then give me a twenty minute timer"))

    def test_groq_batch(self):
        text="check the current time and date"
        chat=ChatAgent([],text,self.approve)
        calls=[ToolCall("a","current_time",{}),ToolCall("b","current_date",{})]
        with patch.object(chat.provider,"step",return_value=Turn(text="",tool_calls=calls)):
            result=chat._run(text)
            self.assertEqual(len(result.splitlines()),2)
            self.approve.assert_called_once()
            calls.append(ToolCall("c","run_powershell",{}))
            self.assertIn("No steps",chat._run(text))

    def test_ui_review(self):
        import time
        import safety_guard
        from gwen import QApplication, Notch
        from chat_widgets import ReviewDialog
        from PySide6.QtWidgets import QDialog
        app=QApplication.instance() or QApplication([])
        n=Notch(False)
        n.timer.stop()
        self.addCleanup(lambda: safety_guard.set_confirm_everyday(False))
        # Default direct execution: everyday compound tasks run without ReviewDialog popup.
        safety_guard.set_confirm_everyday(False)
        with patch.object(ReviewDialog,"exec",return_value=QDialog.Rejected) as dialog, \
             patch.object(agent,"perform",return_value=(True,"ok")) as execute:
            n.run_command(EXAMPLE,False,chat_only=True)
            until=time.monotonic()+6
            while n.thinking and time.monotonic()<until:
                app.processEvents()
                time.sleep(.01)
            self.assertFalse(n.thinking)
            dialog.assert_not_called()
            self.assertGreaterEqual(execute.call_count,1)
            self.assertFalse(n.chat.stop_task.isEnabled())
            self.assertFalse(n.chat.stop_btn.isVisible())
        # Opt-in 'Confirm everyday actions' restores ReviewDialog and Cancel aborts execution.
        safety_guard.set_confirm_everyday(True)
        with patch.object(ReviewDialog,"exec",return_value=QDialog.Rejected) as dialog, patch.object(agent,"perform") as execute:
            n.run_command(EXAMPLE,False,chat_only=True)
            until=time.monotonic()+6
            while n.thinking and time.monotonic()<until:
                app.processEvents()
                time.sleep(.01)
            self.assertFalse(n.thinking)
            dialog.assert_called_once()
            execute.assert_not_called()
            self.assertFalse(n.chat.stop_task.isEnabled())
            self.assertFalse(n.chat.stop_btn.isVisible())
        n.close()

    def test_missing_youtube(self):
        from jarvis import chrome_bridge
        with patch.object(chrome_bridge,"get") as get:
            bridge=get.return_value
            bridge.call.return_value=[{"title":"YouTube","url":"https://youtube.com.example.org","active":True,"id":1}]
            result=self.run_plan("switch to youtube tab and pause youtube video")
            self.assertIn("YouTube isn't open",result)
            self.assertNotIn("Unverified",result)
            bridge.call.assert_called_once_with("tabs")

    def test_chrome(self):
        from jarvis import chrome_bridge
        with patch.object(chrome_bridge,"get") as get:
            bridge=get.return_value
            tab={"id":17,"title":"YouTube","url":"https://youtube.com","active":False}
            active = [dict(tab,active=True)]
            bridge.call.side_effect=[[tab],{},active,active,{"ok":True},active,{"ok":True,"paused":True},active]
            self.assertIn("Video paused",self.run_plan("switch to youtube tab then pause youtube video"))
            self.assertEqual([c.args[1]["tabId"] for c in bridge.call.call_args_list if c.args[0]=="run"],[17,17])
