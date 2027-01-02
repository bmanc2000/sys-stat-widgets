"""Several groups beside each other, their toolbars, and the space they reserve together."""

from dataclasses import replace

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtTest import QTest

from sys_stat_widgets import placement
from sys_stat_widgets.config import Align, Design, Edge, GadgetId, Layer, StripConfig
from sys_stat_widgets.groups import design_name, next_design
from sys_stat_widgets.placement import Display, Rect
from sys_stat_widgets.service import CalendarService
from sys_stat_widgets.ui import places as places_module
from sys_stat_widgets.ui import toolbar
from sys_stat_widgets.ui.controller import StripController
from sys_stat_widgets.ui.glass import Backing
from sys_stat_widgets.ui.places import Places
from sys_stat_widgets.win32.appbar import AppBars
from tests.test_appbar import DISPLAYS, PretendWindows
from tests.test_sliver import make_view
from tests.test_ui import MAIN, NO_OUTLOOK, SECOND, hover, picture

CPU, MEMORY, NETWORK, CLOCK = GadgetId.CPU, GadgetId.MEMORY, GadgetId.NETWORK, GadgetId.CLOCK
SPEED = StripConfig(name="Speed", edge=Edge.RIGHT, align=Align.START, order=(CPU, MEMORY))
NET = StripConfig(name="Net", edge=Edge.RIGHT, align=Align.START, order=(NETWORK,))
TIME = StripConfig(name="Time", edge=Edge.RIGHT, align=Align.END, order=(CLOCK,))
GAP = 6


class Room:
    """Controllers that share their places, as in the app."""

    def __init__(self, windows, note):
        self.displays = [MAIN, SECOND]
        self.windows = windows
        self.bars = AppBars(note, windows)
        self.places = Places(lambda: tuple(self.displays), self.bars)
        self.calendar = CalendarService(lambda _url: True, lambda: NO_OUTLOOK, lambda: None)
        self.controllers = []
        self.saved = []

    def start(self, *configs):
        with self.places.held():
            for number, config in enumerate(configs):
                c = StripController(self.calendar, places=self.places)
                c.set_group(number, config.name)
                c.config_changed.connect(lambda strip, n=number: self.saved.append((n, strip)))
                c.set_config(config)
                c.show_view(make_view())
                self.controllers.append(c)
        for c in self.controllers:
            c.set_visible(True)
        return [c.strip for c in self.controllers]

    def close(self):
        for c in self.controllers:
            c.close()


@pytest.fixture
def windows():
    return PretendWindows()


@pytest.fixture
def note(tmp_path):
    return tmp_path / "reserved-space.txt"


@pytest.fixture
def room(qtbot, windows, note, monkeypatch):
    handles = {}  # Qt's offscreen windows have none
    monkeypatch.setattr(Backing, "handle", lambda self: handles.setdefault(id(self), 100 + len(handles)))
    monkeypatch.setattr(Backing, "follow", lambda _self: None)
    r = Room(windows, note)
    yield r
    r.close()


def rect(widget):
    g = widget.geometry()
    return Rect(g.x(), g.y(), g.width(), g.height())


def assert_apart(strips):
    rects = [rect(s) for s in strips if s.isVisible()]
    assert not [1 for i, a in enumerate(rects) for b in rects[i + 1 :] if a.overlaps(b)]


# --- beside each other ------------------------------------------------------------------------


def test_groups_stack_and_make_room_for_one_that_grows(room):
    speed, net, time = room.start(SPEED, NET, TIME)
    assert speed.y() == 0
    assert net.y() == speed.height() + GAP
    assert time.y() + time.height() == 860
    before = [rect(s) for s in (speed, net, time)]
    room.controllers[0].set_config(replace(SPEED, order=(CPU, MEMORY, GadgetId.DRIVES)))
    assert net.y() == speed.height() + GAP > before[1].y
    assert rect(time) == before[2]  # it was not in the way
    room.controllers[0].set_config(SPEED)
    assert [rect(s) for s in (speed, net, time)] == before


