"""Groups that are like any other window, the menu of a group, and turning one that floats."""

import os
from dataclasses import replace

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt

from sys_stat_widgets.config import Design, Edge, GadgetId, Layer, StripConfig, Theme
from sys_stat_widgets.placement import Display, Rect
from sys_stat_widgets.ui import glass as ui_glass
from sys_stat_widgets.ui import group_menu, toolbar
from sys_stat_widgets.ui.frosted import high_contrast_look, look_of
from sys_stat_widgets.win32 import messages, zorder
from sys_stat_widgets.win32.messages import Event
from tests import test_app, test_glass
from tests.test_ui import Desk, hover, picture

app, three, layers = test_app.app, test_app.three, test_glass.layers
LEFT, RIGHT = Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton
FLOATING = {"edge": Edge.FLOAT, "x": 300, "y": 100}


@pytest.fixture(autouse=True)
def front(monkeypatch):
    """What was made the active window. No test does that on this PC."""
    made = []
    monkeypatch.setattr(ui_glass.zorder, "is_active", lambda _hwnd: False)
    monkeypatch.setattr(ui_glass.zorder, "make_active", made.append)
    return made


@pytest.fixture
def desk(qtbot):
    d = Desk()
    yield d
    d.controller.close()


def extras(desk):
    return desk.controller.toolbar.isVisible(), desk.controller.flyout.isVisible()


# --- like any other window --------------------------------------------------------------------


@pytest.mark.parametrize("place", [FLOATING, {"edge": Edge.LEFT}, {"edge": Edge.TOP}])
def test_normal_window(desk, qtbot, front, place):
    desk.start(layer=Layer.NORMAL, **place)
    assert not desk.strip.backing.on_top
    hover(desk.strip, desk.middle(GadgetId.CALENDAR))
    assert extras(desk) == (True, True)
    assert front == []
    qtbot.mouseClick(desk.strip, LEFT, pos=desk.middle(GadgetId.CALENDAR))
    assert len(front) == 1
    assert len(desk.opened) == 1  # a click does what it always does
    assert extras(desk) == (True, True)


def test_group_that_is_always_on_top_is_not_made_active(desk, qtbot, front):
    for layer in (Layer.TOP, Layer.RESERVE):
        desk.start(layer=layer)
        qtbot.mouseClick(desk.strip, LEFT, pos=desk.middle(GadgetId.CPU))
    assert front == []


def test_normal_groups_at_one_edge_come_forward_one_by_one(three, qtbot, layers, front):
    config = three.settings.config
    strips = tuple(replace(s, edge=Edge.RIGHT, layer=Layer.NORMAL) for s in config.strips)
    three.settings.save(replace(config, strips=strips))
    for controller in three.controllers:
        layers.clear()
        front.clear()
        controller.strip.come_forward()
        assert (layers, front) == (["front"], [5])


@pytest.mark.parametrize(
    ("edge", "expected"),
    [(Edge.FLOAT, [Layer.NORMAL, Layer.TOP]), (Edge.LEFT, [Layer.NORMAL, Layer.RESERVE, Layer.TOP])],
)
def test_layers_that_the_toolbar_offers(desk, edge, expected):
    desk.start(edge=edge)
    for layer in expected:
        desk.controller.toolbar.clicked.emit(toolbar.LAYER)
        assert desk.saved[-1].layer is layer


def test_tray_puts_normal_groups_on_top_too(three):
    config = three.settings.config
    kinds = (Layer.NORMAL, Layer.NORMAL, Layer.TOP)
    strips = tuple(replace(s, layer=k) for s, k in zip(config.strips, kinds, strict=True))
    three.settings.save(replace(config, strips=strips))
    three.tray.sync()
    assert not three.tray.on_top_action.isChecked()
    three.tray.on_top_action.trigger()
    assert {s.layer for s in three.settings.config.strips} == {Layer.TOP}
    three.tray.sync()
    three.tray.on_top_action.trigger()
    assert {s.layer for s in three.settings.config.strips} == {Layer.NORMAL}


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
    desk.start(layer=Layer.TOP, **FLOATING)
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


