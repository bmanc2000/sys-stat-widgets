"""Groups behind other windows, groups that are like any other window, and turning one that floats."""

import os
from dataclasses import replace

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt

from sys_stat_widgets.config import Config, Design, Edge, GadgetId, Layer, StripConfig
from sys_stat_widgets.month import Month
from sys_stat_widgets.placement import Display, Rect
from sys_stat_widgets.ui import glass as ui_glass
from sys_stat_widgets.ui import toolbar
from sys_stat_widgets.win32 import messages, zorder
from sys_stat_widgets.win32.messages import Event
from tests import test_app, test_glass
from tests.test_ui import Desk, hover, picture, shown_title, spot_at, wheel

app, three, layers = test_app.app, test_app.three, test_glass.layers
LEFT = Qt.MouseButton.LeftButton
FLOATING = {"edge": Edge.FLOAT, "x": 300, "y": 100}


class PretendFront:
    """Stands in for ``zorder.Front``, so that no test makes a window active."""

    made = 0
    gone = False  # the user went on to another program

    def __init__(self, _hwnd):
        PretendFront.made += 1

    def left(self):
        return PretendFront.gone


@pytest.fixture(autouse=True)
def front(monkeypatch):
    monkeypatch.setattr(PretendFront, "made", 0)
    monkeypatch.setattr(PretendFront, "gone", False)
    monkeypatch.setattr(ui_glass.zorder, "Front", PretendFront)
    return PretendFront


@pytest.fixture
def desk(qtbot):
    d = Desk()
    d.strip._front_timer.setInterval(10)
    yield d
    d.controller.close()


def extras(desk):
    return desk.controller.toolbar.isVisible(), desk.controller.flyout.isVisible()


# --- behind other windows ---------------------------------------------------------------------


def test_pointing_at_a_group_that_is_behind_does_nothing(desk):
    desk.start(layer=Layer.BEHIND, design=Design.PANELS)
    hover(desk.strip, spot_at(desk.strip, 1))
    wheel(desk.strip, desk.middle(GadgetId.CALENDAR), -120)
    assert extras(desk) == (False, False)
    assert not desk.strip.browsing.hovered
    assert desk.strip.browsing.month is None
    assert desk.strip.cursor().shape() == Qt.CursorShape.ArrowCursor


def test_first_click_only_raises_and_shows_what_is_under_the_pointer(desk, qtbot, front):
    desk.start(layer=Layer.BEHIND)
    assert desk.strip.backing.on_top is False
    at = desk.middle(GadgetId.CALENDAR)
    qtbot.mousePress(desk.strip, LEFT, pos=at)
    assert front.made == 1
    assert desk.strip.backing.on_top is None
    assert extras(desk) == (False, False)  # it could be the beginning of a drag
    qtbot.mouseRelease(desk.strip, LEFT, pos=at)
    assert desk.opened == []
    assert extras(desk) == (True, True)
    assert desk.controller.flyout.month == Month(2026, 12)
    qtbot.mouseClick(desk.strip, LEFT, pos=at)
    assert len(desk.opened) == 1


def test_double_click_on_a_group_that_is_behind_only_raises_it_too(desk, qtbot):
    desk.start(layer=Layer.BEHIND, design=Design.PANELS)
    at, before = spot_at(desk.strip, 1), shown_title(desk.strip)
    qtbot.mouseClick(desk.strip, LEFT, pos=at)
    qtbot.mouseDClick(desk.strip, LEFT, pos=at)
    qtbot.mouseRelease(desk.strip, LEFT, pos=at)
    assert shown_title(desk.strip) == before
    qtbot.mouseClick(desk.strip, LEFT, pos=at)
    assert shown_title(desk.strip) != before


@pytest.mark.parametrize("button", [Qt.MouseButton.RightButton, Qt.MouseButton.MiddleButton])
def test_other_buttons_do_not_raise(desk, qtbot, front, button):
    desk.start(layer=Layer.BEHIND)
    qtbot.mouseClick(desk.strip, button, pos=desk.middle(GadgetId.CPU))
    assert front.made == 0
    assert desk.strip.behind
    assert extras(desk) == (False, False)


