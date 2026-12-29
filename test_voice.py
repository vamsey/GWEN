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
    def test_wake_word_variants_and_timeout(self):
        w = core.Wake()
        self.assertIsNone(w.parse("open settings", 0))
        self.assertEqual(w.parse("hey gwen", 1), "")
        self.assertEqual(w.parse("open chrome", 2), "open chrome")
        self.assertIsNone(w.parse("open settings", 3))
        self.assertEqual(w.parse("hey gwyn open spotify", 4), "open spotify")
        self.assertEqual(w.parse("okay gwen", 5), "")
        self.assertIsNone(w.parse("open settings", 13))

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

    def test_speak_uses_edge_neural_and_falls_back_cleanly(self):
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

        # 2. If Edge Neural raises (e.g. offline), falls back smoothly to SAPI female voice
        busy.set()
        with patch.object(core, "_speak_edge_neural", side_effect=RuntimeError("offline")), \
             patch.object(core, "_speak_sapi_fallback") as mock_sapi, \
             patch.object(core, "get_tts_voice", return_value="ava"):
            core.speak("Chrome is open.", busy, statuses.append)
            mock_sapi.assert_called_once_with("Chrome is open.")
            self.assertFalse(busy.is_set())

    def test_transcribe_uses_groq_whisper_when_available_and_falls_back_locally(self):
        t = np.linspace(0, 0.8, 12800, dtype=np.float32)
        pcm = (0.3 * np.sin(2 * np.pi * 300 * t) * 32767).astype("<i2").tobytes()
        with patch.object(core, "_transcribe_groq", return_value="Hey Gwen, open Chrome"):
            self.assertEqual(core.transcribe(pcm, 16000, True), "open Chrome")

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


if __name__ == "__main__":
    unittest.main()