def test_every_drag_brings_the_group_forward(desk, front):
    for layer, made in ((Layer.NORMAL, 1), (Layer.TOP, 0)):
        desk.start(layer=layer, **FLOATING)
        front.clear()
        desk.strip.press(QPointF(400, 50))  # by the toolbar's grip, so there was no click on the strip
        desk.strip.drag(QPointF(402, 50))
        assert front == []  # not yet a drag
        for x in (450, 500):
            desk.strip.drag(QPointF(x, 90))
        assert len(front) == made
        desk.strip.cancel_drag()


def test_ordinary_window_is_left_to_windows(qtbot, layers, monkeypatch):
    forward = []
    monkeypatch.setattr(ui_glass.zorder, "bring_forward", forward.append)
    window = ui_glass.GlassWindow("test", ordinary=True)
    qtbot.addWidget(window)
    window.set_appearance(window.theme, 1, True, on_top=False)
    window.show()
    assert forward == layers == []


def test_alt_f4_does_not_close_a_strip(desk, monkeypatch, qtbot):
    assert test_glass.read(0x0112, 0xF060) is Event.CLOSE
    assert test_glass.read(0x0112, 0xF020) is None  # minimize
    monkeypatch.setattr(messages, "read_event", lambda _m: Event.CLOSE)
    desk.start(layer=Layer.NORMAL)
    assert desk.strip.nativeEvent(b"", 0) == (True, 0)
    window = ui_glass.GlassWindow("test", ordinary=True)
    qtbot.addWidget(window)
    assert window.nativeEvent(b"", 0) == (False, 0)


# --- Windows' side ----------------------------------------------------------------------------

OURS, TOOLBAR, THEIRS, DESKTOP = 1, 2, 3, 4


class PretendUser32:
    def __init__(self):
        self.active = THEIRS
        self.calls = []

    def IsWindow(self, hwnd):
        return hwnd in (OURS, TOOLBAR, THEIRS, DESKTOP)

    def SetWindowPos(self, hwnd, after, *_):
        self.calls.append((hwnd, after))
        return True

    def GetForegroundWindow(self):
        return self.active

    def SetForegroundWindow(self, hwnd):
        self.active = hwnd
        return True

    def GetWindowThreadProcessId(self, hwnd, process):
        process.value = os.getpid() if hwnd in (OURS, TOOLBAR) else 1
        return 1


@pytest.fixture
def user32(monkeypatch):
    pretended = PretendUser32()
    monkeypatch.setattr(zorder, "_load", lambda: pretended)
    return pretended


# Taken before the tests replace them.
is_active, make_active = zorder.is_active, zorder.make_active


def test_window_that_is_clicked_becomes_active(user32, monkeypatch):
    monkeypatch.setattr(zorder, "is_active", is_active)
    assert zorder.elsewhere()
    assert not is_active(OURS)
    assert zorder.bring_forward(OURS)
    assert user32.calls == [(OURS, -1), (OURS, -2)]  # above all normal windows, but not kept there
    assert make_active(OURS)
    assert is_active(OURS)
    for active, left in ((TOOLBAR, False), (None, False), (OURS, False), (THEIRS, True), (DESKTOP, True)):
        user32.active = active
        assert zorder.elsewhere() is left
    user32.active = None
    assert not is_active(0)
    assert not make_active(0)


def test_window_above_is_never_one_that_is_kept_on_top(user32):
    styles = {THEIRS: 0x80, TOOLBAR: 0x88}
    user32.GetWindowLongW = lambda hwnd, _index: styles[hwnd]
    for above, found in ((THEIRS, THEIRS), (TOOLBAR, 0), (None, 0)):
        user32.GetWindow = lambda _hwnd, _which, above=above: above
        assert zorder.window_above(OURS) == found
    assert zorder.window_above(0) == zorder.window_above(99) == 0


def test_the_real_windows_can_be_asked():
    assert zorder.window_above(0) == zorder.window_above(0xFFFFFFF0) == 0
    assert not is_active(0)
    assert not make_active(0xFFFFFFF0)
    assert zorder.elsewhere() in (True, False)
    assert not zorder.bring_forward(0)
    assert not zorder.bring_forward(0xFFFFFFF0)


# --- the menu of a group ----------------------------------------------------------------------


@pytest.fixture
def menu(desk, qtbot):
    """Opens the menu by a right-click on the group."""

    def opened():
        qtbot.mouseClick(desk.strip, RIGHT, pos=desk.middle(GadgetId.CPU))
        return desk.controller._menu

    return opened


