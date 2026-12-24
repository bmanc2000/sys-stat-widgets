"""Blurred glass in any shape behind a window. No Qt here; all numbers are physical pixels.

``SetWindowCompositionAttribute`` is undocumented but has been stable since Windows 10. Its
``ACCENT_ENABLE_BLURBEHIND`` mode blurs what is behind the window's whole rectangle and shows wherever the window is
painted with alpha below 255, so the window is cut to the glass shapes with ``SetWindowRgn``. The acrylic mode is not
used because it lags while a window is dragged.

A region has no partly covered pixels. It therefore keeps every pixel the shape touches, and the smooth edge is left to
the window's own antialiased painting. Without blur no region is needed: the painted shape is smooth by itself, and
clicks already pass through fully clear pixels.

Every failure is logged and reported as ``False``, never raised: blur is a nicety.
"""

import ctypes
import logging
import math
from ctypes import wintypes
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable

log = logging.getLogger(__name__)

type Rect = tuple[int, int, int, int]  # left, top, right, bottom; the last two are outside

_WCA_ACCENT_POLICY = 19
_ACCENT_DISABLED = 0
_ACCENT_ENABLE_BLURBEHIND = 3
_RDH_RECTANGLES = 1
_ROUNDING = 1e-6  # so that 150% scaling of an exact size does not spill into the next pixel


@dataclass(frozen=True, slots=True)
class Shape:
    """A rounded rectangle relative to the window. A circle has a radius of half its size."""

    x: float
    y: float
    width: float
    height: float
    radius: float = 0


class _AccentPolicy(ctypes.Structure):
    _fields_ = (
        ("AccentState", wintypes.DWORD),
        ("AccentFlags", wintypes.DWORD),
        ("GradientColor", wintypes.DWORD),
        ("AnimationId", wintypes.DWORD),
    )


class _CompositionData(ctypes.Structure):
    _fields_ = (
        ("Attribute", wintypes.DWORD),
        ("Data", ctypes.c_void_p),
        ("SizeOfData", ctypes.c_size_t),
    )


class _RegionHeader(ctypes.Structure):
    _fields_ = (
        ("dwSize", wintypes.DWORD),
        ("iType", wintypes.DWORD),
        ("nCount", wintypes.DWORD),
        ("nRgnSize", wintypes.DWORD),
        ("rcBound", wintypes.RECT),
    )


def set_glass(hwnd: int, shapes: Iterable[Shape], blur: bool) -> bool:
    """Blur behind ``shapes`` of window ``hwnd``, or remove blur and shape. Returns whether Windows accepted it.

    Call it again when the window's size, scaling or shapes change.
    """
    try:
        user32, gdi32 = _libraries()
    except (OSError, AttributeError) as e:
        log.warning("Blur is not available (%s)", e)
        return False
    if not hwnd or not user32.IsWindow(hwnd):
        return False
    rects = region_rects(shapes) if blur else []
    # The shape comes first, so that blur never shows in the gaps.
    if rects and _set_region(user32, gdi32, hwnd, rects) and _set_accent(user32, hwnd, _ACCENT_ENABLE_BLURBEHIND):
        return True
    accepted = _set_accent(user32, hwnd, _ACCENT_DISABLED)
    user32.SetWindowRgn(hwnd, None, True)
    return accepted and not blur


def region_rects(shapes: Iterable[Shape]) -> list[Rect]:
    """The pixels touched by any of the shapes, as rectangles from top to bottom and left to right."""
    rows: dict[int, list[tuple[int, int]]] = {}
    for shape in shapes:
        if shape.width <= 0 or shape.height <= 0:
            continue
        for y in range(_floor(shape.y), _ceil(shape.y + shape.height)):
            rows.setdefault(y, []).append(_span(shape, y))
    rects: list[Rect] = []
    band: list[tuple[int, int]] = []
    top = bottom = 0
    for y in sorted(rows):
        spans = _merge(rows[y])
        if spans != band or y != bottom:
            rects += [(left, top, right, bottom) for left, right in band]
            band, top = spans, y
        bottom = y + 1
    return rects + [(left, top, right, bottom) for left, right in band]


def _span(shape: Shape, y: int) -> tuple[int, int]:
    """First and last pixel column the shape touches in pixel row ``y``."""
    radius = min(shape.radius, shape.width / 2, shape.height / 2)
    top, bottom = shape.y + radius, shape.y + shape.height - radius
    # How far the part of this row nearest the middle is into a rounded end.
    into = max(0.0, top - (y + 1), y - bottom)
    inset = radius - math.sqrt(max(0.0, radius * radius - into * into))
    return _floor(shape.x + inset), _ceil(shape.x + shape.width - inset)


def _merge(spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    merged: list[tuple[int, int]] = []
    for left, right in sorted(spans):
        if merged and left <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(right, merged[-1][1]))
        else:
            merged.append((left, right))
    return merged


def _floor(value: float) -> int:
    return math.floor(value + _ROUNDING)


def _ceil(value: float) -> int:
    return math.ceil(value - _ROUNDING)


def _libraries():
    user32 = ctypes.WinDLL("user32")
    user32.IsWindow.argtypes = (wintypes.HWND,)
    user32.IsWindow.restype = wintypes.BOOL
    user32.SetWindowRgn.argtypes = (wintypes.HWND, wintypes.HRGN, wintypes.BOOL)
    user32.SetWindowRgn.restype = ctypes.c_int
    user32.SetWindowCompositionAttribute.argtypes = (wintypes.HWND, ctypes.POINTER(_CompositionData))
    user32.SetWindowCompositionAttribute.restype = wintypes.BOOL
    gdi32 = ctypes.WinDLL("gdi32")
    gdi32.ExtCreateRegion.argtypes = (ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p)
    gdi32.ExtCreateRegion.restype = wintypes.HRGN
    gdi32.DeleteObject.argtypes = (wintypes.HGDIOBJ,)
    gdi32.DeleteObject.restype = wintypes.BOOL
    return user32, gdi32


def _set_region(user32, gdi32, hwnd: int, rects: list[Rect]) -> bool:
    bounds = wintypes.RECT(
        min(r[0] for r in rects), min(r[1] for r in rects), max(r[2] for r in rects), max(r[3] for r in rects)
    )
    body = (wintypes.RECT * len(rects))(*rects)
    header = _RegionHeader(ctypes.sizeof(_RegionHeader), _RDH_RECTANGLES, len(rects), ctypes.sizeof(body), bounds)
    data = bytes(header) + bytes(body)
    region = gdi32.ExtCreateRegion(None, len(data), data)
    if not region:
        log.warning("Windows did not accept the glass shape (%s rectangles)", len(rects))
        return False
    if not user32.SetWindowRgn(hwnd, region, True):  # on success the region belongs to Windows
        gdi32.DeleteObject(region)
        log.warning("Windows did not cut the window to the glass shape")
        return False
    return True


def _set_accent(user32, hwnd: int, state: int) -> bool:
    accent = _AccentPolicy(state, 0, 0, 0)
    data = _CompositionData(_WCA_ACCENT_POLICY, ctypes.addressof(accent), ctypes.sizeof(accent))
    if user32.SetWindowCompositionAttribute(hwnd, data):
        return True
    log.warning("Windows did not accept the blur setting (%s)", state)
    return False
