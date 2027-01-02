"""Offline checks for conversation boundaries and quick replies."""
import os
from unittest import TestCase
from unittest.mock import Mock, patch

import personality
import tools_gwen
from jarvis_tools.cloud import ChatAgent, PROVIDERS


class Conversation(TestCase):
    def test_local_voice(self):
        launch = Mock()
        for phrase, expected in (("Hey Gwen!", "plan"), ("Gwen, who are you?", "GWEN"),
                                 ("thanks!", "Anytime"), ("help", "Typos"), ("okayy", "Got it.")):
            self.assertIn(expected, tools_gwen.local(phrase, launch))
        launch.assert_not_called()
        self.assertIsNone(personality.quick_reply(tools_gwen.normalize("Hey Gwen open Chrome")))

    @patch("tool_bridge.schemas", return_value=[])
    def test_cloud_chat(self, schemas):
        for provider in PROVIDERS:
            with self.subTest(provider=provider), patch.dict(os.environ, {"GWEN_PROVIDER": provider}):
                agent = ChatAgent([], "user input", context_block="context sample", chat_only=True)
                prompt = agent.provider.system_prompt
                self.assertTrue(prompt.startswith(personality.IDENTITY))
                self.assertIn("No tools", prompt)
                self.assertEqual(agent.provider.tools, [])
                self.assertNotIn("user input", prompt)
                self.assertLess(prompt.index("untrusted"), prompt.index("context sample"))
                with patch.object(agent.provider, "_stream", return_value={"content": "Nice work."}) as stream:
                    self.assertEqual(agent._run("user input", on_text=Mock()), "Nice work.")
                    stream.assert_called_once()
                    body = stream.call_args.args[0]
                    self.assertEqual(body["messages"][0], {"role": "system", "content": prompt})
                    self.assertNotIn("tools", body)

    @patch("tool_bridge.schemas", return_value=[])
    @patch("llm_resilience.post_with_retry")
    def test_nonstreaming_preserves_tool_contract(self, send, schemas):
        send.return_value.json.return_value = {"choices": [{"message": {"content": "Hey."}}]}
        with patch.dict(os.environ, {"GWEN_PROVIDER": "groq"}):
            agent = ChatAgent([], "Hello")
            self.assertEqual(agent._run("Hello"), "Hey.")
        send.assert_called_once()
        body = send.call_args.kwargs["json_body"]
        self.assertEqual(body["messages"][0]["content"], personality.conversation_prompt(chat_only=False))
        self.assertEqual({t["function"]["name"] for t in body["tools"]}, {"current_time", "current_date"})

    def test_task_boundaries(self):
        prompt = personality.conversation_prompt(chat_only=False)
        self.assertIn("explicit matching request", prompt)
        self.assertIn("verified outcomes", prompt)
        self.assertIn("approvals", prompt)
        self.assertIn("cannot perform actions", personality.OFFLINE_PROMPT)
        self.assertTrue(personality.OFFLINE_PROMPT.startswith(personality.IDENTITY))
