import itertools
import random
from dataclasses import replace

import pytest

from sys_stat_widgets import placement
from sys_stat_widgets.config import Align, Edge
from sys_stat_widgets.placement import Display, Group, Placed, Rect, Target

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


# --- several groups ---------------------------------------------------------------------------

EDGES = (Edge.LEFT, Edge.RIGHT, Edge.TOP, Edge.BOTTOM)
START, MIDDLE, END, FREE = Align.START, Align.MIDDLE, Align.END, Align.FREE
SCALED = Display("scaled", Rect(-1707, -300, 1707, 960), Rect(-1707, -300, 1707, 912), pixels=1.5)
GAP = placement.GROUP_GAP


@pytest.mark.parametrize(("y", "above"), [(100, False), (460, False), (1067, False), (1068, True), (1800, True)])
def test_flyout_on_the_roomier_side_does_not_change_sides_with_its_height(y, above):
    work = Rect(0, 0, 3840, 2200)
    strip = Rect(30, y, 700, 64)  # as much room above as below at 1068
    toolbar = placement.place_toolbar(strip, 200, 30, work, False)
    for height in (300, 900):
        r = placement.place_flyout(strip, 700, height, toolbar, work, False, strip=strip)
        assert (r.bottom <= strip.y) == above
        assert not r.overlaps(strip)


def test_flyout_keeps_the_gap_it_was_given():
    work = Rect(0, 0, 1600, 860)
    strip = Rect(1536, 0, 64, 542)
    gadget = Rect(1536, 450, 64, 80)
    toolbar = placement.place_toolbar(strip, 30, 200, work, True)
    gap = placement.flyout_gap(gadget, 700, 200, toolbar, work, True)
    small = placement.place_flyout(gadget, 700, 200, toolbar, work, True, gap=gap)
    large = placement.place_flyout(gadget, 700, 800, toolbar, work, True, gap=gap)
    assert (small.x, small.right) == (large.x, large.right)
    assert large.bottom <= work.bottom


def group(edge, length, align=START, along=0.5, thick=64, count=1):
    """With gadgets that are all equally long."""

    def size(n):
        return (thick, length * n / count) if placement.is_vertical(edge) else (length * n / count, thick)

    return Group(edge, align, along, count, size)


def arrange(display, *groups):
    return placement.arrange(groups, dict.fromkeys(Edge, display.work))


def spans(display, placed, edge):
    """Beginning and end of each along its edge."""
    if placement.is_vertical(edge):
        return [(p.rect.y - display.work.y, p.rect.bottom - display.work.y) for p in placed]
    return [(p.rect.x - display.work.x, p.rect.right - display.work.x) for p in placed]


def assert_apart(display, placed):
    rects = [p.rect for p in placed if p.count]
    for i, a in enumerate(rects):
        assert a.x >= display.work.x
        assert a.y >= display.work.y
        assert a.right <= display.work.right
        assert a.bottom <= display.work.bottom
        grown = Rect(a.x - GAP, a.y - GAP, a.width + 2 * GAP, a.height + 2 * GAP)
        assert not any(grown.overlaps(b) for b in rects[i + 1 :])


@pytest.mark.parametrize("display", (*ALL, SCALED))
@pytest.mark.parametrize("edge", EDGES)
@pytest.mark.parametrize("align", [START, MIDDLE, END, FREE])
def test_group_that_is_alone_is_where_it_was_before_there_were_groups(display, edge, align):
    size = (64, 542) if placement.is_vertical(edge) else (542, 64)
    (placed,) = arrange(display, group(edge, 542, align, 0.3))
    assert placed == Placed(placement.dock(display.work, edge, *size, align, 0.3), 1, 1)


@pytest.mark.parametrize("display", (*ALL, SCALED))
@pytest.mark.parametrize("edge", EDGES)
def test_groups_at_the_same_place_lie_one_after_another(display, edge):
    placed = arrange(display, *(group(edge, n) for n in (300, 200, 100)))
    assert spans(display, placed, edge) == [(0, 300), (306, 506), (512, 612)]
    whole = display.work.height if placement.is_vertical(edge) else display.work.width
    placed = arrange(display, *(group(edge, n, END) for n in (300, 200, 100)))
    assert spans(display, placed, edge)[-1] == (whole - 100, whole)
    assert_apart(display, placed)


