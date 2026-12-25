import pytest

from winfo import placement
from winfo.config import Edge
from winfo.placement import Display, Rect

# A main display with a taskbar at the bottom, one at 150% to its left and higher up, and one above it.
MAIN = Display("main", Rect(0, 0, 1920, 1080), Rect(0, 0, 1920, 1032), primary=True)
LEFT = Display("left", Rect(-1707, -300, 1707, 960), Rect(-1707, -300, 1707, 912))
ABOVE = Display("above", Rect(200, -1440, 2560, 1440), Rect(200, -1440, 2560, 1440))
ALL = (MAIN, LEFT, ABOVE)


@pytest.mark.parametrize("display", ALL)
@pytest.mark.parametrize("edge", [Edge.LEFT, Edge.RIGHT, Edge.TOP, Edge.BOTTOM])
def test_docked_strip_touches_the_middle_of_its_edge(display, edge):
    size = (64, 542) if placement.is_vertical(edge) else (730, 64)
    r, work = placement.dock(display.work, edge, *size), display.work
    assert (r.width, r.height) == size
    touching = {Edge.LEFT: r.x == work.x, Edge.RIGHT: r.right == work.right}
    touching |= {Edge.TOP: r.y == work.y, Edge.BOTTOM: r.bottom == work.bottom}
    assert touching[edge]
    if placement.is_vertical(edge):
        assert abs((r.y - work.y) - (work.bottom - r.bottom)) <= 1
    else:
        assert abs((r.x - work.x) - (work.right - r.right)) <= 1


@pytest.mark.parametrize(
    ("point", "expected"),
    [
        ((1900, 500), (MAIN, Edge.RIGHT)),
        ((1919, 500), (MAIN, Edge.RIGHT)),
        ((10, 500), (MAIN, Edge.LEFT)),
        ((-10, 500), (LEFT, Edge.RIGHT)),
        ((-1700, 0), (LEFT, Edge.LEFT)),
        ((-800, -290), (LEFT, Edge.TOP)),
        ((900, 1070), (MAIN, Edge.BOTTOM)),  # over the taskbar
        ((900, 1032 - 43), (MAIN, Edge.BOTTOM)),
        ((900, 1032 - 44), (MAIN, None)),
        ((900, 43), (MAIN, Edge.TOP)),
        ((900, 44), (MAIN, None)),
        ((900, -20), (ABOVE, Edge.BOTTOM)),
        ((30, 10), (MAIN, Edge.TOP)),  # in a corner the nearer edge wins
        ((-5000, 100), (LEFT, Edge.LEFT)),  # off every display
    ],
)
def test_snapping(point, expected):
    assert placement.snap(ALL, *point) == expected


def test_highlight_lies_along_the_edge():
    assert placement.highlight(MAIN.work, Edge.RIGHT) == Rect(1915, 0, 5, 1032)
    assert placement.highlight(MAIN.work, Edge.LEFT) == Rect(0, 0, 5, 1032)
    assert placement.highlight(LEFT.work, Edge.BOTTOM) == Rect(-1707, 607, 1707, 5)
    assert placement.highlight(LEFT.work, Edge.TOP) == Rect(-1707, -300, 1707, 5)


@pytest.mark.parametrize(
    ("at", "expected"),
    [
        ((100, 50), (-1607, -250)),
        ((-900, -900), (-1707, -300)),
        ((99999, 99999), (-64, 612 - 542)),
    ],
)
def test_floating_strip_stays_reachable(at, expected):
    r = placement.float_at(LEFT, *at, 64, 542)
    assert (r.x, r.y) == expected


def test_strip_larger_than_the_display_shows_its_beginning():
    r = placement.float_at(LEFT, 5, 5, 64, 5000)
    assert r.y == LEFT.work.y


def test_missing_display_falls_back_to_the_main_one_and_returns():
    assert placement.find_display(ALL, "left") is LEFT
    assert placement.find_display((MAIN, ABOVE), "left") is MAIN
    assert placement.find_display((ABOVE, MAIN), "") is MAIN
    assert placement.find_display((ABOVE, LEFT), "gone") is ABOVE