def test_group_goes_back_when_the_user_goes_on_to_another_window(desk, qtbot, front):
    desk.start(layer=Layer.BEHIND)
    qtbot.mouseClick(desk.strip, LEFT, pos=desk.middle(GadgetId.CPU))
    qtbot.wait(50)
    assert extras(desk) == (True, True)
    front.gone = True
    qtbot.waitUntil(lambda: desk.strip.behind, timeout=1000)
    assert extras(desk) == (False, False)
    assert desk.strip.backing.on_top is False
    assert not desk.strip._front_timer.isActive()  # nothing to look for
    hover(desk.strip, desk.middle(GadgetId.CPU))
    assert extras(desk) == (False, False)
    front.gone = False
    qtbot.mouseClick(desk.strip, LEFT, pos=desk.middle(GadgetId.CPU))
    assert extras(desk) == (True, True)


def test_dragging_a_group_that_is_behind(desk, qtbot, front):
    desk.start(layer=Layer.BEHIND)
    qtbot.mousePress(desk.strip, LEFT, pos=QPoint(30, 30))
    hover(desk.strip, QPoint(-600, 40), LEFT)
    front.gone = True  # such as by Alt+Tab
    qtbot.wait(50)
    assert desk.strip.dragging
    assert not desk.strip.behind  # not in the middle of it
    qtbot.mouseRelease(desk.strip, LEFT, pos=QPoint(30, 30))
    assert desk.saved[-1].edge is Edge.FLOAT
    assert desk.saved[-1].layer is Layer.BEHIND
    assert desk.opened == []
    qtbot.waitUntil(lambda: desk.strip.behind, timeout=1000)


def test_layer_is_changed_from_the_toolbar_of_a_raised_group(desk, qtbot):
    desk.start(layer=Layer.BEHIND, **FLOATING)
    qtbot.mouseClick(desk.strip, LEFT, pos=desk.middle(GadgetId.CPU))
    bar = desk.controller.toolbar
    bar.clicked.emit(toolbar.DESIGN)
    assert not desk.strip.behind  # only another layer ends it
    bar.clicked.emit(toolbar.LAYER)
    assert desk.saved[-1].layer is Layer.TOP
    assert desk.strip.backing.on_top
    assert not desk.strip._front_timer.isActive()
    bar.clicked_back.emit(toolbar.LAYER)
    assert desk.saved[-1].layer is Layer.BEHIND
    assert desk.strip.behind
    assert bar.isVisible()  # until the pointer leaves it
    desk.strip.press(QPointF(bar.pos()))  # by the toolbar's grip
    desk.strip.drag(QPointF(700, 300))
    assert not desk.strip.behind


def test_group_that_was_hidden_comes_back_behind(desk, qtbot):
    desk.start(layer=Layer.BEHIND)
    qtbot.mouseClick(desk.strip, LEFT, pos=desk.middle(GadgetId.CPU))
    desk.controller.set_visible(False)
    assert not desk.strip._front_timer.isActive()
    desk.controller.set_visible(True)
    assert desk.strip.behind
    assert desk.strip.backing.on_top is False


def test_raising_one_group_sends_another_back(three, qtbot):
    config = three.settings.config
    three.settings.save(replace(config, strips=tuple(replace(s, layer=Layer.BEHIND) for s in config.strips)))
    first, second, third = (c.strip for c in three.controllers)
    first.come_forward()
    assert [s.behind for s in (first, second, third)] == [False, True, True]
    third.come_forward()
    assert [s.behind for s in (first, second, third)] == [True, True, False]


def test_pointer_on_a_group_that_is_behind_shows_that_someone_is_there(app):
    app.settings.change(Config(strips=(StripConfig(layer=Layer.BEHIND),)))
    app.set_shown(True)
    app.controller.strip.noticed(Event.LOCKED)
    assert app.presence.away
    app.controller.strip.passed_over.emit()
    assert not app.presence.away


# --- like any other window --------------------------------------------------------------------


