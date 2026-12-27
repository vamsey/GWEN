import unittest
from unittest.mock import patch
import tool_bridge as bridge
from jarvis_tools.base import ToolCall
from jarvis_tools.cloud import ChatAgent


class BridgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.box=bridge.registry()
        if not cls.box:
            raise RuntimeError("Run setup_jarvis.py first")

    def test_routes(self):
        for request, name in [
            ("maximize Chrome","window_action"),("snap Chrome left","window_action"),
            ("close notepad","close_window"),("set a timer for ten minutes","set_timer"),
            ("brightness to 40","brightness"),("volume to 30","volume"),
            ("turn off Bluetooth","radio"),("switch to dark mode","theme"),
            ("take a screenshot","take_screenshot"),("read my clipboard","read_clipboard"),
            ("type Hello into Notepad","type_text"),("press ctrl s in notepad","press_keys")]:
            with self.subTest(request=request):
                self.assertEqual(bridge.route(request)[0],name)
        self.assertIsNone(bridge.route("open spotify"))
        self.assertIsNone(bridge.route("what time is it"))

    def test_gate(self):
        with patch.object(self.box,"run") as execute:
            for request in ("turn off Bluetooth","volume to 30","take a screenshot",
                            "switch to dark mode","read my clipboard"):
                self.assertEqual(bridge.run(*bridge.route(request),lambda _:False,print,request),"Cancelled.")
            execute.assert_not_called()

    def test_model_boundary(self):
        agent=ChatAgent([],"check system stats")
        agent._request="check system stats"
        with patch.object(self.box,"run",return_value="verified") as execute:
            for forbidden in ("run_powershell","delete_item","press_keys","type_text","power","gmail_send"):
                agent._execute(ToolCall("1",forbidden,{}))
            execute.assert_not_called()
            result=agent._execute(ToolCall("2","system_stats",{"section":"cpu"}))
            self.assertEqual(result.spoken,"verified")
            execute.assert_called_once()

    def test_callback(self):
        with patch.object(self.box,"run",return_value="Timer created") as execute:
            answer=bridge.run("set_timer",{"seconds":10},lambda _:True, print,"set a timer")
            self.assertEqual(answer,"Timer created")
            execute.assert_called_once()

    def test_restore_from_minimized_maximized(self):
        from unittest.mock import Mock
        import ctypes
        from jarvis.tools import windows
        user=Mock()
        user.IsIconic.side_effect=[True,False,False]
        user.IsZoomed.side_effect=[True,False]
        with patch.object(windows,"find_window",return_value=(1234,"Untitled - Notepad")), \
             patch.object(windows,"_visible_windows",return_value=[(1234,"Untitled - Notepad")]), \
             patch("win32process.GetWindowThreadProcessId",return_value=(1,999999)), \
             patch.object(ctypes.windll,"user32",user), \
             patch.object(bridge.time,"sleep"):
            result=bridge.window_tool("window_action",{"name":"notepad","action":"restore"},lambda _:True)
        self.assertEqual(result,"Window updated.")
        self.assertEqual(user.ShowWindow.call_count,2)


if __name__ == "__main__":
    unittest.main()
