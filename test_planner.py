r"""Run with .venv\Scripts\python.exe -m unittest test_planner."""
from threading import Event
import unittest
from unittest.mock import patch, Mock
import planner
from planner_worker import complete


class PlanningTests(unittest.TestCase):
    def setUp(self):
        self.stop = Event()
        self.run_tool = Mock(return_value="Notepad is open.")

    def simulate(self, steps, approve=True):
        return planner.run("test", self.stop, lambda _: None, lambda _: approve,
                           lambda *_: steps, self.run_tool)

    def test_routes(self):
        self.assertTrue(planner.requested("Open Notepad and then list apps"))
        self.assertTrue(planner.requested("Plan: check Spotify"))
        self.assertFalse(planner.requested("Open Notepad"))
        self.assertFalse(planner.requested("What is the capital of France?"))

    @patch("planner.HOST")
    @patch("planner.worker.ask")
    def test_worker_boundary(self, ask, host):
        host.exists.return_value = True
        ask.return_value = {"steps":["check notepad"]}
        answer=planner.run("Plan: check Notepad", self.stop, lambda _: None,
                           lambda plan: plan == ("check notepad",), execute=self.run_tool)
        self.assertEqual(answer, "Notepad is open.")

    def test_blocked(self):
        for plan in [[], ["open notepad", "delete files"], ["check chrome"]*6,
                     ["open notepad.exe"], ["open chrome", "send email"]]:
            self.simulate(plan)
        self.simulate(["open notepad"], False)
        self.stop.set()
        self.simulate(["open notepad"])
        self.run_tool.assert_not_called()

    def test_verify(self):
        self.run_tool.return_value = "Notepad could not open."
        self.assertIn("Stopped", self.simulate(["open notepad", "focus chrome"]))
        self.assertEqual(self.run_tool.call_count, 1)

    def test_recover(self):
        self.run_tool.side_effect = ["Desktop check timed out.", "Notepad is open."]
        self.assertEqual(self.simulate(["check notepad"]), "Notepad is open.")
        self.assertEqual(self.run_tool.call_count, 2)

    def test_no_duplicate_launch(self):
        self.run_tool.return_value = "Desktop check timed out."
        self.simulate(["open notepad"])
        self.run_tool.assert_called_once()

    def test_stop_between_steps(self):
        def first(*args):
            self.stop.set()
            return "Notepad is open."
        self.run_tool.side_effect = first
        self.simulate(["open notepad", "focus chrome"])
        self.run_tool.assert_called_once()

    @patch("requests.post")
    def test_provider_formats(self, post):
        for provider in ("ollama", "remote"):
            with patch.dict("os.environ", GWEN_PROVIDER=provider, GWEN_MODEL="example",
                            GWEN_BASE_URL="https://example.invalid/v1", GWEN_API_KEY="test"):
                message = {"content":'{"plan":["check chrome"]}'}
                post.return_value.json.return_value = ({"message":message} if provider=="ollama"
                                                        else {"choices":[{"message":message}]})
                self.assertEqual(complete([]), message["content"])
                self.assertFalse(post.call_args.kwargs["allow_redirects"])


if __name__ == "__main__":
    unittest.main()