def test_identity_of_displays():
    assert placement.identify("Dell Inc.", "U3818DW", "97F8 ", "DISPLAY1") == "Dell Inc./U3818DW/97F8"
    assert placement.identify("Dell Inc.", "U3818DW", "", "UID1") == "Dell Inc./U3818DW @ UID1"
    assert placement.identify("Dell Inc.", "U3818DW", "0000", "UID1") == "Dell Inc./U3818DW @ UID1"
    assert placement.identify("Generic", "", "", "UID1") == "UID1"
    twins = [(Display("same", d.area, d.work), f"UID{i}") for i, d in enumerate((LEFT, ABOVE), 1)]
    assert [d.identity for d in placement.unique([*twins, (MAIN, "UID3")])] == ["same @ UID1", "same @ UID2", "main"]


def test_a_display_is_found_again_when_a_twin_comes_or_goes():
    one, two = (Display(f"Dell/U38 @ {n}", d.area, d.work) for n, d in (("1", LEFT), ("2", ABOVE)))
    assert placement.find_display((MAIN, one, two), "Dell/U38 @ 2") is two
    assert placement.find_display((MAIN, one, two), "Dell/U38") is one  # saved while its serial number was unique
    alone = Display("Dell/U38", LEFT.area, LEFT.work)
    assert placement.find_display((MAIN, alone), "Dell/U38 @ 2") is alone
    assert placement.find_display((MAIN, two), "Dell/U38 @ 1") is two  # plugged in elsewhere
    assert placement.find_display((MAIN, two), "Dell/U3") is MAIN
    assert placement.match_display((MAIN, two), "gone") is None
    assert placement.match_display((MAIN, two), "") is None


def fit(room):
    lengths = [68, 157, 281, 316, 360, 459, 542]
    return placement.fit(lambda n: lengths[n - 1], 7, room)


def test_strip_shrinks_to_three_quarters_and_then_leaves_gadgets_out():
    assert fit(1032) == (7, 1)
    assert fit(558) == (7, 1)
    count, scale = fit(500)
    assert (count, round(scale, 3)) == (7, round(484 / 542, 3))
    count, scale = fit(0.75 * 542 + 16 - 1)
    assert count == 6
    assert scale == pytest.approx((0.75 * 542 - 1) / 459)
    assert fit(20) == (1, 0.75)


def test_toolbar_is_outside_the_strip_on_the_side_with_room():
    strip = placement.dock(MAIN.work, Edge.RIGHT, 64, 542)
    r = placement.place_toolbar(strip, 32, 84, MAIN.work, True)
    assert (r.right, r.y) == (strip.x - 2, strip.y + 4)
    strip = placement.dock(LEFT.work, Edge.LEFT, 64, 542)
    assert placement.place_toolbar(strip, 32, 84, LEFT.work, True).x == strip.right + 2
    strip = placement.dock(MAIN.work, Edge.BOTTOM, 730, 64)
    assert placement.place_toolbar(strip, 84, 32, MAIN.work, False).bottom == strip.y - 2
    strip = placement.dock(ABOVE.work, Edge.TOP, 730, 64)
    assert placement.place_toolbar(strip, 84, 32, ABOVE.work, False).y == strip.bottom + 2


@pytest.mark.parametrize("display", ALL)
@pytest.mark.parametrize("edge", [Edge.LEFT, Edge.RIGHT, Edge.TOP, Edge.BOTTOM])
@pytest.mark.parametrize("offset", [8, 73, 300, 460])
@pytest.mark.parametrize("size", [(190, 60), (238, 230), (300, 400)])
def test_flyout_covers_neither_toolbar_nor_strip(display, edge, offset, size):
    vertical = placement.is_vertical(edge)
    strip = placement.dock(display.work, edge, *((64, 542) if vertical else (730, 64)))
    toolbar = placement.place_toolbar(strip, *((32, 84) if vertical else (84, 32)), display.work, vertical)
    gadget = Rect(strip.x + 6, strip.y + offset, 52, 60) if vertical else Rect(strip.x + offset, strip.y + 6, 60, 52)
    r = placement.place_flyout(gadget, *size, toolbar, display.work, vertical)
    assert not r.overlaps(toolbar)
    assert not r.overlaps(strip)
    assert r.x >= display.work.x
    assert r.y >= display.work.y
    assert r.right <= display.work.right
    assert r.bottom <= display.work.bottom
