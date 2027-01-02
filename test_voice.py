"""Focused offline tests for GWEN's upgraded voice recognition & Edge Neural TTS."""
from __future__ import annotations

import json
import threading
import unittest
from unittest.mock import patch
import wave

import numpy as np

import core


class VoicePipelineTests(unittest.TestCase):
    def test_gwen_alone_and_one_shot(self):
        wake = core.Wake()
        self.assertEqual(wake.parse("Gwen", 1), "")
        self.assertEqual(wake.parse("open Chrome", 2), "open chrome")
        self.assertEqual(wake.parse("Gwen, open Chrome", 3), "open chrome")
        self.assertTrue(core._partial_has_wake("gwen open chrome"))
        self.assertFalse(core._partial_has_wake("tell me about Gwen"))
        self.assertFalse(core._partial_has_wake("Gwendolyn"))
        self.assertEqual(core._clean_transcript("Gwen, open Chrome.", True), "open Chrome")
        self.assertEqual(core._follow_up_text("Gwen, open Chrome"), "open Chrome")
        rec = unittest.mock.Mock()
        rec.AcceptWaveform.return_value = False
        rec.PartialResult.return_value = '{"partial":"gwen"}'
        self.assertTrue(core._interrupt_requested(rec, b"", "Opening Chrome"))
        self.assertFalse(core._interrupt_requested(rec, b"", "My name is Gwen."))

    def test_wake_word_variants_and_timeout(self):
        w = core.Wake()
        self.assertIsNone(w.parse("open settings", 0))
        self.assertEqual(w.parse("hey gwen", 1), "")
        self.assertEqual(w.parse("open chrome", 2), "open chrome")
        self.assertIsNone(w.parse("open settings", 3))
        self.assertEqual(w.parse("hey gwyn open spotify", 4), "open spotify")
        self.assertEqual(w.parse("okay gwen", 5), "")
        self.assertIsNone(w.parse("open settings", 13))

    def test_headset_wake_mishearings(self):
        self.assertEqual(core._clean_transcript("When, what time is it?", True), "what time is it?")
        self.assertEqual(core._clean_transcript("Go and set the volume to 37%.", True), "set the volume to 37%")
        self.assertEqual(core._clean_transcript("When is lunch?", True), "When is lunch?")
        self.assertEqual(core._clean_transcript("Go and open Chrome", False), "Go and open Chrome")

    def test_partial_wake_detection(self):
        self.assertTrue(core._partial_has_wake("hey gwen"))
        self.assertTrue(core._partial_has_wake("hey gwen open chrome"))
        self.assertTrue(core._partial_has_wake("okay gwen set volume"))
        self.assertFalse(core._partial_has_wake("open chrome"))
        self.assertFalse(core._partial_has_wake(""))

    def test_audio_conditioning_rejects_silence_and_normalizes_quiet_speech(self):
        # Pure silence rejected cleanly
        silence = np.zeros(16000, dtype="<i2").tobytes()
        self.assertIsNone(core._prepare_audio(silence, 16000))

        # Quiet speech (peak ~0.05 + DC offset) gets DC-removed and boosted cleanly
        t = np.linspace(0, 1.0, 16000, dtype=np.float32)
        quiet = (0.04 * np.sin(2 * np.pi * 440 * t) + 0.02)
        pcm = (quiet * 32767).astype("<i2").tobytes()
        out = core._prepare_audio(pcm, 16000)
        self.assertIsNotNone(out)
        self.assertLess(abs(float(np.mean(out))), 0.01)
        self.assertGreater(float(np.max(np.abs(out))), 0.3)

    def test_clean_transcript_strips_wake_and_fixes_app_names(self):
        self.assertEqual(core._clean_transcript("Hank Nguyen, Open Spatifia.", True), "Open Spotify")
        self.assertEqual(core._clean_transcript("Haig wen, opens patifi.", True), "open Spotify")
        self.assertEqual(core._clean_transcript("Hey Gwen, open krome and leet code", True), "open Chrome and LeetCode")
        self.assertEqual(core._clean_transcript("Hake when. Open note pad", True), "Open Notepad")
        self.assertEqual(core._clean_transcript("Hey Greg.", True), "")
        self.assertEqual(core._clean_transcript("Hey Grant, open Chrome", True), "open Chrome")

    def test_frame_to_float32_mono_normalizes_int16_safely(self):
        # Regression: PyAV mp3 CodecContext outputs s16p int16 (-32768..32767); must scale to [-1, 1]!
        raw_s16 = np.array([[16384, -16384, 32767, -32768]], dtype=np.int16)
        out = core._frame_to_float32_mono(raw_s16)
        self.assertEqual(out.dtype, np.float32)
        self.assertLessEqual(float(np.max(np.abs(out))), 0.95)
        self.assertAlmostEqual(float(out[0]), 0.5, places=2)
        self.assertAlmostEqual(float(out[1]), -0.5, places=2)

    def test_clean_for_speech_strips_urls_and_markdown(self):
        raw = "**Found it!** LeetCode Two Sum.\nOpened in browser: https://leetcode.com/problems/two-sum/\nVisited (1): https://leetcode.com"
        spoken = core._clean_for_speech(raw)
        self.assertNotIn("https://", spoken)
        self.assertNotIn("**", spoken)
        self.assertNotIn("Visited", spoken)
        self.assertIn("LeetCode Two Sum", spoken)

    def test_vosk_recognizer_preserves_test_wav_contract(self):
        sample = core.ROOT / ".runtime/test.wav"
        if not sample.exists():
            self.skipTest(".runtime/test.wav not present")
        with wave.open(str(sample)) as w:
            rec = core.recognizer(w.getframerate())
            rec.AcceptWaveform(w.readframes(w.getnframes()))
            self.assertEqual(json.loads(rec.FinalResult())["text"], "hey gwen open settings")

    def test_speak_never_replays_a_failed_stream(self):
        busy = threading.Event()
        busy.set()
        statuses = []

        # 1. Primary Edge Neural path succeeds without calling SAPI fallback
        with patch.object(core, "_speak_edge_neural", return_value=True) as mock_edge, \
             patch.object(core, "_speak_sapi_fallback") as mock_sapi, \
             patch.object(core, "get_tts_voice", return_value="ava"):
            core.speak("Chrome is open.", busy, statuses.append)
            mock_edge.assert_called_once_with("Chrome is open.", "en-US-AvaNeural")
            mock_sapi.assert_not_called()
            self.assertFalse(busy.is_set())

        # 2. A late timeout must not replay the response through SAPI.
        busy.set()
        with patch.object(core, "_speak_edge_neural", side_effect=TimeoutError("late stream failure")), \
             patch.object(core, "_speak_sapi_fallback") as mock_sapi, \
             patch.object(core, "get_tts_voice", return_value="ava"):
            core.speak("Chrome is open.", busy, statuses.append)
            mock_sapi.assert_not_called()
            self.assertFalse(busy.is_set())

    def test_live_command_normalization(self):
        with patch("core.Session") as session:
            session.return_value.finish.return_value = "Hey Gwen, open Chrome"
            self.assertEqual(core.transcribe(b"audio", 16000, True), "open Chrome")

    def test_soft_agc_boosts_quiet_frames_without_clipping(self):
        t = np.linspace(0, 0.1, 1600, dtype=np.float32)
        quiet = (0.015 * np.sin(2 * np.pi * 300 * t) * 32767).astype("<i2").tobytes()
        boosted = core._boost_for_vosk(quiet, 4.0)
        self.assertGreater(core._frame_rms(boosted), core._frame_rms(quiet) * 3.5)

    def test_tts_cache_replays_instantly_without_network(self):
        pcm = np.zeros(2400, dtype=np.float32)
        core._tts_cache_put("en-US-AvaNeural", "Chrome is open.", pcm, 24000)
        with patch.object(core, "_play_pcm_interruptible") as mock_play:
            ok = core._speak_edge_neural("Chrome is open.", "en-US-AvaNeural")
            self.assertTrue(ok)
            mock_play.assert_called_once()

    def test_live_silero_vad_ignores_clicks_and_detects_real_speech(self):
        vad = core._LiveSileroVAD()
        self.assertEqual(vad.kind, "silero")
        silence = np.zeros(3200, dtype="<i2").tobytes()
        self.assertLess(vad.prob(silence, 16000), 0.15)

        vad.reset()
        click = np.zeros(3200, dtype=np.float32)
        click[800:840] = 0.6 * np.random.default_rng(1).standard_normal(40)
        self.assertLess(vad.prob((click * 32767).astype("<i2").tobytes(), 16000), 0.15)

        sample = core.ROOT / ".runtime/voice0.wav"
        if sample.exists():
            vad.reset()
            with wave.open(str(sample)) as w:
                sr = w.getframerate()
                raw = w.readframes(w.getnframes())
            step = (sr // 10) * 2
            probs = [vad.prob(raw[p : p + step], sr) for p in range(0, len(raw), step)]
            self.assertGreater(max(probs), 0.70)

    def test_trim_trailing_silence_keeps_short_pad(self):
        frames = [bytes([i]) * 10 for i in range(10)]
        trimmed = core._trim_trailing_silence(frames, silence_frames=6, pad_frames=2)
        self.assertEqual(len(trimmed), 60)  # dropped 4 excess silent frames, kept 6

    def test_fade_out_tail_ramps_smoothly_to_zero(self):
        chunk = np.ones(2400, dtype=np.float32) * 0.8
        tail = core._fade_out_tail(chunk, 24000)
        self.assertIsNotNone(tail)
        self.assertEqual(tail.shape, (1200, 1))  # 50ms at 24kHz
        self.assertAlmostEqual(float(tail[0, 0]), 0.8, places=3)
        self.assertAlmostEqual(float(tail[-1, 0]), 0.0, places=5)


if __name__ == "__main__":
    unittest.main()