def choose(choices, value):
    next(a for a in choices.actions() if a.data() == value).trigger()


@pytest.mark.parametrize("layer", Layer)
def test_right_click_brings_the_group_forward_and_opens_its_menu(desk, menu, front, layer):
    desk.start(layer=layer)
    hover(desk.strip, desk.middle(GadgetId.CPU))
    found = menu()
    assert found.isVisible()
    assert front  # also one that is on top: a click elsewhere closes the menu only then
    assert desk.strip.backing.on_top == (layer is not Layer.NORMAL)
    assert extras(desk) == (False, False)
    assert desk.opened == []
    assert [a.text() for a in found.actions() if a.text()] == ["Layer", "Design", "Settings", "Hide"]
    assert [a.data() for a in found.layers.actions()] == [Layer.TOP, Layer.NORMAL, Layer.RESERVE]
    assert [a.data() for m in (found.layers, found.designs) for a in m.actions() if a.isChecked()] == [
        layer,
        Design.SLIVER,
    ]
    for window in (found, found.layers, found.designs):
        assert window.windowFlags() & Qt.WindowType.WindowStaysOnTopHint


def test_menu_changes_layer_and_design(desk, menu):
    desk.start(**FLOATING)
    found = menu()
    assert Layer.RESERVE not in [a.data() for a in found.layers.actions()]
    choose(found.layers, Layer.NORMAL)
    found.close()
    assert desk.saved[-1].layer is Layer.NORMAL
    assert not found.isVisible()
    found = menu()
    assert [a.data() for a in found.layers.actions() if a.isChecked()] == [Layer.NORMAL]
    choose(found.designs, Design.PANELS)
    assert (desk.saved[-1].design, desk.saved[-1].layer) == (Design.PANELS, Layer.NORMAL)
    assert desk.strip.config == desk.saved[-1]


def test_menu_closes_when_the_group_hides_or_the_user_goes_on(desk, menu, qtbot, monkeypatch):
    user = {"elsewhere": False}
    monkeypatch.setattr(group_menu.zorder, "elsewhere", lambda: user["elsewhere"])
    desk.start()
    found = menu()
    desk.controller.set_visible(False)
    assert not found.isVisible()
    desk.controller.set_visible(True)
    menu()  # at once after the last one
    qtbot.wait(200)
    assert found.isVisible()
    user["elsewhere"] = True
    qtbot.waitUntil(lambda: not found.isVisible(), timeout=2000)


def test_right_button_opens_nothing_during_a_drag_or_when_it_is_released_elsewhere(desk, qtbot):
    desk.start()
    qtbot.mousePress(desk.strip, RIGHT, pos=QPoint(20, 20))
    qtbot.mouseRelease(desk.strip, RIGHT, pos=QPoint(-50, 20))
    qtbot.mousePress(desk.strip, LEFT, pos=QPoint(20, 20))
    qtbot.mouseClick(desk.strip, RIGHT, pos=QPoint(20, 20))
    assert desk.controller._menu is None


def test_menu_hides_only_its_group_and_opens_its_settings(three):
    second = three.controllers[1]
    second.strip.menu_requested.emit(QPoint(10, 10))
    second._menu.hide_group.trigger()
    assert [s.visible for s in three.settings.config.strips] == [True, False, True]
    assert [s.isVisible() for s in (c.strip for c in three.controllers)] == [True, False, True]
    three.tray.groups_menu.actions()[1].trigger()
    assert second.strip.isVisible()
    second.strip.menu_requested.emit(QPoint(10, 10))
    second._menu.settings.trigger()
    assert three.settings_window.groups.group == 1


@pytest.mark.parametrize("contrast", [False, True])
def test_menu_can_be_read_in_every_theme(desk, monkeypatch, contrast):
    monkeypatch.setattr(group_menu.native, "high_contrast", lambda: contrast)
    found = group_menu.GroupMenu()
    for theme in Theme:
        found.open(StripConfig(theme=theme), QPoint(5, 5))
        look = high_contrast_look() if contrast else look_of(theme)
        assert look.ink.name() != look.tint.name()
        assert abs(look.ink.lightnessF() - look.tint.lightnessF()) > 0.5
        assert not found.grab().isNull()
    found.close()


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
