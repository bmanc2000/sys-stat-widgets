"""Making, filling, naming and deleting groups, without a window."""

import pytest

from winfo import groups
from winfo.config import MAX_STRIPS, USUAL_GADGETS, Align, Design, Edge, GadgetId, Layer, StripConfig, Theme

CPU, MEMORY, GPU = GadgetId.CPU, GadgetId.MEMORY, GadgetId.GPU
CLOCK, CALENDAR = GadgetId.CLOCK, GadgetId.CALENDAR
SPEED = StripConfig(name="Speed", order=(CPU, MEMORY, GPU), hidden=(GPU,))
TIME = StripConfig(name="Time", order=(CLOCK, CALENDAR))
TWO = (SPEED, TIME)


def shown(strips):
    return [s.shown for s in strips]


def test_names():
    strips = (StripConfig(), StripConfig(name=" Two\nlines "), StripConfig(name="  "))
    assert [groups.title(strips, i) for i in range(3)] == ["Group 1", "Two lines", "Group 3"]
    assert groups.label(strips, 0) == "Group 1"
    assert groups.label(strips[:1], 0) == ""  # alone, as in 0.1.0
    assert groups.label((TIME,), 0) == "Time"
    assert all(groups.gadget_name(g) for g in GadgetId)


def test_next_design_goes_round_all_of_them():
    for back in (False, True):
        seen, design = [], Design.SLIVER
        for _ in Design:
            design = groups.next_design(design, back)
            seen.append(design)
        assert sorted(seen) == sorted(Design)
        assert design is Design.SLIVER
    assert groups.next_design(Design.SLIVER) is Design.DIALS
    assert groups.next_design(Design.DIALS, back=True) is Design.SLIVER


def test_what_is_listed_for_a_group():
    off = [g for g in GadgetId if g not in (CPU, MEMORY, GPU, CLOCK, CALENDAR)]
    assert groups.listed(TWO, 0) == [(CPU, True), (MEMORY, True), (GPU, False), *((g, False) for g in off)]
    assert groups.listed(TWO, 1, USUAL_GADGETS)[:3] == [(CLOCK, True), (CALENDAR, True), (GPU, False)]
    assert groups.elsewhere(TWO, 0) == [CLOCK, CALENDAR]
    assert groups.owner(TWO, GPU) is None


def test_filling_a_group_takes_gadgets_from_the_others():
    strips = groups.fill(TWO, 1, [(CALENDAR, True), (GPU, True), (CLOCK, False), (GadgetId.DRIVES, False)])
    assert strips[1] == StripConfig(name="Time", order=(CALENDAR, GPU, CLOCK), hidden=(CLOCK,))
    assert strips[0] == StripConfig(name="Speed", order=(CPU, MEMORY))


def test_moving_a_gadget():
    strips = groups.move_here(TWO, 1, CPU)
    assert shown(strips) == [(MEMORY,), (CLOCK, CALENDAR, CPU)]
    strips = groups.move_here(strips, 0, GPU)  # one that was off there comes back at the end
    assert strips[0].order == (MEMORY, GPU)
    assert strips[0].hidden == ()


def test_adding():
    first = StripConfig(name="Group 2", design=Design.DIALS, edge=Edge.FLOAT, opacity=0.3, visible=False)
    new = groups.add((first,))[1]
    assert (new.name, new.design, new.opacity, new.edge) == ("Group 3", Design.DIALS, 0.3, Edge.RIGHT)
    assert (new.order, new.visible) == ((), True)
    strips = (first,)
    for _ in range(20):
        strips = groups.add(strips)
    assert len(strips) == MAX_STRIPS
    assert len({s.name for s in strips}) == MAX_STRIPS


def test_deleting_and_undoing():
    assert groups.delete((TIME,), 0) == (TIME,)
    left = groups.delete(TWO, 0)
    assert left == (TIME,)
    assert groups.restore(left, 0, SPEED) == TWO
    moved = groups.move_here(left, 0, CPU)
    assert shown(groups.restore(moved, 0, SPEED)) == [(MEMORY,), (CLOCK, CALENDAR, CPU)]
    assert groups.restore((TIME,) * MAX_STRIPS, 0, SPEED) == (TIME,) * MAX_STRIPS


def test_first_groups():
    performance, time = groups.first_groups(claude=False)
    assert [performance.name, time.name] == ["Performance", "Time"]
    assert performance.shown == (CPU, MEMORY, GPU, GadgetId.DRIVES, GadgetId.NETWORK)
    assert time.shown == (CLOCK, CALENDAR)
    assert {(s.design, s.edge, s.align) for s in (performance, time)} == {(Design.PANELS, Edge.RIGHT, Align.START)}


def test_claude_has_a_group_where_it_is_used(monkeypatch):
    assert set(groups.CLAUDE) == {g for g in GadgetId if g not in (*groups.PERFORMANCE, *groups.TIME)}
    monkeypatch.setattr(groups, "CLAUDE", (GadgetId.NETWORK,))  # stands for one, whichever part of winfo is built
    monkeypatch.setattr(groups, "PERFORMANCE", (CPU,))
    assert [s.name for s in groups.first_groups(claude=True)] == ["Performance", "Time", "Claude"]
    spread = groups.arranged((StripConfig(),), claude=True, spread=True)
    places = [(s.edge, s.align) for s in spread]
    assert places == [(Edge.LEFT, Align.START), (Edge.RIGHT, Align.START), (Edge.RIGHT, Align.END)]


def test_arranging_keeps_the_look_and_what_was_turned_off():
    look = {"design": Design.DIALS, "theme": Theme.LIGHT, "opacity": 0.3, "blur": False, "display": "LG"}
    look |= {"second_hand": True, "graph_minutes": 5, "layer": Layer.RESERVE}
    old = StripConfig(edge=Edge.FLOAT, x=5, hidden=(GPU, CLOCK), visible=False, **look)
    performance, time = groups.arranged((old,), claude=False)
    for strip in (performance, time):
        assert {name: getattr(strip, name) for name in look} == look
        assert strip.edge is Edge.RIGHT
        assert strip.visible
    assert (performance.hidden, time.hidden) == ((GPU,), (CLOCK,))
    (only,) = groups.arranged((StripConfig(hidden=(CLOCK, CALENDAR)),), claude=False)
    assert only.name == "Performance"  # no group without anything in it
    nothing = (StripConfig(hidden=USUAL_GADGETS),)
    assert groups.arranged(nothing, claude=False) == nothing


@pytest.mark.parametrize(
    ("after", "expected"),
    [
        (TWO, [0, 1]),
        ((TIME,), [1]),
        ((SPEED,), [0]),
        ((TIME, SPEED), [1, 0]),
        ((SPEED, TIME, StripConfig()), [0, 1, None]),
        ((StripConfig(name="Speed", edge=Edge.TOP), TIME), [0, 1]),
        ((StripConfig(name="Other", edge=Edge.TOP), TIME), [0, 1]),
        ((StripConfig(name="Time", edge=Edge.TOP),), [1]),
    ],
)
def test_groups_are_recognized_after_a_change(after, expected):
    assert groups.match(TWO, after) == expected
    assert groups.match((), after) == [None] * len(after)
