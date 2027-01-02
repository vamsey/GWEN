"""Offline tests for native audio, read-only dictation and guarded desktop handoff."""
import base64
import json
import threading
import unittest
from unittest.mock import Mock, patch
import core
import gemini_turn as gt


def packet(**content):
    return json.dumps({"serverContent":content})


class GeminiTurn(unittest.TestCase):
    def test_false_wake_rejected_for_native_chat_and_actions(self):
        sentence = "I don't have experience in business, Mr. Butler"
        for result in [gt.Reply(sentence, "reply", b"audio"), "Open Chrome", ""]:
            with patch("core.Session") as session:
                session.return_value.finish.return_value = result
                with self.assertRaises(core.UnaddressedSpeech):
                    core.transcribe(b"audio", 16000, True)
        self.assertEqual(core._follow_up_text("okayy"), "")
        self.assertEqual(core._follow_up_text("okay open Chrome"), "okay open Chrome")

    def test_handoff_only_uses_spoken_words(self):
        ws = Mock()
        ws.recv.side_effect = [
            packet(inputTranscription={"text":"Gwen, open "}),
            json.dumps({"toolCall":{"functionCalls":[dict(name="route_request",id="a",
                         args={"action":"close everything"})]}}),
            packet(inputTranscription={"text":"Chrome."},turnComplete=True)]
        self.assertEqual(gt.receive(ws, lambda:False), "Gwen, open Chrome.")
        self.assertNotIn("close everything", ws.send.call_args.args[0])

    def test_no_transcript_never_runs_action(self):
        ws = Mock()
        ws.recv.side_effect = [
            json.dumps({"toolCall":{"functionCalls":[dict(name="route_request",id="a")]}}),
            packet(turnComplete=True)]
        self.assertEqual(gt.receive(ws, lambda:False), "")

    def test_dictation_is_not_an_action(self):
        self.assertNotIn("tools", gt.config(True)["setup"])
        ws = Mock()
        ws.recv.return_value = packet(inputTranscription={"text":"Open Chrome."},
                                      outputTranscription={"text":"OK"},turnComplete=True)
        self.assertEqual(gt.receive(ws, lambda:False, dictate=True), "Open Chrome.")
        ws.send.assert_not_called()

    def test_cancellation_and_errors(self):
        ws = Mock()
        with self.assertRaises(TimeoutError):
            gt.receive(ws,lambda:True)
        ws.recv.assert_not_called()
        for msg in ({"error":{}},{"toolCallCancellation":{}},{"toolCall":{"functionCalls":[]}}):
            ws.recv.return_value = json.dumps(msg)
            with self.assertRaises(RuntimeError):
                gt.receive(ws,lambda:False)

    def test_streamed_followup_reuses_session(self):
        ws = Mock()
        pcm = bytes(960)
        part = {"inlineData":{"data":base64.b64encode(pcm).decode(),"mimeType":"audio/pcm;rate=24000"}}
        turn = packet(inputTranscription={"text":"Gwen, hello."}, outputTranscription={"text":"Hello!"},
                      modelTurn={"parts":[part]},turnComplete=True)
        ws.recv.side_effect = ['{"setupComplete":{}}',turn,turn]
        session=gt.Session(threading.Event())
        with patch("gemini_turn.read_key",return_value="dummy"), patch("websockets.sync.client.connect",return_value=ws) as connect:
            for _ in range(2):
                session.feed(bytes(3200),16000)
                reply = core.transcribe(b"",16000,True,session=session)
                self.assertEqual(reply,gt.Reply("hello","Hello!",pcm))
            connect.assert_called_once()
        session.close()
        packets = [json.loads(c.args[0]) for c in ws.send.call_args_list]
        self.assertEqual([list(p["realtimeInput"])[0] for p in packets[1:]],
                         ["activityStart","audio","activityEnd"]*2)

    def test_native_audio_skips_edge(self):
        with patch("core._play_pcm_interruptible") as play, patch("core._speak_edge_neural") as edge:
            self.assertTrue(core.speak("Hello",threading.Event(),Mock(),native_audio=bytes(100)))
            play.assert_called_once()
            edge.assert_not_called()