def test_hidden_group_leaves_its_place_to_the_others(room):
    speed, net = room.start(SPEED, NET)
    room.controllers[0].show_as(wanted=False, covered=False)
    assert net.y() == 0
    room.controllers[0].show_as(wanted=True, covered=True)  # by a full-screen app: it comes back to its place
    assert not speed.isVisible()
    assert net.y() == speed.height() + GAP
    room.controllers[0].show_as(wanted=True, covered=False)
    assert speed.isVisible()
    room.controllers[0].close()
    assert net.y() == 0


def test_groups_that_do_not_fit_shrink_together(room):
    room.displays = [Display("low", Rect(0, 0, 800, 400), Rect(0, 0, 800, 400), True)]
    every = replace(SPEED, order=(CPU, MEMORY, GadgetId.DRIVES, NETWORK))
    big, time = room.start(every, replace(TIME, order=(CLOCK, GadgetId.CALENDAR, GadgetId.GPU)))
    assert big.scale == time.scale < 1
    assert time.left_out
    assert big.left_out == ()
    assert_apart([big, time])


def test_dragging_onto_a_group_lands_beside_it_as_the_outline_says(room):
    speed, net = room.start(SPEED, replace(NET, edge=Edge.LEFT))
    there = rect(speed)
    net.press(QPointF(net.pos() + QPoint(30, 30)))
    net.drag(QPointF(1590, 130))  # onto the other one
    outline = rect(net.guide)
    assert outline == Rect(1536, there.height + GAP, net.width(), net.height())
    net.release(QPointF(1590, 130))
    assert rect(net) == outline
    assert rect(speed) == there
    ((number, config),) = room.saved
    assert (number, config.edge) == (1, Edge.RIGHT)


def test_group_without_gadgets_shows_nothing(room):
    speed, net = room.start(replace(SPEED, order=()), NET)
    assert (speed.width(), speed.height(), speed.layout_.panes) == (1, 1, ())
    assert net.y() == 0


def test_group_at_a_display_of_its_own_disturbs_no_one(room):
    speed, net = room.start(SPEED, replace(NET, display="second"))
    assert speed.y() == net.y() == 0
    assert net.x() == 2800 - 64


# --- the toolbar ------------------------------------------------------------------------------


def test_toolbar_says_which_group_it_is(room):
    room.start(SPEED, StripConfig(name="A name that is too long", edge=Edge.TOP, order=(CLOCK,)))
    first, second = (c.toolbar for c in room.controllers)
    assert (first.width(), second.height()) == (32, 32)
    assert first.height() < second.width()
    for c in room.controllers:
        c.show_toolbar()
        image = picture(c.toolbar)
        assert len({image.pixel(x, y) for x in range(image.width()) for y in range(image.height())}) > 20
    hover(first, QPoint(16, 12))
    assert first.toolTip() == "Drag to move Speed"
    first.set_name("")
    assert first.height() == 4 * 26 + 6


CORNERS = [(edge, align) for edge in Edge for align in (Align.START, Align.MIDDLE, Align.END)]


@pytest.mark.parametrize(("edge", "align"), CORNERS)
def test_design_button_stays_under_the_pointer(room, edge, align):
    room.start(replace(SPEED, edge=edge, align=align, x=1500, y=700), TIME)
    c = room.controllers[0]
    c.show_toolbar()
    bar = c.toolbar
    button = bar.button_rect(toolbar.DESIGN).center().toPoint()
    hover(bar, button)
    place, size, seen = bar.pos(), bar.size(), []
    for _ in range(2 * len(Design)):
        before = c.config.design
        assert bar.toolTip() == f"Design: {design_name(before)}. Click for {design_name(next_design(before))}"
        QTest.mouseClick(bar, Qt.MouseButton.LeftButton, pos=button)
        assert (bar.pos(), bar.size(), bar.isVisible()) == (place, size, True)
        assert bar.button_rect(toolbar.DESIGN).contains(QPointF(button))
        assert MAIN.work.union(rect(bar)) == MAIN.work
        if edge is not Edge.FLOAT:  # which may lie over others
            assert_apart([x.strip for x in room.controllers])
        seen.append(c.config.design)
    assert seen == [*list(Design)[1:], Design.SLIVER] * 2
    assert [(n, s.design) for n, s in room.saved] == [(0, d) for d in seen]
    assert room.controllers[1].config == TIME  # no other group
    QTest.mouseClick(bar, Qt.MouseButton.LeftButton, pos=button)
    bar.left.emit()
    normal = c._toolbar_rect(c.strip.display())
    assert (bar.x(), bar.y()) == (normal.x, normal.y)
    assert not rect(bar).overlaps(rect(c.strip))


