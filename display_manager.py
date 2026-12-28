"""Phase 4.1 display topology, DPI scaling, negative coordinates, and opt-in display capture.

Security & privacy contract:
- Separate opt-in gate (.runtime/vision-display.enabled), strictly OFF by default.
- Never silently widen a failed single-window capture into full-display capture.
- Validates topology fingerprint (monitor count, bounds, DPI, orientation) before capture.
- Refuses display capture if any visible private/sensitive/unknown-process window intersects a selected display.
- Encodes in memory only; never saves display images to disk.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass
import io
from typing import Callable

from app_registry import ROOT

DISPLAY_OPT_IN = ROOT / ".runtime/vision-display.enabled"
MDT_EFFECTIVE_DPI = 0
ENUM_CURRENT_SETTINGS = -1
MONITORINFOF_PRIMARY = 1


class DisplayCaptureError(RuntimeError):
    """Expected refusal or precondition failure during display enumeration or capture."""


@dataclass(frozen=True)
class MonitorInfo:
    id: str
    device: str
    primary: bool
    bounds: tuple[int, int, int, int]
    work_area: tuple[int, int, int, int]
    dpi_x: int
    dpi_y: int
    scale_pct: int
    orientation: int


def is_display_enabled() -> bool:
    return DISPLAY_OPT_IN.exists()


def set_display_enabled(enabled: bool) -> None:
    if enabled:
        DISPLAY_OPT_IN.parent.mkdir(parents=True, exist_ok=True)
        DISPLAY_OPT_IN.touch()
    else:
        DISPLAY_OPT_IN.unlink(missing_ok=True)


class _MONITORINFOEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
        ("szDevice", wintypes.WCHAR * 32),
    ]


class _DEVMODEW(ctypes.Structure):
    _fields_ = [
        ("dmDeviceName", wintypes.WCHAR * 32),
        ("dmSpecVersion", wintypes.WORD),
        ("dmDriverVersion", wintypes.WORD),
        ("dmSize", wintypes.WORD),
        ("dmDriverExtra", wintypes.WORD),
        ("dmFields", wintypes.DWORD),
        ("dmPositionX", wintypes.LONG),
        ("dmPositionY", wintypes.LONG),
        ("dmDisplayOrientation", wintypes.DWORD),
        ("dmDisplayFixedOutput", wintypes.DWORD),
        ("dmColor", wintypes.SHORT),
        ("dmDuplex", wintypes.SHORT),
        ("dmYResolution", wintypes.SHORT),
        ("dmTTOption", wintypes.SHORT),
        ("dmCollate", wintypes.SHORT),
        ("dmFormName", wintypes.WCHAR * 32),
        ("dmLogPixels", wintypes.WORD),
        ("dmBitsPerPel", wintypes.DWORD),
        ("dmPelsWidth", wintypes.DWORD),
        ("dmPelsHeight", wintypes.DWORD),
        ("dmDisplayFlags", wintypes.DWORD),
        ("dmDisplayFrequency", wintypes.DWORD),
        ("dmICMMethod", wintypes.DWORD),
        ("dmICMIntent", wintypes.DWORD),
        ("dmMediaType", wintypes.DWORD),
        ("dmDitherType", wintypes.DWORD),
        ("dmReserved1", wintypes.DWORD),
        ("dmReserved2", wintypes.DWORD),
        ("dmPanningWidth", wintypes.DWORD),
        ("dmPanningHeight", wintypes.DWORD),
    ]


def _monitor_dpi(hmonitor) -> tuple[int, int]:
    try:
        dx = ctypes.c_uint(96)
        dy = ctypes.c_uint(96)
        hr = ctypes.windll.shcore.GetDpiForMonitor(
            hmonitor, MDT_EFFECTIVE_DPI, ctypes.byref(dx), ctypes.byref(dy)
        )
        if hr == 0 and dx.value > 0 and dy.value > 0:
            return int(dx.value), int(dy.value)
    except Exception:
        pass
    return 96, 96


def _monitor_orientation(device_name: str) -> int:
    try:
        dm = _DEVMODEW()
        dm.dmSize = ctypes.sizeof(_DEVMODEW)
        if ctypes.windll.user32.EnumDisplaySettingsW(device_name, ENUM_CURRENT_SETTINGS, ctypes.byref(dm)):
            return {0: 0, 1: 90, 2: 180, 3: 270}.get(int(dm.dmDisplayOrientation), 0)
    except Exception:
        pass
    return 0


def list_monitors() -> list[MonitorInfo]:
    """Enumerate all connected Windows monitors with bounds, DPI, scale, and orientation."""
    user32 = ctypes.windll.user32
    raw: list[dict] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)
    def callback(hmon, _hdc, _lprect, _data):
        info = _MONITORINFOEXW()
        info.cbSize = ctypes.sizeof(_MONITORINFOEXW)
        if not user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
            return True
        b = info.rcMonitor
        w = info.rcWork
        dpi_x, dpi_y = _monitor_dpi(hmon)
        device = str(info.szDevice)
        raw.append({
            "device": device,
            "primary": bool(info.dwFlags & MONITORINFOF_PRIMARY),
            "bounds": (int(b.left), int(b.top), int(b.right), int(b.bottom)),
            "work_area": (int(w.left), int(w.top), int(w.right), int(w.bottom)),
            "dpi_x": dpi_x,
            "dpi_y": dpi_y,
            "scale_pct": round(max(dpi_x, dpi_y) * 100 / 96),
            "orientation": _monitor_orientation(device),
        })
        return True

    user32.EnumDisplayMonitors(None, None, callback, 0)
    raw.sort(key=lambda m: (not m["primary"], m["bounds"][0], m["bounds"][1], m["device"]))
    return [
        MonitorInfo(id=f"display-{idx}", **entry)
        for idx, entry in enumerate(raw, 1)
    ]


def topology_fingerprint(monitors: list[MonitorInfo] | None = None) -> tuple:
    """Stable comparable representation of current display layout and scaling."""
    items = list_monitors() if monitors is None else monitors
    return tuple((m.device, m.bounds, m.dpi_x, m.dpi_y, m.orientation) for m in items)


def rects_intersect(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> bool:
    return min(a[2], b[2]) > max(a[0], b[0]) and min(a[3], b[3]) > max(a[1], b[1])


def intersection_area(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> int:
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    return w * h if w > 0 and h > 0 else 0


def monitor_for_rect(
    rect: tuple[int, int, int, int],
    monitors: list[MonitorInfo] | None = None,
) -> MonitorInfo | None:
    """Return the monitor containing the largest area of rect."""
    items = list_monitors() if monitors is None else monitors
    if not items:
        return None
    best = max(items, key=lambda m: intersection_area(rect, m.bounds))
    return best if intersection_area(rect, best.bounds) > 0 else None


def desktop_to_image_coords(
    dx: int,
    dy: int,
    monitor: MonitorInfo,
    image_size: tuple[int, int],
) -> tuple[int, int]:
    """Map virtual-desktop coordinates (supporting negative origins & DPI) to image pixels."""
    left, top, right, bottom = monitor.bounds
    mw = max(1, right - left)
    mh = max(1, bottom - top)
    iw, ih = image_size
    ix = round((dx - left) * iw / mw)
    iy = round((dy - top) * ih / mh)
    return ix, iy


def private_windows_on_monitors(
    selected_monitors: list[MonitorInfo],
    windows: list[tuple[int, str, str]],
    is_private_fn: Callable[[str, str], bool],
    bounds_fn: Callable[[int], tuple[int, int, int, int]],
) -> list[tuple[int, str, str]]:
    """Return any visible private or unidentified-process windows intersecting selected monitors."""
    hits: list[tuple[int, str, str]] = []
    for hwnd, title, proc in windows:
        if proc and not is_private_fn(title, proc):
            continue
        try:
            wbounds = bounds_fn(hwnd)
        except Exception:
            # Fail closed if a potentially sensitive window's bounds cannot be verified.
            hits.append((hwnd, title, proc))
            continue
        if any(rects_intersect(wbounds, m.bounds) for m in selected_monitors):
            hits.append((hwnd, title, proc))
    return hits


def capture_displays(
    selected_monitors: list[MonitorInfo],
    *,
    expected_topology: tuple,
    windows: list[tuple[int, str, str]],
    is_private_fn: Callable[[str, str], bool],
    bounds_fn: Callable[[int], tuple[int, int, int, int]],
    max_side: int = 1600,
    require_opt_in: bool = True,
) -> bytes:
    """Capture only explicitly selected monitors to in-memory JPEG bytes (never saved to disk)."""
    if require_opt_in and not is_display_enabled():
        raise DisplayCaptureError(
            "Full-display capture is off. Enable it explicitly before requesting display vision."
        )
    if not selected_monitors:
        raise DisplayCaptureError("No display was selected for capture.")
    if topology_fingerprint() != expected_topology:
        raise DisplayCaptureError("Display layout changed. Please review a new request.")
    blocked = private_windows_on_monitors(selected_monitors, windows, is_private_fn, bounds_fn)
    if blocked:
        raise DisplayCaptureError(
            "Display capture blocked: a private or sensitive window is visible on the selected display."
        )

    from PIL import Image, ImageDraw, ImageGrab

    union = (
        min(m.bounds[0] for m in selected_monitors),
        min(m.bounds[1] for m in selected_monitors),
        max(m.bounds[2] for m in selected_monitors),
        max(m.bounds[3] for m in selected_monitors),
    )
    img = ImageGrab.grab(bbox=union, all_screens=True).convert("RGB")

    # Mask out dead/unselected regions in non-rectangular multi-monitor bounding unions.
    if len(selected_monitors) > 1 or img.size != (union[2] - union[0], union[3] - union[1]):
        mask = Image.new("L", img.size, 0)
        draw = ImageDraw.Draw(mask)
        uw = max(1, union[2] - union[0])
        uh = max(1, union[3] - union[1])
        for m in selected_monitors:
            x0 = round((m.bounds[0] - union[0]) * img.width / uw)
            y0 = round((m.bounds[1] - union[1]) * img.height / uh)
            x1 = round((m.bounds[2] - union[0]) * img.width / uw)
            y1 = round((m.bounds[3] - union[1]) * img.height / uh)
            draw.rectangle((x0, y0, x1, y1), fill=255)
        black = Image.new("RGB", img.size, (0, 0, 0))
        img = Image.composite(img, black, mask)

    img.thumbnail((max_side, max_side))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=82)
    return buf.getvalue()