@pytest.mark.parametrize("edge", EDGES)
def test_neighbours_give_way_as_little_as_possible_and_go_back(edge):
    def around(length):
        others = group(edge, 200, START), group(edge, 200, FREE, 0.5), group(edge, 200, END)
        return arrange(MAIN, others[0], group(edge, length, FREE, 0.3), *others[1:])

    whole = 1032 if placement.is_vertical(edge) else 1920
    before = spans(MAIN, around(100), edge)
    middle = (whole - 200) // 2
    assert (before[0], before[2], before[3]) == ((0, 200), (middle, middle + 200), (whole - 200, whole))
    grown = around(whole - 600 - 3 * GAP)  # exactly what is free
    assert_apart(MAIN, grown)
    assert [p.scale < 1 for p in grown] == [True] * 4  # all alike: some room is always left
    longer = around(middle - 200 - 2 * GAP + 20)
    assert spans(MAIN, longer, edge)[0] == (0, 200)  # those that are not in the way stay
    assert spans(MAIN, longer, edge)[3] == (whole - 200, whole)
    assert_apart(MAIN, longer)
    assert spans(MAIN, around(100), edge) == before


def test_growing_does_not_change_the_order():
    for length in range(40, 700, 10):
        placed = arrange(MAIN, group(Edge.LEFT, 100, FREE, 0.4), group(Edge.LEFT, length, END), group(Edge.LEFT, 90))
        a, b, c = spans(MAIN, placed, Edge.LEFT)
        assert c[1] + GAP <= a[0] < a[1] + GAP <= b[0]


def test_what_touches_shares_the_way():
    assert placement.spread([(100, 50), (110, 50)], 0, 1000) == [77, 133]
    assert placement.spread([(0, 50), (10, 50)], 0, 1000) == [0, 56]
    assert placement.spread([(950, 50), (960, 40)], 0, 1000) == [904, 960]
    assert placement.spread([(10, 50), (500, 50)], 0, 1000) == [10, 500]
    assert placement.spread([], 0, 10) == []


@pytest.mark.parametrize("display", [MAIN, SCALED])
@pytest.mark.parametrize(("upright", "at"), [(Edge.LEFT, START), (Edge.RIGHT, END)])
@pytest.mark.parametrize(("flat", "corner"), [(Edge.TOP, START), (Edge.BOTTOM, END)])
def test_corner_shared_by_an_upright_and_a_flat_group(display, upright, at, flat, corner):
    alone = arrange(display, group(upright, 300, corner, thick=104))[0]
    both = arrange(display, group(flat, 400, at), group(upright, 300, corner, thick=104))
    assert both[1] == alone  # the upright one stays
    distance = both[0].rect.x - alone.rect.right if upright is Edge.LEFT else alone.rect.x - both[0].rect.right
    assert distance == GAP
    away = arrange(display, group(flat, 400, at), group(upright, 300, MIDDLE, thick=104))
    assert away[0] == arrange(display, group(flat, 400, at))[0]  # nothing is in the way there


@pytest.mark.parametrize("edge", EDGES)
def test_groups_shrink_together_and_then_leave_gadgets_out(edge):
    whole = 1032 if placement.is_vertical(edge) else 1920
    room = whole - placement.MARGIN - GAP
    placed = arrange(MAIN, group(edge, room * 0.75, count=5), group(edge, room * 0.5, count=5))
    assert [(p.count, round(p.scale, 3)) for p in placed] == [(5, 0.8), (5, 0.8)]
    placed = arrange(MAIN, group(edge, room * 0.75, count=5), group(edge, room * 0.75, count=5))
    assert [p.count for p in placed] == [5, 3]  # from the end of the last one
    assert all(p.scale >= 0.75 for p in placed)
    assert_apart(MAIN, placed)
    placed = arrange(MAIN, *(group(edge, room, count=1) for _ in range(3)))
    assert [p.count for p in placed] == [1, 0, 0]  # not even one gadget of each
    assert_apart(MAIN, placed)


def test_group_without_gadgets_takes_no_place():
    empty = Group(Edge.LEFT, START, 0.5, 0, lambda _n: (1, 1))
    placed = arrange(MAIN, empty, group(Edge.LEFT, 300))
    assert placed[0].count == 0
    assert spans(MAIN, placed[1:], Edge.LEFT) == [(0, 300)]


