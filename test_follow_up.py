"""Simulated microphone, playback and clock for hands-free conversations."""
import os
import asyncio
import threading
import unittest
from unittest.mock import Mock, patch

import core


class FollowUpTests(unittest.TestCase):
    def test_playback_audio_is_local_and_next_command_is_transcribed(self):
        busy, stop = threading.Event(), threading.Event()
        busy.set()
        heard = Mock()
        rec = Mock()
        rec.AcceptWaveform.return_value = False
        rec.PartialResult.return_value = '{"partial":"hold on"}'
        overlap = bytes([57]) * 3200
        voice = bytes([0, 10, 0, 246]) * 800
        audio = iter([(True, overlap)] * 2 + [(False, voice)] * 5 + [(False, bytes(3200))] * 15)
        clock = Mock()
        clock.monotonic.return_value = 0
        interrupt = threading.Event()

        def read(timeout):
            item = next(audio, None)
            if item is None:
                stop.set()
                raise core.queue.Empty
            if interrupt.is_set():
                busy.clear()
            clock.monotonic.return_value += .1
            return item

        with patch.dict(os.environ, GWEN_PROVIDER="groq"), patch("core.time", clock), \
             patch("core._SPEAK_STOP", interrupt), patch("core._SPOKEN_REPLY", "Here are the results"), \
             patch("core.Session"), patch("core._input_settings", return_value=(None, 16000)), \
             patch("core.recognizer", return_value=rec), patch("sounddevice.RawInputStream"), \
             patch("core.queue.Queue") as queue, patch("core.transcribe", return_value="open Chrome") as stt:
            queue.return_value.get.side_effect = read
            core.listen(stop, busy, Mock(), heard, core.FollowUp())
        self.assertTrue(interrupt.is_set())
        stt.assert_called_once()
        self.assertNotIn(overlap, stt.call_args.args[0])
        self.assertTrue(stt.call_args.args[0].startswith(voice))
        self.assertEqual([c.args[0] for c in heard.call_args_list], ["", "open Chrome"])

    def test_ignore_echo_and_ordinary_playback(self):
        rec = Mock()
        rec.AcceptWaveform.return_value = True
        rec.Result.return_value = '{"text":"hey glenn"}'
        self.assertFalse(core._interrupt_requested(rec, b"", "Just say Hey, Gwen."))
        self.assertTrue(core._interrupt_requested(rec, b"", "Playing music"))
        rec.Result.return_value = '{"text":"open chrome"}'
        self.assertFalse(core._interrupt_requested(rec, b"", "Playing music"))
        rec.Result.return_value = '{"text":"stop talking"}'
        self.assertFalse(core._interrupt_requested(rec, b"", "Please stop talking."))

    def test_interrupt_stalled_stream(self):
        async def stalled(*args):
            core.stop_speaking()
            await asyncio.sleep(5)

        with patch("core._SPEAK_STOP", threading.Event()), patch("core._edge_stream_play", stalled):
            async def run():
                return await asyncio.wait_for(core._interruptible_edge("text", "voice"), 1)
            self.assertTrue(asyncio.run(run()))

    def test_window_renews_only_for_current_turn(self):
        window = core.FollowUp()
        stale = window.token
        window.cancel()
        with patch("core.time.monotonic", return_value=10):
            window.arm(stale)
            self.assertIsNone(window.pending(10))
            window.arm(window.token)
            self.assertFalse(window.cancel(stale))
            self.assertIsNotNone(window.pending(17.99))
            self.assertIsNone(window.pending(18))

    def test_dismissals_and_optional_greeting(self):
        for text in ("Stop listening.", "That's all", "Thanks, Gwen!", "Never mind"):
            self.assertEqual(core._follow_up_text(text), "")
        self.assertEqual(core._follow_up_text("Hey Gwen, open Chrome"), "open Chrome")
        self.assertEqual(core._follow_up_text("stop the music"), "stop the music")

    def simulate(self, frames, start, response):
        window = core.FollowUp()
        stop = threading.Event()
        busy = threading.Event()
        events = []
        heard = Mock()
        clock = Mock()
        clock.monotonic.return_value = 0
        recognizer = Mock()
        recognizer.AcceptWaveform.return_value = False
        recognizer.PartialResult.return_value = '{"partial": ""}'
        audio = iter(enumerate(frames))

        def read(timeout):
            item = next(audio, None)
            if item is None:
                stop.set()
                raise core.queue.Empty
            index, loud = item
            clock.monotonic.return_value = start + index / 10
            return False, (bytes([0, 10, 0, 246]) if loud else bytes(4)) * 800

        def transcribe(*args, **kwargs):
            if response is None:
                window.cancel()
                return "ignore this stale transcript"
            return response

        with patch.dict(os.environ, GWEN_PROVIDER="groq"), patch("core.time", clock), \
             patch("core.Session"), patch("core._input_settings", return_value=(None, 16000)), \
             patch("core.recognizer", return_value=recognizer), patch("sounddevice.RawInputStream"), \
             patch("core.queue.Queue") as queue, patch("core.transcribe", side_effect=transcribe) as stt:
            queue.return_value.get.side_effect = read
            window.arm(window.token)
            core.listen(stop, busy, events.append, heard, window)
        self.assertIn("Listening for follow-up", events)
        self.assertEqual(events[-1], "Listening for Gwen")
        return heard, stt

    def test_finish_after_deadline(self):
        heard, stt = self.simulate([1] * 8 + [0] * 15, 7.7, "now open YouTube")
        heard.assert_called_once_with("now open YouTube")
        self.assertFalse(stt.call_args.args[2])

    def test_silence_and_single_click_do_not_transcribe(self):
        heard, stt = self.simulate([0, 1] + [0] * 12, 7, "")
        heard.assert_not_called()
        stt.assert_not_called()

    def test_dismiss_or_cancel_during_transcription(self):
        for response in ("stop listening", None, ""):
            heard, stt = self.simulate([1] * 5 + [0] * 15, 1, response)
            stt.assert_called_once()
            heard.assert_not_called()

    def test_interrupted_playback_does_not_signal_completion(self):
        busy = threading.Event()
        busy.set()
        with patch("core.get_tts_voice", return_value="ava"), \
             patch("core._speak_edge_neural", side_effect=lambda *args: core.stop_speaking()):
            self.assertFalse(core.speak("Done", busy, Mock()))
        self.assertFalse(busy.is_set())