def test_normal_window(desk, qtbot, front):
    desk.start(layer=Layer.NORMAL, **FLOATING)
    assert desk.strip.backing.on_top is None
    hover(desk.strip, desk.middle(GadgetId.CALENDAR))
    assert extras(desk) == (True, True)
    assert front.made == 0
    qtbot.mouseClick(desk.strip, LEFT, pos=desk.middle(GadgetId.CALENDAR))
    assert front.made == 1
    assert len(desk.opened) == 1  # a click does what it always does
    front.gone = True
    qtbot.wait(50)
    assert desk.strip.backing.on_top is None  # nothing sends it to the back
    assert extras(desk) == (True, True)


def test_group_that_is_always_on_top_is_not_made_active(desk, qtbot, front):
    for layer in (Layer.TOP, Layer.RESERVE):
        desk.start(layer=layer)
        qtbot.mouseClick(desk.strip, LEFT, pos=desk.middle(GadgetId.CPU))
    assert front.made == 0


def test_normal_counts_as_on_top_at_an_edge_and_is_remembered(desk):
    desk.start(layer=Layer.NORMAL)
    assert desk.strip.backing.on_top
    desk.drag(QPoint(30, 30), QPoint(700, 300))
    desk.strip.release(QPointF(700, 300))
    assert desk.strip.backing.on_top is None


@pytest.mark.parametrize(
    ("edge", "expected"),
    [(Edge.FLOAT, [Layer.NORMAL, Layer.BEHIND, Layer.TOP]), (Edge.LEFT, [Layer.BEHIND, Layer.RESERVE, Layer.TOP])],
)
def test_layers_that_the_toolbar_offers(desk, edge, expected):
    desk.start(edge=edge)
    for layer in expected:
        desk.controller.toolbar.clicked.emit(toolbar.LAYER)
        assert desk.saved[-1].layer is layer


def test_tray_puts_normal_groups_on_top_too(three):
    config = three.settings.config
    kinds = (Layer.NORMAL, Layer.BEHIND, Layer.TOP)
    strips = tuple(replace(s, edge=Edge.FLOAT, layer=k) for s, k in zip(config.strips, kinds, strict=True))
    three.settings.save(replace(config, strips=strips))
    three.tray.sync()
    assert not three.tray.on_top_action.isChecked()
    three.tray.on_top_action.trigger()
    assert {s.layer for s in three.settings.config.strips} == {Layer.TOP}
    three.tray.sync()
    three.tray.on_top_action.trigger()
    assert {s.layer for s in three.settings.config.strips} == {Layer.BEHIND}


def test_window_is_put_forward_when_it_is_no_longer_kept_behind_or_on_top(desk, layers, monkeypatch):
    forward = []
    monkeypatch.setattr(ui_glass.zorder, "bring_forward", forward.append)
    desk.start(layer=Layer.BEHIND, **FLOATING)
    assert (layers[-1], forward) == (False, [])
    desk.strip.come_forward()
    assert forward == [5]
    desk.strip.go_back()
    assert layers[-1] is False
    desk.start(layer=Layer.NORMAL, **FLOATING)
    desk.strip.follow()
    assert forward == [5, 5]


@pytest.fixture
def stack(layers, monkeypatch):
    """What Windows is asked about the place of a group with handle 5, which is beneath window 9."""
    asked = []
    monkeypatch.setattr(ui_glass.zorder, "bring_forward", lambda hwnd: asked.append(("front", hwnd)))
    monkeypatch.setattr(ui_glass.zorder, "place_below", lambda hwnd, other: asked.append((hwnd, "beneath", other)))
    monkeypatch.setattr(ui_glass.zorder, "window_above", lambda _hwnd: 9)
    return asked


def test_normal_group_that_was_covered_comes_back_where_it_was(desk, stack):
    desk.start(layer=Layer.NORMAL, **FLOATING)
    assert stack == [("front", 5)]  # it is new
    for _ in range(2):
        stack.clear()
        desk.controller.show_as(wanted=True, covered=True)  # by a full-screen app
        assert not desk.strip.isVisible()
        desk.controller.show_as(wanted=True, covered=False)
        assert desk.strip.isVisible()
        assert stack == [(5, "beneath", 9)]
    stack.clear()
    desk.strip.rise()
    assert stack == [("front", 5)]


