import base64
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch

import numpy as np
from PySide6.QtWidgets import QApplication, QWidget
import live_voice
import personal_wake as wake
import source_worker as research
from voice_panel import VoicePanel


class VoiceStudioTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_template(self):
        t = np.arange(16000) / 16000
        tone = (9000 * np.sin(2*np.pi*(240*t+700*t*t)) * (t<.55)).astype("<i2")
        sample = wake.features(tone.tobytes(), 16000)
        self.assertIsNotNone(sample)
        self.assertIsNone(wake.features(bytes(32000), 16000))
        with TemporaryDirectory() as d:
            path = Path(d)/"profile"
            wake.save([sample]*3, path)
            model = wake.load(path)
            self.assertTrue(model.matches(wake.features((tone//3).tobytes(), 16000)))
            self.assertFalse(model.matches(wake.features(tone[::-1].tobytes(), 16000)))
            path.write_bytes(b"damaged")
            self.assertIsNone(wake.load(path))

    def test_muted_studio_keeps_caption_only(self):
        muted = threading.Event()
        muted.set()
        captions = []
        live = live_voice.Live(muted, captions.append)
        live.receive({"serverContent":{"outputTranscription":{"text":"Hi"},
            "modelTurn":{"parts":[{"inlineData":{"mimeType":"audio/pcm",
            "data":base64.b64encode(b"audio").decode()}}]}}})
        self.assertEqual(captions, ["Hi"])
        self.assertFalse(live.play)

    def test_live_audio_boundaries(self):
        live = live_voice.Live()
        live.capture(b"ab")
        self.assertTrue(live.audio.empty())
        live.ready.set()
        live.press()
        live.capture(b"cd")
        self.assertEqual(live.audio.get_nowait(), b"cd")
        live.held.clear()
        live.receive({"serverContent":{"modelTurn":{"parts":[{"inlineData":{
            "mimeType":"audio/pcm;rate=24000","data":base64.b64encode(b"ab").decode()}}]}}})
        out = bytearray(4)
        live.output(out)
        self.assertEqual(out, b"ab\x00\x00")
        live.play.extend(b"old")
        live.press()
        self.assertFalse(live.play)
        live.stop.set()
        live.capture(b"ab")
        self.assertTrue(live.audio.empty())

    def test_live_protocol(self):
        live = live_voice.Live()
        sent = []
        class Socket:
            def send(self, data):
                sent.append(json.loads(data))
            def recv(self, timeout):
                if len(sent)==1:
                    return '{"setupComplete":{}}'
                live.stop.set()
                return '{}'
        def ready(_):
            live.press()
            live.capture(bytes(960))
            live.held.clear()
        live.pump(Socket(), 48000, ready)
        self.assertNotIn("tools", sent[0]["setup"])
        self.assertEqual([next(iter(m["realtimeInput"])) for m in sent[1:]],
                         ["activityStart","audio","activityEnd"])
        self.assertEqual(len(base64.b64decode(sent[2]["realtimeInput"]["audio"]["data"])),320)

    def test_dialog_stop(self):
        owner = QWidget()
        panel = VoicePanel(owner)
        panel.live.ready.set()
        panel.update_status("Ready")
        panel.talk.pressed.emit()
        self.assertTrue(panel.live.held.is_set())
        panel.reject()
        self.assertTrue(panel.live.stop.is_set())
        self.assertFalse(panel.live.held.is_set())

    def test_emergency_does_not_resume_microphone(self):
        from gwen import Notch
        from types import SimpleNamespace
        owner = QWidget()
        panel = VoicePanel(owner)
        workspace = SimpleNamespace(voice_panel=panel, research_panel=None)
        Notch.stop_extras(workspace)
        self.assertTrue(panel.live.stop.is_set())
        self.assertFalse(panel.restore_mic)

    def test_transmit_only_while_held(self):
        live = live_voice.Live()
        live.ready.set()
        live.capture(b"private")
        live.press()
        live.capture(b"ok")
        live.held.clear()
        live.capture(b"private")
        self.assertEqual(live.audio.get_nowait(), b"ok")
        self.assertTrue(live.audio.empty())

    @patch.dict(os.environ, GWEN_PROVIDER="groq")
    def test_paused_resume_quote_check(self):
        stop = threading.Event()
        job = research.create("What happened?", "The sky is blue today.\n---\nThe sky is green tomorrow.", "groq")
        seen = []
        def ask(provider, question, source):
            seen.append(source)
            stop.set()
            return {"quote":"The sky is blue today.", "answer":"Blue"}
        with TemporaryDirectory() as d:
            path = Path(d)/"test.dpapi"
            def run():
                research.review(job, stop, lambda _: None, ask, lambda j: research.save(j,path))
            run()
            self.assertNotIn(b"sky", path.read_bytes())
            job = research.load(path)
            self.assertEqual(len(job["results"]), 1)
            stop.clear()
            run()
            self.assertEqual(seen, job["sources"])
            self.assertIn("withheld", job["results"][-1])
            self.assertIn("Blue", job["results"][0])

    def test_review_limits(self):
        with self.assertRaises(ValueError):
            research.create("check", "text", "local")
        with self.assertRaises(ValueError):
            research.create("check", "secret=abcdef1234", "groq")
        with self.assertRaises(ValueError):
            research.create("check", "x"*6001, "groq")
        with TemporaryDirectory() as d, patch.object(research, "load", return_value=None):
            owner = QWidget()
            panel = research.ResearchPanel(owner)
            panel.show()
            self.assertTrue(panel.start.isEnabled())
            panel.close()
