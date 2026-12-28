"""Phase 4.1 tests: structured UFO UIA-first inspection, WinRT local OCR, observation cache, and display topology."""
import io
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from PIL import Image, ImageDraw, ImageFont

import ai_settings
import display_manager as dm
import screen_context as sc
import vision
import windows_agent


def _render_synthetic_image(lines: list[str], *, size=(900, 320)) -> bytes:
    """Create an in-memory PNG of synthetic text (never saved to disk)."""
    img = Image.new("RGB", size, (255, 255, 255))
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype(r"C:\Windows\Fonts\consola.ttf", 22)
    except OSError:
        font = ImageFont.load_default()
    y = 28
    for line in lines:
        draw.text((28, y), line, fill=(18, 18, 28), font=font)
        y += 38
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


class ScreenContextTests(unittest.TestCase):
    def setUp(self):
        self.tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.opt_in = Path(self.tmp) / "vision.enabled"
        self.disp_opt_in = Path(self.tmp) / "vision-display.enabled"
        self.enterContext(patch.object(vision, "OPT_IN", self.opt_in))
        self.enterContext(patch.object(dm, "DISPLAY_OPT_IN", self.disp_opt_in))
        self.enterContext(patch.dict(os.environ, {"GWEN_PROVIDER": "groq"}, clear=False))
        self.enterContext(patch.object(ai_settings, "KEY", Path(self.tmp) / "groq.dpapi"))
        ai_settings.save("gsk_" + "v" * 30, ai_settings.VISION_KEY)
        self.stop = threading.Event()
        self.approve = Mock(return_value=True)
        self.progress = Mock()

    def test_v2_uia_resolves_without_capture_or_cloud(self):
        fake_obs = {
            "ok": True,
            "source": "ufo_uia",
            "hwnd": 42,
            "pid": 1234,
            "process": "notepad",
            "title": "notes.txt - Notepad",
            "bounds": [0, 0, 800, 600],
            "controls": [
                {"label": "Run Tests", "role": "Button", "bounds": [10, 10, 90, 40], "enabled": True},
                {"label": "Copy Error", "role": "Button", "bounds": [100, 10, 190, 40], "enabled": True},
            ],
            "text_blocks": ["BeanCreationException: Port 8080 was already in use"],
            "uncertainty": "low",
        }
        cache = sc.ObservationCache()
        with patch.object(vision, "select_window", return_value=(42, "notes.txt - Notepad", "notepad")), \
             patch.object(windows_agent, "inspect_window", return_value=fake_obs), \
             patch.object(vision, "capture_window") as cap, \
             patch("requests.post") as post:
            reply = vision.inspect_structured_first(
                {"target": "notepad", "question": "read the error and buttons in notepad"},
                self.approve,
                self.stop,
                self.progress,
                cache=cache,
            )
        self.assertIn("UI Automation (zero screenshots)", reply)
        self.assertIn("BeanCreationException", reply)
        self.assertIn("Run Tests (Button)", reply)
        cap.assert_not_called()
        post.assert_not_called()
        self.approve.assert_not_called()
        self.assertEqual(len(cache.active_summary()), 1)

    def test_v2_missing_control_cancel_and_disabled_vision_zero_captures(self):
        high_unc = {"ok": True, "source": "ufo_uia", "controls": [], "text_blocks": [], "uncertainty": "high"}
        # Case A: cloud vision OFF, user declines local OCR -> zero captures, zero cloud calls
        self.approve.return_value = False
        with patch.object(vision, "select_window", return_value=(42, "CustomCanvas", "app")), \
             patch.object(windows_agent, "inspect_window", return_value=high_unc), \
             patch.object(vision, "capture_window") as cap, \
             patch("requests.post") as post:
            reply = vision.inspect_structured_first(
                {"target": "app", "question": "what is shown in this window"},
                self.approve,
                self.stop,
                self.progress,
            )
        self.assertIn("screen vision is off", reply.lower())
        self.assertIn("zero screenshots", reply.lower())
        cap.assert_not_called()
        post.assert_not_called()

        # Case B: known synthetic window, user declines the cloud review.
        vision.set_enabled(True)
        self.enterContext(patch.object(vision, "_pid_for_hwnd", return_value=77))
        self.enterContext(patch.object(vision, "_safe_bounds", return_value=(0, 0, 400, 300)))
        with patch.object(vision, "select_window", return_value=(42, "CustomCanvas", "app")), \
             patch.object(windows_agent, "inspect_window", return_value=high_unc), \
             patch.object(vision, "capture_window") as cap, \
             patch("requests.post") as post:
            reply = vision.inspect_structured_first(
                {"target": "app", "question": "describe the icon"},
                self.approve,
                self.stop,
                self.progress,
            )
        self.assertIn("cancelled", reply.lower())
        cap.assert_not_called()
        post.assert_not_called()

    def test_v2_local_winrt_ocr_synthetic_ide_error_in_memory(self):
        png = _render_synthetic_image([
            "Error: ApplicationContextException",
            "NullPointerException at UserService.java:42",
            "Web server failed to start. Port 8080 was already in use.",
        ])
        res = sc.local_ocr(png, self.stop)
        self.assertTrue(res.get("ok"), f"OCR failed: {res}")
        self.assertEqual(res["source"], "winrt_ocr")
        self.assertEqual(res["uncertainty"], "low")
        text = res["text"]
        self.assertIn("ApplicationContextException", text)
        self.assertIn("NullPointerException", text)
        self.assertIn("8080", text)
        self.assertTrue(res["lines"])

    def test_v2_local_ocr_fallback_without_cloud_call(self):
        high_unc = {"ok": True, "source": "ufo_uia", "controls": [], "text_blocks": [], "uncertainty": "high"}
        ocr_ok = {
            "ok": True,
            "source": "winrt_ocr",
            "text": "ERROR 503 Service Unavailable",
            "lines": [{"text": "ERROR 503 Service Unavailable", "bounds": [0, 0, 200, 30]}],
            "uncertainty": "low",
        }
        with patch.object(windows_agent, "inspect_window", return_value=high_unc), \
             patch.object(sc, "local_ocr", return_value=ocr_ok), \
             patch("requests.post") as post:
            res = sc.observe_window(
                42,
                "Terminal",
                "windowsterminal",
                "read the error text",
                cancel=self.stop,
                approve_ocr=self.approve,
                capture_fn=lambda _h: b"fake-jpeg",
            )
        self.assertTrue(res["resolved"])
        self.assertEqual(res["source"], "winrt_ocr")
        self.assertIn("ERROR 503", res["answer"])
        self.assertIn("zero cloud transmission", "\n".join(self.approve.call_args.args[0]).lower())
        post.assert_not_called()

    def test_v3_window_disambiguation_and_cancel(self):
        wins = [
            (10, "App.java - IntelliJ IDEA", "idea64"),
            (20, "Service.java - IntelliJ IDEA", "idea64"),
        ]
        with patch.object(vision, "enumerate_windows", return_value=wins), \
             patch("ctypes.windll.user32.IsIconic", return_value=0):
            chosen = vision.select_window("intellij", choose=lambda items: items[1][0])
            self.assertEqual(chosen, wins[1])
            with self.assertRaises(vision.VisionError):
                vision.select_window("intellij", choose=lambda _items: None)

    def test_v3_bounds_and_topology_change_abort_before_send(self):
        vision.set_enabled(True)
        with patch.object(vision, "select_window", return_value=(42, "Demo", "notepad")), \
             patch.object(vision, "_safe_bounds", side_effect=[(0, 0, 500, 400), (20, 20, 520, 420)]), \
             patch.object(vision, "_pid_for_hwnd", return_value=999), \
             patch.object(dm, "topology_fingerprint", return_value=("t1",)), \
             patch.object(dm, "monitor_for_rect", return_value=None), \
             patch.object(vision, "capture_window") as cap, \
             patch.object(vision, "ask_vision") as ask:
            reply = vision.run({"target": "notepad", "question": "Describe"}, self.approve, self.stop, self.progress)
        self.assertIn("changed", reply.lower())
        cap.assert_not_called()
        ask.assert_not_called()

    def test_v5_observation_cache_staleness_and_clear(self):
        cache = sc.ObservationCache(max_items=2, ttl=60.0)
        obs1 = sc.WindowObservation(
            hwnd=1, pid=10, process="notepad", title="a.txt",
            bounds=(0, 0, 400, 300), monitor_id="display-1", topology=("t1",),
            foreground_hwnd=1, source="ufo_uia", summary="hello", controls_count=2, captured_at=100.0,
        )
        cache.record(obs1)
        self.assertIsNotNone(cache.get(1, current_title="a.txt", current_bounds=(0, 0, 400, 300), current_topology=("t1",), now=120.0))
        # Changed title invalidates
        self.assertIsNone(cache.get(1, current_title="b.txt", current_bounds=(0, 0, 400, 300), current_topology=("t1",), now=120.0))
        # Changed bounds invalidates
        cache.record(obs1)
        self.assertIsNone(cache.get(1, current_title="a.txt", current_bounds=(10, 0, 410, 300), current_topology=("t1",), now=120.0))
        # Changed topology invalidates
        cache.record(obs1)
        self.assertIsNone(cache.get(1, current_title="a.txt", current_bounds=(0, 0, 400, 300), current_topology=("t2",), now=120.0))
        # Foreground switch invalidates when required
        cache.record(obs1)
        self.assertIsNone(cache.get(1, current_title="a.txt", current_bounds=(0, 0, 400, 300), current_topology=("t1",), current_foreground=99, require_foreground=True, now=120.0))
        # TTL expiry invalidates
        cache.record(obs1)
        self.assertIsNone(cache.get(1, current_title="a.txt", current_bounds=(0, 0, 400, 300), current_topology=("t1",), now=200.0))
        # Eviction cap & clear
        cache.record(obs1)
        cache.clear()
        self.assertEqual(cache.active_summary(now=100.0), [])

    def test_v6_v7_display_topology_negative_coords_dpi_and_privacy(self):
        # Live single-monitor sanity check
        live_mons = dm.list_monitors()
        self.assertGreaterEqual(len(live_mons), 1)
        self.assertTrue(any(m.primary for m in live_mons))

        # Mocked mixed-DPI multi-monitor layout with negative coordinates & rotation
        m_left = dm.MonitorInfo("display-2", r"\\.\DISPLAY2", False, (-1920, 0, 0, 1080), (-1920, 0, 0, 1040), 144, 144, 150, 90)
        m_main = dm.MonitorInfo("display-1", r"\\.\DISPLAY1", True, (0, 0, 1920, 1080), (0, 0, 1920, 1040), 120, 120, 125, 0)
        self.assertEqual(dm.desktop_to_image_coords(-960, 540, m_left, (1920, 1080)), (960, 540))
        self.assertEqual(dm.monitor_for_rect((-500, 100, -100, 400), [m_main, m_left]), m_left)

        # Separate opt-in gate required for display capture
        self.assertFalse(dm.is_display_enabled())
        with self.assertRaises(dm.DisplayCaptureError):
            dm.capture_displays([m_main], expected_topology=dm.topology_fingerprint([m_main]), windows=[], is_private_fn=vision.is_private_window, bounds_fn=lambda _: (0, 0, 100, 100))

        # Topology change aborts display capture
        dm.set_display_enabled(True)
        with patch.object(dm, "topology_fingerprint", return_value=("new_topo",)):
            with self.assertRaises(dm.DisplayCaptureError):
                dm.capture_displays([m_main], expected_topology=("old_topo",), windows=[], is_private_fn=vision.is_private_window, bounds_fn=lambda _: (0, 0, 100, 100))

        # Overlapping private window blocks display capture
        topo = dm.topology_fingerprint([m_main])
        with patch.object(dm, "topology_fingerprint", return_value=topo):
            with self.assertRaises(dm.DisplayCaptureError):
                dm.capture_displays(
                    [m_main],
                    expected_topology=topo,
                    windows=[(77, "My Vault - Bitwarden", "chrome")],
                    is_private_fn=vision.is_private_window,
                    bounds_fn=lambda _: (100, 100, 600, 500),
                )

        # Private window on unselected monitor does NOT block capture of safe monitor
        blocked = dm.private_windows_on_monitors(
            [m_main],
            [(77, "My Vault - Bitwarden", "chrome")],
            vision.is_private_window,
            lambda _: (-1000, 100, -200, 500),
        )
        self.assertEqual(blocked, [])


if __name__ == "__main__":
    unittest.main()