def test_only_a_normal_group_has_a_place_to_keep(desk, stack):
    for layer in (Layer.TOP, Layer.BEHIND):
        desk.start(layer=layer, **FLOATING)
        desk.controller.show_as(wanted=True, covered=True)
        desk.controller.show_as(wanted=True, covered=False)
        desk.strip.rise()
    assert stack == []


def test_layer_chosen_while_a_group_is_covered_puts_it_forward(desk, stack):
    desk.start(layer=Layer.TOP, **FLOATING)
    desk.controller.show_as(wanted=True, covered=True)
    desk.controller.set_config(replace(desk.strip.config, layer=Layer.NORMAL))
    desk.controller.show_as(wanted=True, covered=False)
    assert stack == [("front", 5)]


def test_only_the_user_raises_normal_groups(three, monkeypatch):
    config = three.settings.config
    normal = {"edge": Edge.FLOAT, "layer": Layer.NORMAL}
    three.settings.save(replace(config, strips=tuple(replace(s, **normal) for s in config.strips)))
    raised = []
    monkeypatch.setattr(ui_glass.Backing, "rise", lambda backing: raised.append(backing))
    three._full_screen_beside = lambda _hwnd: zorder.FullScreen("Game", 9, (0, 0, 800, 800), 0)
    three._look_for_full_screen()
    assert not any(c.strip.isVisible() for c in three.controllers)
    three._full_screen_beside = lambda _hwnd: None
    three._look_for_full_screen()
    assert all(c.strip.isVisible() for c in three.controllers)
    three.controllers[0].strip.noticed(Event.LOCKED)
    three.controllers[0].strip.noticed(Event.UNLOCKED)
    three._update()
    assert raised == []
    three.tray.show_action.trigger()  # hides
    assert raised == []
    three.tray.show_action.trigger()
    assert raised == [c.strip.backing for c in three.controllers]
    raised.clear()
    three.tray.sync()
    for _ in range(2):  # hides it, and shows it again
        three.tray.groups_menu.actions()[1].trigger()
    assert raised == [three.controllers[1].strip.backing]


@pytest.mark.parametrize("event", [Event.LOCKED, Event.SLEEP, Event.DISPLAY_OFF])
def test_raised_group_goes_back_when_nobody_can_see_it(three, event):
    config = three.settings.config
    three.settings.save(replace(config, strips=tuple(replace(s, layer=Layer.BEHIND) for s in config.strips)))
    raised = three.controllers[1].strip
    raised.come_forward()
    assert raised._front_timer.isActive()
    three.controllers[0].strip.noticed(event)
    assert raised.behind
    assert raised.backing.on_top is False
    assert not raised._front_timer.isActive()


def test_every_drag_brings_the_group_forward(desk, front):
    for layer, made in ((Layer.NORMAL, 1), (Layer.BEHIND, 1), (Layer.TOP, 0)):
        desk.start(layer=layer, **FLOATING)
        front.made = 0
        desk.strip.press(QPointF(400, 50))  # by the toolbar's grip, so there was no click on the strip
        assert front.made == 0
        desk.strip.drag(QPointF(402, 50))
        assert front.made == 0  # not yet a drag
        for x in (450, 500):
            desk.strip.drag(QPointF(x, 90))
        assert front.made == made
        desk.strip.cancel_drag()


def test_ordinary_window_is_left_to_windows(qtbot, layers, monkeypatch):
    forward = []
    monkeypatch.setattr(ui_glass.zorder, "bring_forward", forward.append)
    window = ui_glass.GlassWindow("test", ordinary=True)
    qtbot.addWidget(window)
    window.set_appearance(window.theme, 1, True, on_top=None)
    window.show()
    assert forward == layers == []


