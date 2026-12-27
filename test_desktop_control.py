"""Phase 4.2 tests: typed desktop control validation, DPI mapping, focus safety, and input cleanup."""
import threading
import unittest
from unittest.mock import Mock, patch

import desktop_control as dc
import display_manager as dm
import vision
import windows_agent


class DesktopControlTests(unittest.TestCase):
    def setUp(self):
        self.scope = dc.ActionScope(
            hwnd=1234,
            pid=5678,
            process="notepad",
            title="scratch.txt - Notepad",
            bounds=(100, 100, 900, 700),
            topology=(("DISPLAY1", (0, 0, 1920, 1080), 96, 96, 0),),
        )
        self.stop = threading.Event()
        self.approve = Mock(return_value=True)

    def test_i1_validation_blocks_shell_shortcuts_and_private_windows(self):
        # Unsupported action
        with self.assertRaises(dc.ControlError):
            dc.validate_action(dc.DesktopAction("run_shell", text="dir"), self.scope)
        # Blocked shortcuts & non-allowlisted combos
        for bad in ("alt+f4", "win+r", "ctrl+alt+del", "ctrl+shift+esc", "win+x", "ctrl+q"):
            with self.subTest(shortcut=bad), self.assertRaises(dc.ControlError):
                dc.validate_action(dc.DesktopAction("shortcut", shortcut=bad), self.scope)
        # Allowlisted shortcut passes
        dc.validate_action(dc.DesktopAction("shortcut", shortcut="ctrl+s"), self.scope)
        # Arbitrary shell text rejected
        with self.assertRaises(dc.ControlError):
            dc.validate_action(dc.DesktopAction("type_text", text="powershell -enc abc"), self.scope)
        # Out-of-bounds click rejected
        with self.assertRaises(dc.ControlError):
            dc.validate_action(dc.DesktopAction("click", x=50, y=50), self.scope)
        # Private window rejected
        priv = dc.ActionScope(1, 2, "1password", "1Password - Vault", (0, 0, 500, 500), ())
        with self.assertRaises(dc.ControlError):
            dc.validate_action(dc.DesktopAction("click", x=50, y=50), priv)

    def test_i2_uia_preferred_over_coordinates(self):
        act = dc.DesktopAction("click", selector_label="Run Tests", selector_role="Button", uia_action="invoke")
        with patch.object(dc, "revalidate_scope"), \
             patch.object(windows_agent, "invoke_control", return_value={"ok": True, "source": "ufo_uia", "verified": True}) as inv, \
             patch.object(dc, "_move_pointer") as move, \
             patch.object(dc, "release_held_inputs") as rel:
            res = dc.execute_action(act, self.scope, approve=self.approve, cancel=self.stop)
        self.assertTrue(res["ok"])
        self.assertEqual(res["source"], "ufo_uia")
        inv.assert_called_once()
        move.assert_not_called()
        rel.assert_called_once()

    def test_i3_image_to_desktop_coords_dpi_and_negative_origin(self):
        # 100% scale primary
        self.assertEqual(dc.image_to_desktop_coords(400, 300, (100, 100, 900, 700), (800, 600)), (500, 400))
        # 125% / downscaled capture
        self.assertEqual(dc.image_to_desktop_coords(500, 250, (0, 0, 2000, 1000), (1000, 500)), (1000, 500))
        # 150% negative-origin left monitor
        self.assertEqual(dc.image_to_desktop_coords(960, 540, (-1920, 0, 0, 1080), (1920, 1080)), (-960, 540))

    def test_i4_focus_switch_and_bounds_change_prevent_wrong_app_input(self):
        act = dc.DesktopAction("type_text", text="hello")
        with patch("ctypes.windll.user32.IsWindow", return_value=1), \
             patch("ctypes.windll.user32.IsWindowVisible", return_value=1), \
             patch("ctypes.windll.user32.IsIconic", return_value=0), \
             patch.object(vision, "_pid_for_hwnd", return_value=5678), \
             patch.object(vision, "_window_bounds", return_value=self.scope.bounds), \
             patch.object(dm, "topology_fingerprint", return_value=self.scope.topology), \
             patch("ctypes.windll.user32.GetForegroundWindow", return_value=9999), \
             patch.object(dc, "_type_unicode_text") as typer, \
             patch.object(dc, "release_held_inputs") as rel:
            res = dc.execute_action(act, self.scope, approve=self.approve, cancel=self.stop)
        self.assertFalse(res["ok"])
        self.assertIn("focus changed", res["error"].lower())
        typer.assert_not_called()
        rel.assert_called_once()

    def test_i4_cancel_and_release_on_exception(self):
        act = dc.DesktopAction("click", x=200, y=200)
        with patch.object(dc, "revalidate_scope"), \
             patch.object(dc, "_point_root_hwnd", return_value=1234), \
             patch.object(dc, "_move_pointer", side_effect=RuntimeError("boom")), \
             patch.object(dc, "release_held_inputs") as rel:
            with self.assertRaises(RuntimeError):
                dc.execute_action(act, self.scope, approve=self.approve, cancel=self.stop)
        rel.assert_called_once()

        # Approval veto sends nothing
        self.approve.return_value = False
        with patch.object(dc, "_move_pointer") as move:
            res = dc.execute_action(act, self.scope, approve=self.approve, cancel=self.stop)
        self.assertFalse(res["ok"])
        self.assertIn("cancelled", res["error"].lower())
        move.assert_not_called()


if __name__ == "__main__":
    unittest.main()