@pytest.mark.parametrize("edge", [Edge.LEFT, Edge.RIGHT, Edge.TOP, Edge.BOTTOM])
@pytest.mark.parametrize("group", [0, 1, 2])
def test_cycling_the_designs_of_one_group_in_a_stack_of_three(room, edge, group):
    configs = [replace(c, edge=edge, align=Align.START) for c in (SPEED, NET, TIME)]
    strips = room.start(*configs)
    before = [rect(s) for s in strips]
    thickness = [s.width() if placement.is_vertical(edge) else s.height() for s in strips]
    c = room.controllers[group]
    c.show_toolbar()
    button = c.toolbar.button_rect(toolbar.DESIGN).center().toPoint()
    for design in [*list(Design)[1:], Design.SLIVER]:
        QTest.mouseClick(c.toolbar, Qt.MouseButton.LeftButton, pos=button)
        assert [x.config.design for x in room.controllers] == [
            design if n == group else Design.SLIVER for n in range(3)
        ]
        assert_apart(strips)
        along = [(s.y() if placement.is_vertical(edge) else s.x()) for s in strips]
        assert along == sorted(along)  # they keep their order
        assert all(MAIN.work.union(rect(s)) == MAIN.work for s in strips)
        assert not any(s.left_out for s in strips)
        for n, s in enumerate(strips):
            if n != group:
                assert (s.width() if placement.is_vertical(edge) else s.height()) == thickness[n]
    assert [rect(s) for s in strips] == before


def test_going_back_one_design(room):
    room.start(SPEED)
    c = room.controllers[0]
    c.show_toolbar()
    button = c.toolbar.button_rect(toolbar.DESIGN).center().toPoint()
    last = list(Design)[-1]
    QTest.mouseClick(c.toolbar, Qt.MouseButton.RightButton, pos=button)
    assert c.config.design is last
    QTest.mouseClick(c.toolbar, Qt.MouseButton.LeftButton, pos=button)
    shift = Qt.KeyboardModifier.ShiftModifier
    QTest.mouseClick(c.toolbar, Qt.MouseButton.LeftButton, shift, button)
    assert c.config.design is last


# --- reserved space ---------------------------------------------------------------------------

SHARED = [replace(c, layer=Layer.RESERVE) for c in (SPEED, NET, TIME)]
SHARED[1] = replace(SHARED[1], design=Design.PANELS)


def reserved(windows):
    """How much of the right edge other windows have to leave free."""
    return 1600 - windows.work(DISPLAYS[0]).right


def test_one_reservation_as_thick_as_the_thickest(room, windows):
    strips = room.start(*SHARED)
    assert len(windows.bars) == 1
    assert reserved(windows) == 136
    assert {s.x() + s.width() for s in strips} == {1600}
    assert_apart(strips)
    room.controllers[1].set_config(NET)  # on top: it no longer counts, nor does its width
    assert (len(windows.bars), reserved(windows)) == (1, 64)
    assert strips[1].x() + strips[1].width() == 1600


@pytest.mark.parametrize("way", ["hide", "move", "close", "float"])
@pytest.mark.parametrize("which", [0, 1, 2])
def test_reservation_outlives_any_of_the_groups(room, windows, way, which):
    strips = room.start(*SHARED)
    controller = room.controllers[which]
    if way == "hide":
        controller.set_visible(False)
    elif way == "move":
        controller.set_config(replace(SHARED[which], display="second"))
    elif way == "float":
        controller.set_config(replace(SHARED[which], edge=Edge.FLOAT, layer=Layer.TOP, x=300))
    else:
        controller.close()
    here = {hwnd for hwnd, (_, area) in windows.bars.items() if area.left < 1600}
    assert len(here) == 1
    assert here < {s.backing.handle() for i, s in enumerate(strips) if i != which}
    assert reserved(windows) == (64 if which == 1 else 136)
    assert len(windows.bars) == (2 if way == "move" else 1)
    for c in room.controllers:
        c.close()
    assert windows.bars == {}


