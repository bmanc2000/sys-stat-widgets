"""The strip, its toolbar and flyout, on Qt's offscreen platform."""

import dataclasses
from datetime import date, datetime

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QImage, QMouseEvent, QWheelEvent
from PySide6.QtWidgets import QApplication

from sys_stat_widgets.calendars import MailApp, Outlooks
from sys_stat_widgets.config import Align, Design, Edge, GadgetId, Layer, StripConfig, Theme
from sys_stat_widgets.month import Month
from sys_stat_widgets.placement import Display, Rect
from sys_stat_widgets.service import CalendarService
from sys_stat_widgets.ui import toolbar
from sys_stat_widgets.ui.controller import StripController
from sys_stat_widgets.ui.designs.base import Browsing
from sys_stat_widgets.ui.displays import current_displays
from sys_stat_widgets.win32.messages import Event
from tests import fake_pcs
from tests.test_sliver import GADGETS, NOW, make_view

NO_OUTLOOK = Outlooks()
CLASSIC = Outlooks(classic=True, mail_app=MailApp.CLASSIC_OUTLOOK)
MAIN = Display("main", Rect(0, 0, 1600, 900), Rect(0, 0, 1600, 860), primary=True)
SECOND = Display("second", Rect(1600, 0, 1200, 800), Rect(1600, 0, 1200, 800))


