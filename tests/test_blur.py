import ctypes
import math
from ctypes import wintypes

import pytest

from winfo.win32 import blur
from winfo.win32.blur import Shape, region_rects, set_glass


def pixels(rects):
    found = [(x, y) for left, top, right, bottom in rects for y in range(top, bottom) for x in range(left, right)]
    assert len(found) == len(set(found)), "rectangles overlap"
    return set(found)


def test_plain_rectangle():
    assert region_rects([Shape(2, 3, 10, 5)]) == [(2, 3, 12, 8)]


def test_nothing_gives_no_region():
    assert region_rects([]) == []
    assert region_rects([Shape(0, 0, 0, 10), Shape(0, 0, 10, -1)]) == []


@pytest.mark.parametrize("scale", [1, 1.25, 1.5, 2])
def test_circle_keeps_exactly_the_pixels_it_touches(scale):
    size = 104 * scale
    middle = radius = size / 2

    def touches(x, y):
        nearest = math.hypot(max(x - middle, middle - x - 1, 0), max(y - middle, middle - y - 1, 0))
        return nearest < radius - 1e-5

    expected = {(x, y) for x in range(int(size)) for y in range(int(size)) if touches(x, y)}
    assert pixels(region_rects([Shape(0, 0, size, size, radius)])) == expected


def test_rounded_corners_are_cut_and_symmetric():
    found = pixels(region_rects([Shape(0, 0, 136, 60, 8)]))
    assert (0, 0) not in found
    assert (8, 0) in found
    assert (0, 8) in found
    assert found == {(135 - x, y) for x, y in found} == {(x, 59 - y) for x, y in found}


def test_radius_is_limited_to_half_the_size():
    assert region_rects([Shape(0, 0, 20, 20, 99)]) == region_rects([Shape(0, 0, 20, 20, 10)])


def test_gaps_between_panes_stay_clear():
    column = pixels(region_rects([Shape(0, 0, 104, 104, 52), Shape(0, 110, 104, 104, 52)]))
    assert not [p for p in column if 104 <= p[1] < 110]
    row = pixels(region_rects([Shape(0, 0, 104, 104, 52), Shape(110, 0, 104, 104, 52)]))
    assert not [p for p in row if 104 <= p[0] < 110]
    assert len(row) == len(column)


def test_overlapping_shapes_are_joined():
    assert region_rects([Shape(0, 0, 10, 4), Shape(5, 0, 10, 4)]) == [(0, 0, 15, 4)]


def test_invalid_window_is_refused_without_raising():
    assert set_glass(0, [Shape(0, 0, 9, 9)], True) is False
    assert set_glass(0xFFFFFFF0, [Shape(0, 0, 9, 9)], True) is False


def test_missing_api_is_logged_not_raised(monkeypatch, caplog):
    def missing():
        raise AttributeError("SetWindowCompositionAttribute")

    monkeypatch.setattr(blur, "_libraries", missing)
    assert set_glass(1, [Shape(0, 0, 9, 9)], True) is False
    assert "SetWindowCompositionAttribute" in caplog.text


@pytest.fixture
def window():
    """A real window that is never shown; Qt's offscreen platform has none."""
    user32 = ctypes.WinDLL("user32")
    user32.CreateWindowExW.argtypes = (
        wintypes.DWORD,
        wintypes.LPCWSTR,
        wintypes.LPCWSTR,
        wintypes.DWORD,
        *(ctypes.c_int,) * 4,
        wintypes.HWND,
        wintypes.HMENU,
        wintypes.HINSTANCE,
        ctypes.c_void_p,
    )
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.DestroyWindow.argtypes = (wintypes.HWND,)
    popup = 0x80000000
    hwnd = user32.CreateWindowExW(0, "STATIC", "winfo test", popup, 0, 0, 104, 214, None, None, None, None)
    assert hwnd
    yield hwnd
    user32.DestroyWindow(hwnd)


def in_region(hwnd, *points):
    user32, gdi32 = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
    user32.GetWindowRgn.argtypes = (wintypes.HWND, wintypes.HRGN)
    gdi32.CreateRectRgn.restype = wintypes.HRGN
    gdi32.PtInRegion.argtypes = (wintypes.HRGN, ctypes.c_int, ctypes.c_int)
    gdi32.DeleteObject.argtypes = (wintypes.HGDIOBJ,)
    region = gdi32.CreateRectRgn(0, 0, 0, 0)
    try:
        if not user32.GetWindowRgn(hwnd, region):
            return None  # the window has no region
        return [bool(gdi32.PtInRegion(region, x, y)) for x, y in points]
    finally:
        gdi32.DeleteObject(region)


def test_real_window_is_cut_to_the_shapes_and_restored(window):
    shapes = [Shape(0, 0, 104, 104, 52), Shape(0, 110, 104, 104, 52)]
    assert set_glass(window, shapes, True) is True
    # middle of a pane, its corner, the gap, middle of the other pane
    assert in_region(window, (52, 52), (1, 1), (52, 107), (52, 160)) == [True, False, False, True]
    assert set_glass(window, shapes, False) is True
    assert in_region(window) is None


@pytest.mark.parametrize("broken", ["_set_region", "_set_accent"])
def test_failure_leaves_a_window_without_a_region(window, monkeypatch, broken):
    monkeypatch.setattr(blur, broken, lambda *_args: False)
    assert set_glass(window, [Shape(0, 0, 50, 50, 25)], True) is False
    assert in_region(window) is None