def test_alt_f4_does_not_close_a_strip(desk, monkeypatch, qtbot):
    assert test_glass.read(0x0112, 0xF060) is Event.CLOSE
    assert test_glass.read(0x0112, 0xF020) is None  # minimize
    monkeypatch.setattr(messages, "read_event", lambda _m: Event.CLOSE)
    desk.start(layer=Layer.BEHIND)
    assert desk.strip.nativeEvent(b"", 0) == (True, 0)
    window = ui_glass.GlassWindow("test", ordinary=True)
    qtbot.addWidget(window)
    assert window.nativeEvent(b"", 0) == (False, 0)


# --- Windows' side ----------------------------------------------------------------------------

OURS, TOOLBAR, THEIRS, DESKTOP = 1, 2, 3, 4


class PretendUser32:
    def __init__(self):
        self.active, self.under_pointer, self.keys = THEIRS, OURS, 0
        self.allows = True
        self.calls = []

    def IsWindow(self, hwnd):
        return hwnd in (OURS, TOOLBAR, THEIRS, DESKTOP)

    def SetWindowPos(self, hwnd, after, *_):
        self.calls.append((hwnd, after))
        return True

    def GetForegroundWindow(self):
        return self.active

    def SetForegroundWindow(self, hwnd):
        if self.allows:
            self.active = hwnd
        return self.allows

    def GetWindowThreadProcessId(self, hwnd, process):
        process.value = os.getpid() if hwnd in (OURS, TOOLBAR) else 1
        return 1

    def GetAsyncKeyState(self, _button):
        state, self.keys = self.keys, self.keys & 0x8000
        return state

    def GetCursorPos(self, _point):
        return True

    def WindowFromPoint(self, _point):
        return self.under_pointer


@pytest.fixture
def user32(monkeypatch):
    pretended = PretendUser32()
    monkeypatch.setattr(zorder, "_load", lambda: pretended)
    return pretended


# Taken before the tests replace it.
Front = zorder.Front


def test_front_window_is_raised_and_active_until_another_is(user32):
    front = Front(OURS)
    assert user32.calls == [(OURS, -1), (OURS, -2)]  # above all normal windows, but not kept there
    assert user32.active == OURS
    assert not front.left()
    for active, left in ((TOOLBAR, False), (None, False), (OURS, False), (THEIRS, True), (DESKTOP, True)):
        user32.active = active
        assert front.left() is left
    user32.active = OURS
    user32.calls.clear()
    Front(OURS)
    assert user32.calls == []  # it is in front already


@pytest.mark.parametrize("keys", [0x8000, 0x1, -0x8000])  # held now, or pressed and released since
def test_click_on_the_window_that_stayed_active_counts_when_windows_refused(user32, keys):
    user32.allows = False
    user32.keys = keys  # the click on the strip itself
    front = Front(OURS)
    assert not front.left()
    user32.under_pointer = THEIRS
    user32.keys = 0
    assert not front.left()  # pointing is not clicking
    user32.keys = keys
    assert front.left()
    user32.keys = 0
    user32.active = DESKTOP
    assert front.left()


def test_window_that_stayed_active_counts_after_one_of_ours_was(user32):
    user32.allows = False
    front = Front(OURS)
    assert not front.left()
    user32.active = TOOLBAR  # such as the settings window
    assert not front.left()
    user32.active = THEIRS
    assert front.left()


def test_no_window_is_never_left(user32):
    for hwnd in (0, THEIRS):
        front = Front(hwnd)
        assert not front.left()
    assert user32.calls == []


def test_window_above_is_never_one_that_is_kept_on_top(user32):
    styles = {THEIRS: 0x80, TOOLBAR: 0x88}
    user32.GetWindowLongW = lambda hwnd, _index: styles[hwnd]
    for above, found in ((THEIRS, THEIRS), (TOOLBAR, 0), (None, 0)):
        user32.GetWindow = lambda _hwnd, _which, above=above: above
        assert zorder.window_above(OURS) == found
    assert zorder.window_above(0) == zorder.window_above(99) == 0