def test_groups_never_cover_each_other():
    chance = random.Random(7)
    for _ in range(3000):
        w = Rect(
            chance.randint(-3000, 3000),
            chance.randint(-2000, 2000),
            chance.randint(600, 2560),
            chance.randint(400, 1440),
        )
        display = Display("any", w, w)
        places = [
            (chance.choice(EDGES), chance.choice(list(Align)), chance.random(), chance.randint(1, 7))
            for _ in range(chance.randint(2, 8))
        ]
        placed = arrange(
            display,
            *(
                group(edge, count * chance.randint(40, 110), align, along, chance.choice((64, 104, 136)), count)
                for edge, align, along, count in places
            ),
        )
        if sum(p.count > 0 for p in placed) > 1:
            assert_apart(display, placed)


def test_what_an_edge_offers_beside_reserved_space():
    work = Rect(100, 0, 1500, 860)
    assert placement.edge_area(work, Rect(100, 50, 64, 810), Edge.LEFT) == Rect(100, 50, 1500, 810)
    assert placement.edge_area(work, Rect(1500, 0, 64, 860), Edge.RIGHT) == Rect(100, 0, 1464, 860)
    assert placement.edge_area(work, Rect(200, 10, 900, 64), Edge.TOP) == Rect(200, 10, 900, 850)
    assert placement.edge_area(work, Rect(100, 700, 1500, 64), Edge.BOTTOM) == Rect(100, 0, 1500, 764)


# --- dropping one beside others ---------------------------------------------------------------


def drop(display, edge, length, begin, *others, thick=64):
    """Where a group of this length goes, and all of them then."""
    own = group(edge, length, MIDDLE, thick=thick)
    areas = dict.fromkeys(Edge, display.work)
    vertical = placement.is_vertical(edge)
    first = display.work.y if vertical else display.work.x
    target = placement.land([own, *others], areas, 0, Target(display, edge), first + begin)
    assert (target.display, target.edge) == (display, edge)
    placed = arrange(display, group(edge, length, target.align, target.along, thick), *others)
    return target, placed


@pytest.mark.parametrize("display", (*ALL, SCALED))
@pytest.mark.parametrize("edge", EDGES)
def test_dropped_group_lands_at_the_nearest_free_place(display, edge):
    there = group(edge, 200, FREE, 0.45)
    (before,) = spans(display, arrange(display, there), edge)
    for begin in range(0, 700, 9):
        target, placed = drop(display, edge, 150, begin, there)
        own, other = spans(display, placed, edge)
        assert other == before  # it stays
        assert_apart(display, placed)
        plain = placement.settle(
            Target(display, edge), 150, begin + (display.work.y if placement.is_vertical(edge) else display.work.x)
        )
        if own[1] + GAP != before[0] and own[0] - GAP != before[1]:
            assert target == plain  # nothing near: as if it were alone
        ways = [abs(p - begin) for p in (before[0] - GAP - 150, before[1] + GAP)]
        if min(ways) <= 16:
            assert own[0] in (before[0] - GAP - 150, before[1] + GAP)  # exactly beside it


def test_dropped_where_no_place_is_large_enough_the_others_give_way():
    others = group(Edge.LEFT, 400), group(Edge.LEFT, 300, END)
    _, placed = drop(MAIN, Edge.LEFT, 290, 420, *others)  # 320 are free, without the gaps
    assert spans(MAIN, placed, Edge.LEFT)[1:] == [(0, 400), (732, 1032)]
    _, placed = drop(MAIN, Edge.LEFT, 230, 420, group(Edge.LEFT, 400, FREE, 0.2), others[1])
    assert_apart(MAIN, placed)
    assert [p.scale for p in placed] == [1, 1, 1]


@pytest.mark.parametrize(("flat", "begin"), [(Edge.TOP, 3), (Edge.BOTTOM, 700)])
def test_upright_group_dropped_onto_a_flat_one_in_a_corner(flat, begin):
    there = group(flat, 500, END)
    (before,) = arrange(MAIN, there)
    _, placed = drop(MAIN, Edge.RIGHT, 300, begin, there)
    assert placed[1] == before
    own = placed[0].rect
    assert (own.y == before.rect.bottom + GAP) if flat is Edge.TOP else (own.bottom == before.rect.y - GAP)
    _, placed = drop(MAIN, Edge.LEFT, 300, begin, there)
    assert placed[0].rect.y in (0, 1032 - 300, begin)  # that corner is free


