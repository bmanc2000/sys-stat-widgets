import pytest

from winfo import placement
from winfo.config import Align, Edge
from winfo.placement import Display, Rect, Target

# A main display with a taskbar at the bottom, one at 150% to its left and higher up, and one above it.
MAIN = Display("main", Rect(0, 0, 1920, 1080), Rect(0, 0, 1920, 1032), primary=True)
LEFT = Display("left", Rect(-1707, -300, 1707, 960), Rect(-1707, -300, 1707, 912))
ABOVE = Display("above", Rect(200, -1440, 2560, 1440), Rect(200, -1440, 2560, 1440))
ALL = (MAIN, LEFT, ABOVE)


NAMED = (Align.START, Align.MIDDLE, Align.END)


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
    target = placement.snap(ALL, *point)
    assert (target.display, target.edge) == expected


def slide(*points):
    target = None
    for point in points:
        target = placement.snap(ALL, *point, target)
    return target


def test_the_way_into_a_corner_decides_the_direction():
    corner = (1915, 3)
    assert slide((1900, 500), (1900, 40), corner) == Target(MAIN, Edge.RIGHT)
    assert slide((900, 10), (1880, 10), corner) == Target(MAIN, Edge.TOP)
    assert slide((1900, 500), (1000, 500), (1000, 10), corner).edge is Edge.TOP  # away from an edge, it is forgotten
    assert slide((900, 1040), (10, 1079)) == Target(MAIN, Edge.BOTTOM)  # over the taskbar
    assert slide((10, 500), (10, 1079)) == Target(MAIN, Edge.LEFT)
    # Another display starts afresh, also where the two touch.
    assert slide((10, 500), (-10, 500)) == Target(LEFT, Edge.RIGHT)
    assert slide((900, 20), (900, -20)) == Target(ABOVE, Edge.BOTTOM)


@pytest.mark.parametrize("display", ALL)
@pytest.mark.parametrize("edge", [Edge.LEFT, Edge.RIGHT, Edge.TOP, Edge.BOTTOM])
def test_strip_stays_where_it_is_dropped_along_its_edge(display, edge):
    vertical = placement.is_vertical(edge)
    size = (64, 542) if vertical else (730, 64)
    length, work = max(size), display.work
    begin, whole = (work.y, work.height) if vertical else (work.x, work.width)
    room = whole - length
    named = {Align.START: 0, Align.MIDDLE: room // 2, Align.END: room}
    for at in range(-60, room + 60, 7):
        target = placement.settle(Target(display, edge), length, begin + at)
        place = placement.dock(work, edge, *size, target.align, target.along)
        got = (place.y if vertical else place.x) - begin
        clamped = min(max(at, 0), room)
        near = [a for a, there in named.items() if abs(there - clamped) <= 16]
        assert (target.align in near) if near else target.align is Align.FREE
        assert got == (named[target.align] if near else clamped)


def test_place_along_an_edge_means_the_same_at_another_size():
    target = placement.settle(Target(MAIN, Edge.RIGHT), 542, (1032 - 542) / 4)
    assert target.along == pytest.approx(0.25, abs=0.001)
    for display, length in ((MAIN, 455), (LEFT, 542), (ABOVE, 300)):
        place = placement.dock(display.work, Edge.RIGHT, 64, length, target.align, target.along)
        assert place.y - display.work.y == pytest.approx((display.work.height - length) / 4, abs=1)
    small = Rect(0, 0, 800, 400)
    assert placement.dock(small, Edge.RIGHT, 64, 542, Align.FREE, 0.9).y == 0  # no room at all: its top is in view


@pytest.mark.parametrize("room", [0, placement.MARGIN])  # what a strip that fills its edge leaves
def test_strip_without_room_to_slide_keeps_its_place(room):
    tight = Display("tight", Rect(0, 0, 800, 542 + room), Rect(0, 0, 800, 542 + room))
    for begin in (-100, 0, 100):
        assert placement.settle(Target(tight, Edge.LEFT), 542, begin).align is Align.MIDDLE
        for before in (Target(tight, Edge.LEFT, Align.END), Target(tight, Edge.LEFT, Align.FREE, 0.3)):
            assert placement.settle(before, 542, begin) == before


@pytest.mark.parametrize(
    ("edge", "away"), [(Edge.LEFT, (1, 0)), (Edge.RIGHT, (-1, 0)), (Edge.TOP, (0, 1)), (Edge.BOTTOM, (0, -1))]
)
def test_pulling_a_strip_off_its_edge(edge, away):
    dx, dy = away
    assert placement.pulled_away(edge, 48 * dx, 48 * dy)
    assert not placement.pulled_away(edge, 47 * dx, 47 * dy)
    assert not placement.pulled_away(edge, -500 * dx, -500 * dy)  # against the edge
    assert not placement.pulled_away(edge, 500 * dy, 500 * dx)  # along it


@pytest.mark.parametrize("display", ALL)
def test_docking_to_corners(display):
    work = display.work
    upright = [placement.dock(work, Edge.RIGHT, 64, 542, a) for a in NAMED]
    assert [r.y - work.y for r in upright] == [0, (work.height - 542) // 2, work.height - 542]
    assert {r.right for r in upright} == {work.right}
    flat = [placement.dock(work, Edge.BOTTOM, 730, 64, a) for a in NAMED]
    assert [r.x - work.x for r in flat] == [0, (work.width - 730) // 2, work.width - 730]
    assert {r.bottom for r in flat} == {work.bottom}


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
@pytest.mark.parametrize("align", Align)
def test_flyout_covers_neither_toolbar_nor_strip(display, edge, offset, size, align):
    vertical = placement.is_vertical(edge)
    strip = placement.dock(display.work, edge, *((64, 542) if vertical else (730, 64)), align)
    toolbar = placement.place_toolbar(strip, *((32, 84) if vertical else (84, 32)), display.work, vertical)
    gadget = Rect(strip.x + 6, strip.y + offset, 52, 60) if vertical else Rect(strip.x + offset, strip.y + 6, 60, 52)
    r = placement.place_flyout(gadget, *size, toolbar, display.work, vertical)
    assert not r.overlaps(toolbar)
    assert not r.overlaps(strip)
    assert r.x >= display.work.x
    assert r.y >= display.work.y
    assert r.right <= display.work.right
    assert r.bottom <= display.work.bottom