def test_the_real_windows_can_be_asked():
    assert zorder.window_above(0) == zorder.window_above(0xFFFFFFF0) == 0
    front = Front(0)
    assert not front.left()
    assert front._clicked_elsewhere() in (True, False)
    assert not zorder.bring_forward(0)
    assert not zorder.bring_forward(0xFFFFFFF0)


# --- upright or flat --------------------------------------------------------------------------


@pytest.mark.parametrize("design", Design)
def test_floating_group_is_turned_from_the_toolbar(desk, design):
    hidden = tuple(GadgetId)[2:]
    desk.start(design=design, hidden=hidden, display="second", edge=Edge.FLOAT, x=1100, y=700)
    desk.controller.show_toolbar()
    bar = desk.controller.toolbar
    upright, at = desk.strip.geometry(), bar.geometry()
    bar.clicked.emit(toolbar.TURN)
    assert desk.saved[-1].flat
    flat = desk.strip.geometry()
    assert flat.width() > flat.height()
    assert Rect(1600, 0, 1200, 800).union(Rect(*flat.getRect())) == Rect(1600, 0, 1200, 800)
    assert bar.geometry() == at  # the button stays under the pointer
    assert "flat. Click for upright" in bar._tips[toolbar.TURN]
    picture(desk.strip)
    bar.left.emit()
    assert bar.width() > bar.height()
    assert not bar.geometry().intersects(flat)
    bar.clicked.emit(toolbar.TURN)
    assert not desk.saved[-1].flat
    assert desk.strip.geometry() == upright


def test_turning_is_offered_only_while_floating(desk):
    bar = desk.controller.toolbar
    for edge in Edge:
        desk.start(edge=edge)
        assert (toolbar.TURN in bar._buttons) == (edge is Edge.FLOAT)
    assert bar._buttons == (toolbar.GRIP, toolbar.DESIGN, toolbar.TURN, toolbar.LAYER, toolbar.SETTINGS)
    picture(bar)


@pytest.mark.parametrize("edge", [Edge.LEFT, Edge.RIGHT, Edge.TOP, Edge.BOTTOM])
@pytest.mark.parametrize("flat", [False, True])
def test_group_pulled_off_an_edge_lands_as_the_outline_shows(desk, edge, flat):
    desk.start(edge=edge, flat=flat)
    turns = desk.strip.vertical == flat
    pointer = QPoint(800, 300)
    desk.drag(QPoint(30, 40), pointer)
    guide = desk.strip.guide
    assert guide.isVisible() == turns
    outline = guide.geometry() if turns else desk.strip.geometry()
    desk.strip.release(QPointF(pointer))
    assert not guide.isVisible()
    assert (desk.saved[-1].edge, desk.saved[-1].flat) == (Edge.FLOAT, flat)
    assert desk.strip.geometry() == outline
    assert outline.contains(pointer)
    assert desk.strip.vertical != flat


def test_flat_group_docks_as_the_edge_says_and_remembers(desk):
    desk.start(flat=True, **FLOATING)
    assert not desk.strip.vertical
    pointer = QPoint(5, 400)
    desk.drag(QPoint(30, 30), pointer)
    outline = desk.strip.guide.geometry()
    assert outline.height() > outline.width()
    desk.strip.release(QPointF(pointer))
    assert desk.strip.geometry() == outline
    assert desk.strip.vertical
    assert (desk.saved[-1].edge, desk.saved[-1].flat) == (Edge.LEFT, True)


def test_flat_group_too_long_for_its_display_shrinks(desk):
    desk.displays = [Display("small", Rect(0, 0, 600, 800), Rect(0, 0, 600, 800), True)]
    desk.start(flat=True, **FLOATING)
    assert desk.strip.scale < 1
    assert desk.strip.geometry().right() < 600


def test_undocking_in_the_settings_keeps_away_from_the_edge_when_it_turns(desk):
    desk.start(edge=Edge.BOTTOM)
    _, _, y = desk.controller.float_place()
    assert y + 542 == 860 - 24
    desk.start(edge=Edge.RIGHT, flat=True)
    _, x, _ = desk.controller.float_place()
    assert x + 730 == 1600 - 24