def test_flat_group_dropped_into_a_taken_corner_ends_before_it():
    _, placed = drop(MAIN, Edge.TOP, 400, 1510, group(Edge.RIGHT, 300, START, thick=136))
    assert placed[0].rect.right == 1920 - 136 - GAP


# --- by the arrow keys ------------------------------------------------------------------------


def keys(edge):
    """The one to the beginning of an edge, and the one to its end."""
    return (Edge.TOP, Edge.BOTTOM) if placement.is_vertical(edge) else (Edge.LEFT, Edge.RIGHT)


def press(display, groups, moved, way):
    """The groups after a key, or ``None`` at the end of the edge."""
    changes = placement.slide(groups, dict.fromkeys(Edge, display.work), moved, way)
    if changes is None:
        return None
    return [replace(g, align=changes[i][0], along=changes[i][1]) if i in changes else g for i, g in enumerate(groups)]


def order(display, groups):
    found = spans(display, arrange(display, *groups), groups[0].edge)
    return "".join("ABC"[i] for i in sorted(range(len(groups)), key=lambda i: found[i]))


@pytest.mark.parametrize("edge", EDGES)
def test_keys_change_places_in_a_stack_that_shares_one_place(edge):
    display = Display("one", Rect(0, 0, 2000, 2000), Rect(0, 0, 2000, 2000), True)
    back, on = keys(edge)
    stack = [group(edge, n) for n in (300, 200, 250)]
    before = spans(display, arrange(display, *stack), edge)
    once = press(display, stack, 2, back)
    assert order(display, once) == "ACB"
    assert spans(display, arrange(display, *once), edge)[0] == before[0]
    twice = press(display, once, 2, back)
    assert order(display, twice) == "CAB"
    assert press(display, twice, 2, back) is None
    down = press(display, stack, 0, on)
    assert order(display, down) == "BAC"
    assert spans(display, arrange(display, *down), edge)[2] == before[2]
    assert order(display, press(display, down, 0, on)) == "BCA"
    (slid,) = [spans(display, arrange(display, *press(display, stack, 2, on)), edge)[2]]
    assert slid[0] - before[2][0] == round(0.05 * (2000 - 250))


@pytest.mark.parametrize("edge", EDGES)
@pytest.mark.parametrize("lengths", [(300, 200), (300, 200, 250), (1000, 992), (700, 600, 690), (870, 870, 870)])
@pytest.mark.parametrize("align", [START, MIDDLE, END])
def test_every_key_moves_a_group_until_the_end_of_its_edge(edge, lengths, align):
    display = Display("one", Rect(0, 0, 2000, 2000), Rect(0, 0, 2000, 2000), True)
    for moved, (number, way) in itertools.product(range(len(lengths)), enumerate(keys(edge))):
        groups = [group(edge, n, align) for n in lengths]
        for _ in range(30):
            before = spans(display, arrange(display, *groups), edge)
            after = press(display, groups, moved, way)
            if after is None:
                break
            now = spans(display, arrange(display, *after), edge)
            assert (now[moved][0] - before[moved][0]) * (1 if number else -1) >= 1
            assert sum(a != b for i, (a, b) in enumerate(zip(now, before, strict=True)) if i != moved) <= 1
            groups = after
        else:
            pytest.fail("it never came to the end")
        assert order(display, groups)[-number] == "ABC"[moved]
        # The order holds when one gets another size, as after a restart.
        smaller = [replace(g, size=group(edge, n / 2).size) for g, n in zip(groups, lengths, strict=True)]
        assert order(display, smaller) == order(display, groups)


def test_flat_group_goes_round_the_corner_from_beside_an_upright_one():
    display = Display("one", Rect(0, 0, 2000, 1000), Rect(0, 0, 2000, 1000), True)
    upright, flat = group(Edge.LEFT, 400), group(Edge.TOP, 500)
    assert press(display, [upright, flat], 1, Edge.LEFT) is None
    moved = press(display, [upright, flat], 1, Edge.RIGHT)
    assert spans(display, arrange(display, *moved), Edge.TOP)[1][0] == 64 + GAP + 75