def hover(widget, position, held=Qt.MouseButton.NoButton):
    """Moves the pointer. qtbot.mouseMove moves the PC's own, which only works on Qt's 800 x 800 offscreen display."""
    at, none = QPointF(position), Qt.MouseButton.NoButton
    event = QMouseEvent(QEvent.Type.MouseMove, at, widget.mapToGlobal(at), none, held, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(widget, event)


class Desk:
    """A controller with displays and a browser of its own."""

    def __init__(self, appbar=None, outlooks=NO_OUTLOOK, source=None):
        self.displays = [MAIN, SECOND]
        self.opened = []
        self.saved = []
        self.days = []  # opened in classic Outlook
        self.calendar = CalendarService(
            self.opened.append, lambda: self.outlooks, lambda: source, lambda day: self.days.append(day) or True
        )
        self.outlooks = outlooks
        self.controller = StripController(self.calendar, lambda: tuple(self.displays), appbar)
        self.calendar.changed.connect(self.controller.events_changed)
        self.controller.config_changed.connect(self.saved.append)
        self.strip = self.controller.strip

    def start(self, view=None, **config):
        self.controller.set_config(StripConfig(**config))
        self.controller.show_view(view or make_view())
        self.controller.set_visible(True)

    def middle(self, gadget):
        return self.strip.gadget_rect(gadget).center()

    def drag(self, start, end):
        """From a point in the strip to a point on the desktop, as the mouse would."""
        self.strip.press(QPointF(self.strip.pos() + start))
        self.strip.drag(QPointF(end))


def room_for(design):
    """Gadgets to hide so that the strip does not fill its edge: Wide is long."""
    return tuple(GadgetId)[2:] if design is Design.WIDE else ()


@pytest.fixture
def desk(qtbot):
    d = Desk()
    yield d
    d.controller.close()


# --- strip ------------------------------------------------------------------------------------


def test_strip_is_docked_with_the_mockups_size(desk):
    desk.start()
    g = desk.strip.geometry()
    assert (g.width(), g.height()) == (64, 542)
    assert (g.x(), g.y()) == (1600 - 64, (860 - 542) // 2)
    assert desk.strip.windowFlags() & Qt.WindowType.WindowDoesNotAcceptFocus
    assert (desk.strip.windowFlags() & Qt.WindowType.WindowType_Mask) == Qt.WindowType.Tool


@pytest.mark.parametrize(("edge", "size"), [(Edge.TOP, (730, 64)), (Edge.LEFT, (64, 542)), (Edge.FLOAT, (64, 542))])
def test_direction_follows_the_edge(desk, edge, size):
    desk.start(edge=edge)
    assert desk.strip.size().toTuple() == size


def test_strip_is_empty_and_hidden_until_there_are_readings(desk):
    desk.controller.set_config(StripConfig())
    assert not desk.strip.isVisible()


def test_only_changed_gadgets_are_repainted(desk, monkeypatch):
    desk.start()
    updated = []
    monkeypatch.setattr(desk.strip, "update", lambda *a: updated.append(a))
    desk.controller.show_view(make_view(now=NOW.replace(second=50)))
    assert updated == []
    desk.controller.show_view(make_view(now=NOW.replace(minute=30)))
    assert updated == [(desk.strip.gadget_rect(GadgetId.CLOCK).adjusted(-2, -2, 2, 2),)]


def test_gadget_that_disappears_makes_the_strip_shorter(desk):
    desk.start()
    desk.controller.show_view(make_view(drives=0))
    assert desk.strip.height() == 542 - 86 - 13
    assert desk.strip.y() == (860 - desk.strip.height()) // 2


def test_short_display_scales_the_strip_and_then_leaves_gadgets_out(desk):
    desk.displays = [Display("small", Rect(0, 0, 800, 480), Rect(0, 0, 800, 480), True)]
    desk.start()
    assert desk.strip.scale == pytest.approx(464 / 542)
    assert desk.strip.height() == 464
    assert desk.strip.left_out == ()
    desk.displays = [Display("tiny", Rect(0, 0, 800, 400), Rect(0, 0, 800, 400), True)]
    desk.strip.refit()
    assert desk.strip.left_out == (GadgetId.NETWORK,)
    assert desk.strip.height() <= 384


def test_strip_goes_to_the_main_display_while_its_own_is_gone(desk):
    desk.start(display="second", edge=Edge.LEFT)
    assert desk.strip.x() == 1600
    desk.displays = [MAIN]
    desk.strip.refit()
    assert desk.strip.x() == 0
    desk.displays = [MAIN, SECOND]
    desk.strip.refit()
    assert desk.strip.x() == 1600
    assert desk.saved == []
    desk.displays = []  # for a moment while displays change
    desk.strip.refit()
    assert desk.strip.x() == 1600


def test_floating_strip_whose_display_is_gone_stays_reachable(desk):
    desk.start(display="second", edge=Edge.FLOAT, x=1180, y=700)
    assert desk.strip.geometry().bottomRight().toTuple() == (2799, 799)
    desk.displays = [MAIN]
    desk.strip.refit()
    assert 0 <= desk.strip.x() <= 1600 - 64


@pytest.mark.parametrize("design", Design)
def test_everything_paints_in_both_directions_and_themes(desk, design):
    for pc in (fake_pcs.hybrid_32_threads(), fake_pcs.four_threads_no_gpu(), fake_pcs.workstation_128_threads()):
        for theme in Theme:
            for edge in (Edge.RIGHT, Edge.TOP):
                desk.start(make_view(pc, second_hand=True), theme=theme, edge=edge, design=design)
                image = QImage(desk.strip.size(), QImage.Format.Format_ARGB32)
                image.fill(0)
                desk.strip.render(image, QPoint(), desk.strip.rect(), desk.strip.RenderFlag(0))
                assert len({image.pixel(x, y) for x in range(image.width()) for y in range(image.height())}) > 50
                assert image.pixelColor(0, 0).alpha() < 60  # rounded corner


# --- dragging ---------------------------------------------------------------------------------


def test_small_movement_is_a_click_not_a_drag(desk):
    desk.start()
    before = desk.strip.pos()
    desk.drag(QPoint(30, 30), before + QPoint(33, 33))
    assert not desk.strip.dragging
    assert desk.strip.pos() == before
    desk.strip.release(QPointF(before + QPoint(33, 33)))
    assert desk.saved == []


def test_edge_lights_up_and_dropping_docks_there(desk):
    desk.start()
    desk.drag(QPoint(30, 30), QPoint(2000, 20))
    assert desk.strip.dragging
    assert desk.strip.pos() == QPoint(1970, -10)
    assert desk.strip.guide.isVisible()
    assert desk.strip.guide.geometry().getRect() == (1960, 0, 730, 64)  # the same part is under the pointer
    desk.strip.release(QPointF(2000, 20))
    assert not desk.strip.guide.isVisible()
    assert desk.saved == [StripConfig(display="second", edge=Edge.TOP, align=Align.FREE, along=0.76509)]
    assert desk.strip.size().toTuple() == (730, 64)
    assert desk.strip.pos() == QPoint(1960, 0)


def test_strip_in_a_corner_grows_and_shrinks_from_there(desk):
    desk.start(align=Align.END)
    assert desk.strip.geometry().bottom() == 859
    desk.controller.show_view(make_view(drives=0))
    assert desk.strip.height() == 542 - 86 - 13
    assert desk.strip.geometry().bottom() == 859


def test_dropping_away_from_edges_floats_and_remembers_the_place(desk):
    desk.start()
    desk.drag(QPoint(30, 30), QPoint(2000, 200))
    assert not desk.strip.guide.isVisible()
    desk.strip.release(QPointF(2000, 200))
    (saved,) = desk.saved
    assert (saved.display, saved.edge, saved.x, saved.y) == ("second", Edge.FLOAT, 370, 170)
    assert desk.strip.pos() == QPoint(1970, 170)


def test_floating_strip_is_moved_onto_the_display(desk):
    desk.start()
    desk.drag(QPoint(30, 30), QPoint(2000, 700))
    desk.strip.release(QPointF(2000, 700))
    assert desk.strip.y() == 800 - 542
    assert desk.saved[0].y == 800 - 542


def test_lost_mouse_button_puts_the_strip_back(desk):
    desk.start()
    before = desk.strip.pos()
    desk.drag(QPoint(30, 30), QPoint(5, 200))
    desk.strip.cancel_drag()
    assert desk.strip.pos() == before
    assert not desk.strip.guide.isVisible()
    assert desk.saved == []


def test_readings_during_a_drag_do_not_move_the_strip(desk):
    desk.start()
    desk.drag(QPoint(30, 30), QPoint(700, 300))
    at = desk.strip.pos()
    desk.controller.show_view(make_view(drives=0))
    assert desk.strip.pos() == at
    desk.strip.release(QPointF(700, 300))
    assert desk.strip.height() == 542 - 86 - 13


def picture(strip):
    image = QImage(strip.size(), QImage.Format.Format_ARGB32)
    image.fill(0)
    strip.render(image, QPoint(), strip.rect(), strip.RenderFlag(0))
    return image


def test_gadget_that_disappears_during_a_drag_is_painted_until_the_drop(desk, caplog):
    desk.start()
    desk.drag(QPoint(30, 30), QPoint(700, 300))
    for config in ({}, {"design": Design.PANELS}, {"hidden": (GadgetId.CPU,)}):
        desk.controller.set_config(StripConfig(**config))
        desk.controller.show_view(make_view(drives=0, now=NOW.replace(minute=30)))
        assert set(desk.strip._drawings) == set(GADGETS)
        picture(desk.strip)
    assert "failed" not in caplog.text


def test_failure_while_painting_is_logged_once_and_ends_the_painter(desk, caplog):
    desk.start()
    kept = desk.strip._drawings.pop(GadgetId.CPU)
    picture(desk.strip)
    picture(desk.strip)
    assert caplog.text.count("Painting Strip failed") == 1
    desk.strip._drawings[GadgetId.CPU] = kept
    picture(desk.strip)
    del desk.strip._drawings[GadgetId.CPU]
    picture(desk.strip)
    assert caplog.text.count("Painting Strip failed") == 2


@pytest.mark.parametrize("event", [Event.MOUSE_LOST, Event.LOCKED])
def test_drag_ends_when_the_mouse_goes_elsewhere(desk, qtbot, monkeypatch, event):
    monkeypatch.setattr("sys_stat_widgets.ui.glass.messages.has_mouse", lambda: False)
    monkeypatch.setattr("sys_stat_widgets.ui.glass.messages.read_event", lambda _m: event)
    desk.start()
    before = desk.strip.pos()
    desk.controller.show_toolbar()
    desk.drag(QPoint(30, 30), QPoint(700, 300))
    desk.strip.nativeEvent(b"", 0)
    qtbot.waitUntil(lambda: not desk.strip.dragging, timeout=1000)
    assert desk.strip.pos() == before
    assert not desk.controller.toolbar.isVisible()  # it was transparent, and would have stayed so
    assert desk.saved == []


def test_drag_goes_on_while_a_window_has_the_mouse(desk, qtbot, monkeypatch):
    monkeypatch.setattr("sys_stat_widgets.ui.glass.messages.has_mouse", lambda: True)
    monkeypatch.setattr("sys_stat_widgets.ui.glass.messages.read_event", lambda _m: Event.MOUSE_LOST)
    desk.start()
    desk.drag(QPoint(30, 30), QPoint(700, 300))
    desk.strip.nativeEvent(b"", 0)
    qtbot.wait(120)
    assert desk.strip.dragging


def test_grip_that_loses_the_mouse_ends_the_drag(desk):
    desk.start()
    desk.controller.show_toolbar()
    bar = desk.controller.toolbar
    bar._pressed = toolbar.GRIP
    bar.grip_pressed.emit(QPointF(bar.pos()))
    bar.grip_moved.emit(QPointF(700, 300))
    bar.mouse_lost()
    assert not desk.strip.dragging
    assert not bar.isVisible()


def test_hiding_during_a_drag_ends_it(desk):
    desk.start()
    before = desk.strip.pos()
    desk.drag(QPoint(30, 30), QPoint(5, 300))
    desk.controller.set_visible(False)
    assert not desk.strip.guide.isVisible()
    desk.controller.set_visible(True)
    assert desk.strip.pos() == before


@pytest.mark.parametrize("grabbed", [QPoint(700, 30), QPoint(20, 30)])
def test_horizontal_strip_dropped_to_float_stays_under_the_pointer(desk, grabbed):
    desk.start(edge=Edge.TOP)
    pointer = QPoint(800, 450)
    desk.drag(grabbed, pointer)
    desk.strip.release(QPointF(pointer))
    assert desk.strip.size().toTuple() == (64, 542)
    assert desk.strip.geometry().contains(pointer)


def test_dropping_near_the_middle_goes_exactly_there(desk):
    desk.start(display="main")
    before = desk.strip.pos()
    desk.drag(QPoint(30, 30), QPoint(1590, 200))
    assert desk.strip.y() == 170
    assert desk.strip.guide.y() == before.y()
    desk.strip.release(QPointF(1590, 200))
    assert desk.strip.pos() == before


@pytest.mark.parametrize("design", Design)
@pytest.mark.parametrize("edge", [Edge.LEFT, Edge.RIGHT, Edge.TOP, Edge.BOTTOM])
def test_docked_strip_slides_along_its_edge(desk, edge, design):
    desk.displays = [Display("main", Rect(0, 0, 1600, 1100), Rect(0, 0, 1600, 1060), primary=True), SECOND]
    desk.start(edge=edge, design=design, hidden=room_for(design))
    before = desk.strip.geometry()
    along = QPoint(0, -90) if desk.strip.vertical else QPoint(-90, 0)
    grab = QPoint(30, 30)
    start = before.topLeft() + grab
    for step in (0.3, 1):  # some of the pointer's movement goes across the edge
        across = QPoint(20, 0) if desk.strip.vertical else QPoint(0, 20)
        desk.drag(grab, start + along * step + across)
        assert desk.strip.pos() == before.topLeft() + along * step  # it stays at its edge
    outline = desk.strip.guide.geometry()
    desk.strip.release(QPointF(start + along))
    (saved,) = desk.saved
    assert (saved.edge, saved.align, saved.display) == (edge, Align.FREE, "")
    assert desk.strip.geometry() == outline == before.translated(along)


def test_sliding_past_the_end_stops_in_the_corner(desk):
    desk.start()
    at = desk.strip.pos() + QPoint(30, 30)
    desk.drag(QPoint(30, 30), QPoint(at.x(), 5))
    assert desk.strip.pos() == QPoint(1536, 0)
    desk.strip.release(QPointF(at.x(), 5))
    assert (desk.saved[0].edge, desk.saved[0].align) == (Edge.RIGHT, Align.START)


def test_docked_strip_that_is_pulled_away_goes_to_another_edge(desk):
    desk.start()
    desk.drag(QPoint(30, 30), QPoint(1520, 200))  # not yet
    assert desk.strip.x() == 1536
    desk.strip.drag(QPointF(1400, 10))
    assert desk.strip.pos() == QPoint(1370, -20)
    desk.strip.release(QPointF(1400, 10))
    assert (desk.saved[0].edge, desk.saved[0].align) == (Edge.TOP, Align.END)


def test_place_along_the_edge_survives_changes(desk):
    desk.start(align=Align.FREE, along=0.25)
    room = 860 - 542
    assert desk.strip.y() == round(room / 4)
    for changes in ({"design": Design.PANELS}, {"hidden": (GadgetId.CPU,)}, {"layer": Layer.BEHIND}):
        desk.start(align=Align.FREE, along=0.25, **changes)
        assert desk.strip.y() == round((860 - desk.strip.height()) / 4)
    desk.displays = [Display("main", Rect(0, 0, 1280, 720), Rect(0, 0, 1280, 700), primary=True)]
    desk.start(align=Align.FREE, along=0.25)
    assert desk.strip.y() == round((700 - desk.strip.height()) / 4)
    desk.displays = [Display("main", Rect(0, 0, 800, 400), Rect(0, 0, 800, 400), primary=True)]
    desk.strip.refit()
    assert 0 <= desk.strip.y() <= 400 - desk.strip.height()


@pytest.mark.parametrize("before", [{"align": Align.END}, {"align": Align.FREE, "along": 0.25}, {}])
def test_strip_that_fills_its_edge_keeps_its_place_there(desk, before):
    desk.displays = [Display("main", Rect(0, 0, 800, 400), Rect(0, 0, 800, 400), primary=True)]
    desk.start(**before)
    grab = QPoint(10, 10)
    end = desk.strip.pos() + grab + QPoint(0, -60)
    desk.drag(grab, end)
    desk.strip.release(QPointF(end))
    assert desk.saved == [StripConfig(**before)]


@pytest.mark.parametrize("along", [0, 0.1, 0.4, 0.77, 1])
@pytest.mark.parametrize("edge", [Edge.LEFT, Edge.RIGHT, Edge.TOP, Edge.BOTTOM])
def test_pop_ups_of_a_strip_anywhere_along_its_edge(desk, edge, along):
    desk.start(edge=edge, align=Align.FREE, along=along)
    desk.controller.show_toolbar()
    for gadget in GADGETS:
        desk.controller.show_flyout(gadget)
        flyout = desk.controller.flyout.geometry()
        assert not flyout.intersects(desk.strip.geometry())
        assert flyout.x() >= 0
        assert flyout.y() >= 0
        assert flyout.right() < 1600
        assert flyout.bottom() < 860


def test_strip_that_windows_resized_is_put_back(desk, qtbot):
    """Moving to a display with other scaling makes Windows resize it once more."""
    desk.start()
    before = desk.strip.geometry()
    desk.strip.resize(96, 813)
    qtbot.waitUntil(lambda: desk.strip.geometry() == before, timeout=1000)
    refits = []
    desk.strip.refit = lambda: refits.append(1)
    for i in range(10):  # and if Windows insists, that is the end of it
        desk.strip.resize(100 + i, 813)
        qtbot.wait(2)
    assert len(refits) <= 3


@pytest.mark.parametrize("design", Design)
@pytest.mark.parametrize("edge", [Edge.LEFT, Edge.TOP])
@pytest.mark.parametrize("length", [300, 480, 600, 720, 960, 1200])
@pytest.mark.parametrize("pixels", [1, 1.25, 1.5, 2])
def test_strip_fits_every_display(desk, design, edge, length, pixels):
    area = Rect(-2000, -300, length, length)
    desk.displays = [MAIN, Display("other", area, area, pixels=pixels)]
    desk.start(design=design, edge=edge, display="other")
    g, strip = desk.strip.geometry(), desk.strip
    assert area.x <= g.x()
    assert area.y <= g.y()
    assert g.x() + g.width() <= area.right
    assert g.y() + g.height() <= area.bottom
    assert strip.scale >= 0.75
    if strip.left_out:
        assert strip.left_out == GADGETS[-len(strip.left_out) :]
        assert strip.scale < 1 or len(strip.left_out) > 0
    else:
        assert len(strip.layout_.places) == 7
    picture(strip)


def test_toolbar_and_flyout_go_when_the_strip_moves_to_another_display(desk, qtbot):
    desk.start(display="second")
    desk.strip.pointed_at.emit(GadgetId.CPU)
    desk.controller._displays_changed()
    qtbot.wait(20)
    assert desk.controller.flyout.isVisible()  # nothing changed for the strip
    desk.displays = [MAIN]
    desk.controller._displays_changed()
    qtbot.waitUntil(lambda: not desk.controller.flyout.isVisible(), timeout=1000)
    assert not desk.controller.toolbar.isVisible()
    assert desk.strip.x() == 1600 - 64


def test_display_that_goes_during_a_drag(desk, qtbot):
    desk.start(display="second")
    desk.drag(QPoint(30, 30), QPoint(2000, 300))
    desk.displays = [MAIN]
    desk.controller._displays_changed()
    qtbot.wait(20)
    assert desk.strip.dragging
    desk.strip.release(QPointF(2000, 300))
    assert desk.saved[-1].display == "main"
    assert desk.strip.x() + desk.strip.width() <= 1600


def test_dragging_with_the_mouse_and_with_the_grip(desk, qtbot):
    desk.start()
    qtbot.mousePress(desk.strip, Qt.MouseButton.LeftButton, pos=QPoint(30, 30))
    hover(desk.strip, QPoint(-600, 200), Qt.MouseButton.LeftButton)
    assert desk.strip.dragging
    qtbot.mouseRelease(desk.strip, Qt.MouseButton.LeftButton, pos=QPoint(30, 30))
    assert not desk.strip.dragging
    assert desk.saved[-1].edge is Edge.FLOAT

    desk.start()
    desk.controller.show_toolbar()
    bar = desk.controller.toolbar
    grip = bar.button_rect(toolbar.GRIP).center()
    bar.grip_pressed.emit(QPointF(bar.pos()) + grip)
    bar.grip_moved.emit(QPointF(20, 400))
    assert desk.strip.dragging
    assert bar.isVisible()  # it has the mouse
    assert bar.windowOpacity() == 0
    bar.grip_released.emit(QPointF(20, 400))
    assert not bar.isVisible()
    assert desk.saved[-1].edge is Edge.LEFT


# --- toolbar and flyout -----------------------------------------------------------------------


def test_toolbar_and_flyout_appear_on_hover_without_moving_the_strip(desk, qtbot):
    desk.start()
    before = desk.strip.geometry()
    hover(desk.strip, desk.middle(GadgetId.CPU))
    bar, fly = desk.controller.toolbar, desk.controller.flyout
    assert bar.isVisible()
    assert fly.isVisible()
    assert desk.strip.geometry() == before
    assert not bar.geometry().intersects(fly.geometry())
    assert not fly.geometry().intersects(before)
    assert not bar.isActiveWindow()
    desk.strip.left.emit()
    qtbot.waitUntil(lambda: not fly.isVisible(), timeout=2000)
    assert bar.isVisible()  # it stays a little longer
    qtbot.waitUntil(lambda: not bar.isVisible(), timeout=2000)


def test_flyout_stays_while_the_pointer_is_on_it(desk, qtbot):
    desk.start()
    desk.strip.pointed_at.emit(GadgetId.CALENDAR)
    desk.strip.left.emit()
    desk.controller.flyout.entered.emit()
    qtbot.wait(600)
    assert desk.controller.flyout.isVisible()
    assert not desk.controller.toolbar.isVisible()


def test_flyout_follows_the_readings_and_does_not_get_narrower(desk):
    desk.start()
    desk.strip.pointed_at.emit(GadgetId.MEMORY)
    fly = desk.controller.flyout
    width, drawing = fly.width(), fly.drawing
    desk.controller.show_view(make_view(known=False))
    assert fly.drawing != drawing
    assert fly.width() == width


def test_layer_button_of_a_floating_strip_goes_round(desk):
    desk.start(edge=Edge.FLOAT, x=50, y=50)
    desk.controller.show_toolbar()
    bar = desk.controller.toolbar
    bar.clicked.emit(toolbar.LAYER)
    assert desk.saved[-1].layer is Layer.NORMAL
    assert "Normal window" in bar._tips[toolbar.LAYER]
    bar.clicked.emit(toolbar.LAYER)
    assert desk.saved[-1].layer is Layer.BEHIND
    assert not desk.strip.backing.on_top
    assert "Behind windows" in bar._tips[toolbar.LAYER]
    assert bar.isVisible()
    bar.clicked.emit(toolbar.LAYER)
    assert desk.saved[-1].layer is Layer.TOP


def test_toolbar_buttons(desk, qtbot):
    desk.start()
    desk.controller.show_toolbar()
    bar = desk.controller.toolbar
    at = bar.button_rect(toolbar.SETTINGS).center().toPoint()
    with qtbot.waitSignal(desk.controller.settings_requested):
        qtbot.mouseClick(bar, Qt.MouseButton.LeftButton, pos=at)
    hover(bar, at)
    assert bar.toolTip() == "Settings"


# --- calendar ---------------------------------------------------------------------------------


@pytest.fixture
def month(desk):
    desk.start()
    desk.strip.pointed_at.emit(GadgetId.CALENDAR)
    return desk.controller.flyout


def click(qtbot, flyout, action):
    spot = next(s for s in flyout.drawing.spots if s.action == action and isinstance(s.action, type(action)))
    at = QPoint(round(spot.x + spot.width / 2), round(spot.y + spot.height / 2))
    qtbot.mouseClick(flyout, Qt.MouseButton.LeftButton, pos=at)


def test_browsing_months(desk, qtbot, month):
    assert (month.width(), month.height()) == (702, 230)
    for action, expected in ((1, (2027, 1)), (12, (2028, 1)), (-1, (2027, 12)), (-12, (2026, 12)), (-12, (2025, 12))):
        click(qtbot, month, action)
        assert month.month == Month(*expected)
    click(qtbot, month, 0)
    assert month.month == Month(2026, 12)
    assert desk.opened == []


def wheel(widget, position, delta):
    at = QPointF(position)
    event = QWheelEvent(
        at,
        widget.mapToGlobal(at),
        QPoint(),
        QPoint(0, delta),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    QApplication.sendEvent(widget, event)


def test_scroll_wheel_turns_the_month(desk, month):
    wheel(desk.strip, desk.middle(GadgetId.CALENDAR), -120)
    assert month.month == Month(2027, 1)
    wheel(month, QPoint(50, 50), 240)
    assert month.month == Month(2026, 11)
    for _ in range(4):  # a touchpad
        wheel(month, QPoint(50, 50), -30)
    assert month.month == Month(2026, 12)
    wheel(desk.strip, desk.middle(GadgetId.CPU), -120)
    assert month.month == Month(2026, 12)


def test_clicking_a_day_opens_it(desk, qtbot, month):
    click(qtbot, month, 1)
    click(qtbot, month, date(2027, 1, 9))
    assert desk.opened == ["https://calendar.google.com/calendar/r/day/2027/1/9"]


def test_double_click_in_the_flyout_opens_one_page(desk, qtbot, month):
    spot = next(s for s in month.drawing.spots if s.action == date(2026, 12, 9))
    at = QPoint(round(spot.x + 5), round(spot.y + 5))
    qtbot.mouseClick(month, Qt.MouseButton.LeftButton, pos=at)
    qtbot.mouseDClick(month, Qt.MouseButton.LeftButton, pos=at)
    qtbot.mouseRelease(month, Qt.MouseButton.LeftButton, pos=at)
    assert len(desk.opened) == 1


def test_clicking_the_compact_month_opens_the_month(desk, qtbot):
    desk.start()
    qtbot.mouseClick(desk.strip, Qt.MouseButton.LeftButton, pos=desk.middle(GadgetId.CALENDAR))
    qtbot.mouseClick(desk.strip, Qt.MouseButton.LeftButton, pos=desk.middle(GadgetId.CPU))
    assert desk.opened == ["https://calendar.google.com/calendar/r/month/2026/12/24"]


def marked(flyout):
    return [s for s in flyout.drawing.shapes if getattr(s, "color", "") == "mark"]


def test_open_month_marks_the_new_day_after_midnight(desk, month):
    before = marked(month)
    desk.controller.show_view(make_view(now=datetime(2026, 12, 25, 0, 0, 0)))  # noqa: DTZ001
    after = marked(month)
    assert len(before) == len(after) == 1
    assert before != after


def test_month_starts_again_at_today_next_time(desk, month):
    month.turn(5)
    desk.controller.hide_flyout()
    desk.strip.pointed_at.emit(GadgetId.CALENDAR)
    assert month.month == Month(2026, 12)


@pytest.fixture(params=[Design.PANELS, Design.DIALS])
def in_place(desk, request):
    """A design whose calendar is used in the strip itself."""
    desk.start(design=request.param)
    return desk.strip


def spot_at(strip, action):
    drawing = strip._drawings[GadgetId.CALENDAR]
    spot = next(s for s in drawing.spots if s.action == action and isinstance(s.action, type(action)))
    place = next(p for p in strip.layout_.places if p.gadget is GadgetId.CALENDAR)
    x, y = place.x + place.inset + spot.x + spot.width / 2, place.y + place.inset + spot.y + spot.height / 2
    return QPoint(round(x * strip.scale), round(y * strip.scale))


def shown_title(strip):
    """The first text is the month's name."""
    return next(s.text for s in strip._drawings[GadgetId.CALENDAR].shapes if getattr(s, "text", "")[3:6] == " 20")


def test_calendar_in_the_strip_and_its_flyout_turn_together(desk, in_place, qtbot):
    hover(in_place, spot_at(in_place, 1))
    flyout = desk.controller.flyout
    assert flyout.isVisible()
    assert flyout.month == Month(2026, 12)
    qtbot.mouseClick(in_place, Qt.MouseButton.LeftButton, pos=spot_at(in_place, 1))
    assert flyout.month == Month(2027, 1)
    click(qtbot, flyout, 12)
    assert flyout.month == Month(2028, 1)
    assert shown_title(in_place) == "Jan 2028"
    click(qtbot, flyout, 0)
    assert shown_title(in_place) == "Dec 2026"


def test_calendar_in_the_strip_is_browsed_and_clicked_there(desk, in_place, qtbot):
    before = in_place.geometry()
    left = Qt.MouseButton.LeftButton
    qtbot.mouseClick(in_place, left, pos=spot_at(in_place, 1))
    assert shown_title(in_place) == "Jan 2027"
    qtbot.mouseClick(in_place, left, pos=spot_at(in_place, date(2027, 1, 9)))
    assert desk.opened == ["https://calendar.google.com/calendar/r/day/2027/1/9"]
    wheel(in_place, desk.middle(GadgetId.CALENDAR), 240)
    assert shown_title(in_place) == "Nov 2026"
    qtbot.mouseClick(in_place, left, pos=spot_at(in_place, 0))
    assert shown_title(in_place) == "Dec 2026"
    assert in_place.browsing.month is None  # so that it follows the date
    assert in_place.geometry() == before
    assert len(desk.opened) == 1


def test_arrows_and_mark_go_when_the_pointer_leaves(desk, in_place):
    hover(in_place, spot_at(in_place, date(2026, 12, 9)))
    assert in_place.browsing.hovered
    assert in_place.browsing.under_pointer.action == date(2026, 12, 9)
    assert in_place.cursor().shape() == Qt.CursorShape.PointingHandCursor
    QApplication.sendEvent(in_place, QEvent(QEvent.Type.Leave))
    assert in_place.browsing == Browsing()
    assert in_place.cursor().shape() == Qt.CursorShape.ArrowCursor


def test_double_click_on_a_day_opens_it_once_and_on_an_arrow_turns_twice(desk, in_place, qtbot):
    left = Qt.MouseButton.LeftButton

    def double_click(widget, at):
        qtbot.mouseClick(widget, left, pos=at)
        qtbot.mouseDClick(widget, left, pos=at)
        qtbot.mouseRelease(widget, left, pos=at)

    double_click(in_place, spot_at(in_place, date(2026, 12, 9)))
    assert len(desk.opened) == 1
    double_click(in_place, spot_at(in_place, 1))
    assert shown_title(in_place) == "Feb 2027"
    qtbot.mouseClick(in_place, left, pos=spot_at(in_place, date(2027, 2, 9)))
    assert len(desk.opened) == 2


def test_another_month_does_not_stay_for_ever(desk, in_place, qtbot):
    in_place._browsed_timer.setInterval(30)
    hover(in_place, spot_at(in_place, 1))
    in_place.turn(3)
    QApplication.sendEvent(in_place, QEvent(QEvent.Type.Leave))
    assert in_place.browsing.month is not None
    hover(in_place, spot_at(in_place, 1))
    qtbot.wait(60)
    assert in_place.browsing.month is not None  # still in use
    QApplication.sendEvent(in_place, QEvent(QEvent.Type.Leave))
    qtbot.waitUntil(lambda: in_place.browsing.month is None, timeout=1000)
    in_place.turn(3)
    desk.controller.set_visible(False)
    assert in_place.browsing.month is None
    desk.controller.set_visible(True)
    in_place.turn(3)
    desk.controller.set_config(StripConfig(design=Design.SLIVER))
    assert in_place.browsing.month is None


def test_dragging_by_the_calendar_opens_nothing(desk, in_place, qtbot):
    at = spot_at(in_place, date(2026, 12, 9))
    qtbot.mousePress(in_place, Qt.MouseButton.LeftButton, pos=at)
    hover(in_place, at + QPoint(-600, 40), Qt.MouseButton.LeftButton)
    assert in_place.dragging
    qtbot.mouseRelease(in_place, Qt.MouseButton.LeftButton, pos=at)
    assert desk.opened == []


def test_clicks_in_place_are_right_on_a_scaled_strip(desk, qtbot):
    desk.displays = [Display("small", Rect(0, 0, 800, 640), Rect(0, 0, 800, 640), True)]
    desk.start(design=Design.PANELS)
    assert desk.strip.scale < 1
    qtbot.mouseClick(desk.strip, Qt.MouseButton.LeftButton, pos=spot_at(desk.strip, date(2026, 12, 31)))
    assert desk.opened == ["https://calendar.google.com/calendar/r/day/2026/12/31"]


def test_hiding_hides_everything(desk, month):
    desk.controller.set_visible(False)
    assert not any(w.isVisible() for w in (desk.strip, desk.controller.toolbar, month))


def test_displays_as_qt_sees_them(qapp):
    displays = current_displays()
    assert displays
    assert sum(d.primary for d in displays) == 1


def test_settings_change_applies_at_once(desk):
    desk.start()
    config = StripConfig(edge=Edge.BOTTOM, theme=Theme.LIGHT, hidden=(GadgetId.CLOCK,))
    desk.controller.set_config(dataclasses.replace(config, opacity=0.3))
    assert desk.strip.size().toTuple() == (730 - 52 - 18, 64)
    assert desk.strip.theme is Theme.LIGHT
    assert desk.strip.opacity == 0.3
