"""Tests for model_usage.py quota tracking and Antigravity-style 3-pane Chat UI layout."""
from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import ai_settings
import model_usage


class ModelUsageTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.usage_file = Path(self._tmp.name) / "model-usage.json"
        self.enterContext(patch.object(model_usage, "USAGE_FILE", self.usage_file))
        self.enterContext(patch.object(model_usage, "_CACHE", None))

    def test_passive_header_recording_and_no_secrets_persisted(self):
        model_usage.record_http_response(
            "groq",
            {
                "x-ratelimit-limit-requests": "100",
                "x-ratelimit-remaining-requests": "12",
                "x-ratelimit-reset-requests": "11h20m",
                "x-ratelimit-limit-tokens": "8000",
                "x-ratelimit-remaining-tokens": "6400",
                "authorization": "Bearer gsk_SECRET_SHOULD_NEVER_SAVE",
            },
            tokens=450,
        )
        raw = self.usage_file.read_text(encoding="utf-8")
        self.assertNotIn("gsk_SECRET", raw)
        parsed = json.loads(raw)
        self.assertEqual(parsed["groq"]["remaining_requests"], 12)
        self.assertEqual(parsed["groq"]["limit_requests"], 100)

        with patch.object(ai_settings, "key_path", side_effect=lambda slot: Path(self._tmp.name) / ("exists" if slot == "groq" else "missing")):
            (Path(self._tmp.name) / "exists").write_text("x", encoding="utf-8")
            snaps = {s.slot: s for s in model_usage.get_snapshots()}
        self.assertEqual(snaps["groq"].headline, "12 / 100 reqs left")
        self.assertEqual(snaps["groq"].status, "low")
        self.assertAlmostEqual(snaps["groq"].percent_remaining, 12.0)
        self.assertEqual(snaps["local"].status, "unlimited")
        self.assertEqual(snaps["local"].percent_remaining, 100.0)

    def test_openrouter_credits_parsing_zero_tokens(self):
        fake_credits = Mock(status_code=200)
        fake_credits.json.return_value = {"data": {"total_credits": 5.0, "total_usage": 0.45}}
        fake_key = Mock(status_code=200)
        fake_key.json.return_value = {"data": {"usage": 0.45, "usage_daily": 0.05, "is_free_tier": False}}
        key_file = Path(self._tmp.name) / "or.dpapi"
        key_file.write_text("enc", encoding="utf-8")
        with patch.object(ai_settings, "key_path", side_effect=lambda slot: key_file if slot == "openrouter" else Path(self._tmp.name) / "nope"), \
             patch.object(ai_settings, "read", return_value="sk-or-dummy"), \
             patch.object(model_usage.requests, "get", side_effect=[fake_credits, fake_key]):
            model_usage.refresh_openrouter()
            snaps = {s.slot: s for s in model_usage.get_snapshots()}
        self.assertIn("$4.550 / $5.00 left", snaps["openrouter"].headline)
        self.assertEqual(snaps["openrouter"].status, "ok")
        self.assertAlmostEqual(snaps["openrouter"].percent_remaining, 91.0)


if __name__ == "__main__":
    unittest.main()