def test_space_is_given_back_after_a_crash(room, windows, note):
    room.start(*SHARED, replace(SPEED, edge=Edge.LEFT, layer=Layer.RESERVE, order=(CLOCK,)))
    assert len(windows.bars) == 2
    after = AppBars(note, windows)
    after.recover()
    assert windows.bars == {}
    assert not note.exists()


def test_quick_design_changes_move_other_windows_once(room, windows, qtbot):
    room.start(*SHARED[:1])
    c = room.controllers[0]
    c.show_toolbar()
    button = c.toolbar.button_rect(toolbar.DESIGN).center().toPoint()
    room.places._space_timer.setInterval(60)
    assert places_module.SPACE_AFTER_MS >= 500
    sent = len(windows.sent)
    for _ in range(2):
        QTest.mouseClick(c.toolbar, Qt.MouseButton.LeftButton, pos=button)
        c.show_view(make_view())
    assert c.strip.width() == 136
    assert (reserved(windows), len(windows.sent)) == (64, sent)
    qtbot.waitUntil(lambda: reserved(windows) == 136)
    assert c.strip.x() == 1600 - 136


def test_every_strip_reports_that_explorer_started_but_space_is_reserved_once(room, windows, qtbot):
    strips = room.start(*SHARED)
    windows.bars.clear()  # Explorer forgot
    for _ in strips:
        room.places.explorer_started()
    qtbot.waitUntil(lambda: len(windows.bars) == 1)
    assert reserved(windows) == 136


# --- by the arrow keys in the map of the settings ---------------------------------------------


def steer(room, number, way):
    """Press a key, and take over what it changes."""
    changes = room.places.steer(room.controllers[number].strip, way)
    with room.places.held():
        for n, config in changes.items():
            room.controllers[n].set_config(config)
    return changes


def test_keys_go_through_a_stack_and_then_round_the_corner(room):
    a, b, c = room.start(SPEED, NET, replace(TIME, align=Align.START))
    top = rect(a)
    assert set(steer(room, 2, Edge.TOP)) <= {0, 1, 2}
    assert rect(a) == top
    assert a.y() < c.y() < b.y()
    steer(room, 2, Edge.TOP)
    assert c.y() == 0 < a.y() < b.y()
    assert c.config.edge is Edge.RIGHT
    steer(room, 2, Edge.TOP)
    assert c.config.edge is Edge.TOP
    assert_apart([a, b, c])


def test_key_across_takes_a_group_from_where_it_is(room):
    _, net = room.start(SPEED, NET)
    before = net.y()
    steer(room, 1, Edge.LEFT)
    assert net.config.edge is Edge.LEFT
    assert abs(net.y() - before) <= 16
    assert steer(room, 0, Edge.RIGHT)[0].display  # to the next display


def test_keys_move_a_hidden_group_by_its_settings(room):
    _, net = room.start(SPEED, NET)
    room.controllers[1].show_as(wanted=False, covered=False)
    assert set(steer(room, 1, Edge.BOTTOM)) == {1}
    assert (net.config.align, net.config.along) == (Align.FREE, 0.05)
    steer(room, 1, Edge.TOP)
    steer(room, 1, Edge.TOP)
    assert net.config.edge is Edge.TOP


def test_hidden_group_is_not_in_the_way_of_the_keys(room):
    speed, _, time = room.start(SPEED, NET, replace(TIME, align=Align.START))
    room.controllers[1].show_as(wanted=False, covered=False)
    changes = steer(room, 2, Edge.TOP)
    assert time.y() == 0 < speed.y()
    assert 1 not in changes
