"""Reserved screen space, against a pretend Windows with a taskbar at the bottom."""

import pytest
from PySide6.QtCore import QPoint, QPointF

from sys_stat_widgets.config import Align, Design, Edge, Layer
from sys_stat_widgets.placement import Display, Rect
from sys_stat_widgets.ui import toolbar
from sys_stat_widgets.ui.glass import Backing
from sys_stat_widgets.win32 import appbar
from sys_stat_widgets.win32.appbar import EDGES, AppBar, AppBars, Area, Note
from sys_stat_widgets.win32.messages import APP_BAR
from tests.test_ui import MAIN, Desk, picture, room_for

MAIN_MIDDLE, SECOND_LEFT = QPoint(800, 400), QPoint(1610, 300)
DISPLAYS = (Area(0, 0, 1600, 900), Area(1600, 0, 2800, 800))
TASKBAR = 40
NAMES = {number: edge for edge, number in EDGES.items()}


class PretendWindows:
    def __init__(self):
        self.taskbar = "bottom"
        self.bars = {}  # window -> (edge, area)
        self.sent = []
        self.windows = {5, 6}

    def exists(self, hwnd):
        return hwnd in self.windows

    def display_at(self, x, y):
        return next((d for d in DISPLAYS if d.left <= x < d.right and d.top <= y < d.bottom), None)

    def work(self, display, without=0):
        left, top, right, bottom = display
        if display.left == 0:
            if self.taskbar == "bottom":
                bottom -= TASKBAR
            else:
                right -= TASKBAR
        for hwnd, bar in self.bars.items():
            if hwnd == without or bar is None:
                continue
            edge, a = bar
            if not (display.left <= a.left < display.right):
                continue
            if edge is Edge.LEFT:
                left = max(left, a.right)
            elif edge is Edge.RIGHT:
                right = min(right, a.left)
            elif edge is Edge.TOP:
                top = max(top, a.bottom)
            else:
                bottom = min(bottom, a.top)
        return Area(left, top, right, bottom)

    def send(self, message, data):
        assert data.cbSize == 48
        assert data.uCallbackMessage == APP_BAR
        self.sent.append(message)
        hwnd = data.hWnd
        if message == appbar.NEW:
            if hwnd in self.bars:
                return 0
            self.bars[hwnd] = None
        elif message == appbar.REMOVE:
            self.bars.pop(hwnd, None)
        elif hwnd not in self.bars:
            return 0
        elif message == appbar.QUERY_POS:
            free = self.work(self.display_at(data.rc.left, data.rc.top), without=hwnd)
            rc = data.rc
            rc.left, rc.top = max(rc.left, free.left), max(rc.top, free.top)
            rc.right, rc.bottom = min(rc.right, free.right), min(rc.bottom, free.bottom)
        elif message == appbar.SET_POS:
            rc = data.rc
            self.bars[hwnd] = NAMES[data.uEdge], Area(rc.left, rc.top, rc.right, rc.bottom)
        return 1


@pytest.fixture
def windows():
    return PretendWindows()


@pytest.fixture
def note(tmp_path):
    return tmp_path / "reserved-space.txt"


@pytest.fixture
def bar(windows, note):
    return AppBar(Note(note), windows)


@pytest.mark.parametrize(
    ("edge", "area", "work"),
    [
        (Edge.LEFT, (0, 0, 64, 860), (64, 0, 1600, 860)),
        (Edge.RIGHT, (1536, 0, 1600, 860), (0, 0, 1536, 860)),
        (Edge.TOP, (0, 0, 1600, 64), (0, 64, 1600, 860)),
        (Edge.BOTTOM, (0, 796, 1600, 860), (0, 0, 1600, 796)),
    ],
)
def test_every_edge_beside_the_taskbar(bar, windows, edge, area, work):
    assert bar.reserve(5, edge, 0, 0, 64) == area
    assert windows.work(DISPLAYS[0]) == work
    bar.release()
    assert windows.work(DISPLAYS[0]) == (0, 0, 1600, 860)
    assert windows.bars == {}


def test_beside_a_taskbar_on_the_same_edge(bar, windows):
    windows.taskbar = "right"
    assert bar.reserve(5, Edge.RIGHT, 0, 0, 64) == (1496, 0, 1560, 900)


def test_beside_another_app_bar(bar, windows):
    windows.bars[6] = Edge.LEFT, Area(0, 0, 100, 860)
    assert bar.reserve(5, Edge.LEFT, 0, 0, 64) == (100, 0, 164, 860)
    bar.release()
    assert list(windows.bars) == [6]


def test_windows_is_told_only_of_changes(bar, windows):
    bar.reserve(5, Edge.RIGHT, 0, 0, 64)
    bar.reserve(5, Edge.RIGHT, 0, 0, 64)
    assert windows.sent == [appbar.NEW, appbar.QUERY_POS, appbar.SET_POS, appbar.QUERY_POS]
    bar.reserve(5, Edge.LEFT, 1600, 0, 104)  # another edge, display and size
    assert windows.bars == {5: (Edge.LEFT, Area(1600, 0, 1704, 800))}
    assert windows.sent.count(appbar.NEW) == 1


def test_another_window_takes_over(bar, windows):
    bar.reserve(5, Edge.RIGHT, 0, 0, 64)
    bar.reserve(6, Edge.RIGHT, 0, 0, 64)
    assert list(windows.bars) == [6]


def test_nothing_to_reserve_releases(bar, windows):
    bar.reserve(5, Edge.RIGHT, 0, 0, 64)
    assert bar.reserve(5, Edge.FLOAT, 0, 0, 64) is None
    assert windows.bars == {}
    assert bar.reserve(0, Edge.LEFT, 0, 0, 64) is None
    assert bar.reserve(5, Edge.LEFT, 9999, 0, 64) is None
    bar.release()
    assert windows.sent.count(appbar.REMOVE) == 1


def test_refusal_and_failure_are_logged(bar, windows, caplog, monkeypatch, note):
    windows.bars[5] = None  # already registered, so Windows refuses
    assert bar.reserve(5, Edge.RIGHT, 0, 0, 64) is None
    assert "did not accept" in caplog.text
    assert not note.exists()

    def fail(*_):
        raise OSError("no Explorer")

    monkeypatch.setattr(windows, "send", fail)
    assert bar.reserve(5, Edge.RIGHT, 0, 0, 64) is None
    assert "no Explorer" in caplog.text


# --- after a crash ----------------------------------------------------------------------------


def test_space_left_by_a_crash_is_given_back_at_the_next_start(bar, windows, note):
    bar.reserve(5, Edge.RIGHT, 0, 0, 64)
    assert note.read_text() == "5"
    windows.windows.remove(5)  # the process is gone
    later = AppBar(Note(note), windows)
    later.recover()
    assert windows.bars == {}
    assert not note.exists()
    windows.sent.clear()
    later.recover()
    assert windows.sent == []


def test_space_that_could_not_be_given_back_is_not_forgotten(bar, windows, note, monkeypatch):
    bar.reserve(5, Edge.RIGHT, 0, 0, 64)
    send = windows.send

    def fail(message, data):
        if message == appbar.REMOVE:
            raise OSError("no Explorer")
        return send(message, data)

    monkeypatch.setattr(windows, "send", fail)
    bar.reserve(6, Edge.LEFT, 0, 0, 64)  # Qt made a new window
    assert note.read_text().split() == ["5", "6"]
    monkeypatch.setattr(windows, "send", send)
    windows.windows.clear()
    AppBar(Note(note), windows).recover()
    assert windows.bars == {}
    assert not note.exists()


def test_giving_space_back_is_tried_again(bar, windows, note, monkeypatch):
    bar.reserve(5, Edge.RIGHT, 0, 0, 64)
    with monkeypatch.context() as m:
        m.setattr(windows, "send", lambda *_: (_ for _ in ()).throw(OSError("no Explorer")))
        bar.release()
    assert note.exists()
    bar.release()
    assert windows.bars == {}
    assert not note.exists()


def test_note_of_a_window_that_exists_is_not_trusted(windows, note):
    note.write_text("6")  # Windows gave the number to another program's window
    windows.bars[6] = Edge.LEFT, Area(0, 0, 100, 860)
    AppBar(Note(note), windows).recover()
    assert list(windows.bars) == [6]
    assert not note.exists()


def test_unreadable_note(windows, note, caplog):
    note.write_text("nonsense")
    AppBar(Note(note), windows).recover()
    assert "Could not read" in caplog.text
    assert not note.exists()
    AppBar(Note(), windows).recover()


# --- the strip --------------------------------------------------------------------------------


@pytest.fixture
def desk(qtbot, windows, note, monkeypatch):
    monkeypatch.setattr(Backing, "handle", lambda _self: 5)
    monkeypatch.setattr(Backing, "follow", lambda _self: None)
    monkeypatch.setattr("sys_stat_widgets.ui.glass.messages.watch_session", lambda *_a, **_k: None)
    monkeypatch.setattr("sys_stat_widgets.ui.glass.native.window_rect", lambda _hwnd: None)
    d = Desk(AppBars(note, windows))
    yield d
    d.controller.close()


def rect(strip):
    return strip.geometry().getRect()


@pytest.mark.parametrize(
    ("edge", "place"),
    [
        (Edge.LEFT, (0, 159, 64, 542)),
        (Edge.RIGHT, (1536, 159, 64, 542)),
        (Edge.TOP, (435, 0, 730, 64)),
        (Edge.BOTTOM, (435, 796, 730, 64)),
    ],
)
def test_strip_lies_in_the_space_it_reserves(desk, windows, edge, place):
    desk.start(edge=edge, layer=Layer.RESERVE)
    assert rect(desk.strip) == place
    assert windows.bars[5][0] is edge
    # Windows' answer: the work area no longer includes the strip.
    left, top, right, bottom = windows.work(DISPLAYS[0])
    desk.displays[0] = Display("main", MAIN.area, Rect(left, top, right - left, bottom - top), True)
    windows.sent.clear()
    desk.strip.refit()
    assert rect(desk.strip) == place
    assert windows.sent == [appbar.QUERY_POS]
    desk.controller.show_toolbar()
    assert not desk.controller.toolbar.geometry().intersects(desk.strip.geometry())


@pytest.mark.parametrize("layer", Layer)
@pytest.mark.parametrize("design", Design)
@pytest.mark.parametrize(
    ("way", "edge", "align"),
    [
        ([(2790, 300), (2795, 5)], Edge.RIGHT, Align.START),
        ([(2200, 5), (2795, 5)], Edge.TOP, Align.END),
        ([(1610, 400), (1605, 795)], Edge.LEFT, Align.END),
        ([(2200, 790), (1605, 795)], Edge.BOTTOM, Align.START),
        ([(2000, 790)], Edge.BOTTOM, None),  # wherever that is for the design
    ],
)
def test_outline_shows_exactly_where_the_strip_lands(desk, layer, design, way, edge, align):
    desk.start(layer=layer, design=design, hidden=room_for(design))
    desk.strip.press(QPointF(desk.strip.pos() + QPoint(30, 30)))
    for point in way:
        desk.strip.drag(QPointF(*point))
    outline = desk.strip.guide.geometry()
    desk.strip.release(QPointF(*way[-1]))
    (saved,) = desk.saved
    assert (saved.display, saved.edge) == ("second", edge)
    assert align in (None, saved.align)
    assert desk.strip.geometry() == outline
    picture(desk.strip.guide)


@pytest.mark.parametrize("edge", [Edge.LEFT, Edge.RIGHT, Edge.TOP, Edge.BOTTOM])
def test_sliding_does_not_touch_the_reserved_space(desk, windows, edge):
    """So that no other window is resized."""
    desk.start(edge=edge, layer=Layer.RESERVE)
    bars, before = dict(windows.bars), desk.strip.geometry()
    windows.sent.clear()
    start = before.topLeft() + QPoint(30, 30)
    step = QPoint(0, -50) if desk.strip.vertical else QPoint(-50, 0)
    desk.drag(QPoint(30, 30), start + step)
    desk.strip.drag(QPointF(start + 2 * step))
    assert windows.sent == []
    desk.strip.release(QPointF(start + 2 * step))
    assert desk.strip.geometry() == before.translated(2 * step)
    assert windows.bars == bars
    assert appbar.SET_POS not in windows.sent


def test_layer_button_goes_round_and_gives_the_space_back(desk, windows):
    desk.start()
    desk.controller.show_toolbar()
    for layer, reserved in ((Layer.BEHIND, 0), (Layer.RESERVE, 1), (Layer.TOP, 0)):
        desk.controller.toolbar.clicked.emit(toolbar.LAYER)
        assert desk.saved[-1].layer is layer
        assert len(windows.bars) == reserved


def test_hiding_undocking_and_closing_give_the_space_back(desk, windows, note):
    desk.start(layer=Layer.RESERVE)
    assert windows.bars
    desk.controller.set_visible(False)
    assert not windows.bars
    desk.controller.set_visible(True)
    assert windows.bars
    desk.drag(desk.strip.rect().center(), MAIN_MIDDLE)
    assert windows.bars  # until it is dropped
    desk.strip.release(MAIN_MIDDLE.toPointF())
    assert desk.saved[-1].edge is Edge.FLOAT
    assert not windows.bars
    desk.start(layer=Layer.RESERVE)
    assert note.exists()
    desk.controller.close()
    assert not windows.bars
    assert not note.exists()


def test_dragging_to_another_display_moves_the_space(desk, windows):
    desk.start(layer=Layer.RESERVE)
    at = SECOND_LEFT
    desk.drag(desk.strip.rect().center(), at)
    desk.strip.release(at.toPointF())
    assert windows.bars == {5: (Edge.LEFT, Area(1600, 0, 1664, 800))}
    assert rect(desk.strip) == (1600, 30, 64, 542)


def test_scaled_display_reserves_physical_pixels(desk, windows):
    desk.displays = [Display("main", Rect(0, 0, 1067, 600), Rect(0, 0, 1067, 573), True, pixels=1.5)]
    desk.start(layer=Layer.RESERVE)
    area = windows.bars[5][1]
    assert area.right - area.left == round(desk.strip.width() * 1.5)
    assert desk.strip.x() + desk.strip.width() == 1067


def test_strip_moves_when_the_taskbar_does(desk, windows, qtbot):
    desk.start(layer=Layer.RESERVE)
    windows.taskbar = "right"
    desk.strip.space_changed()
    qtbot.waitUntil(lambda: windows.bars[5][1] == (1496, 0, 1560, 900))
    assert rect(desk.strip) == (1496, 179, 64, 542)


def test_floating_strip_is_never_asked_to_reserve(desk, windows):
    desk.start(edge=Edge.FLOAT, x=100, y=100)
    for layer in (Layer.NORMAL, Layer.BEHIND, Layer.TOP):
        desk.controller.toolbar.clicked.emit(toolbar.LAYER)
        assert desk.saved[-1].layer is layer
    desk.start(edge=Edge.FLOAT, x=100, y=100, layer=Layer.RESERVE)
    assert windows.sent == []


@pytest.mark.parametrize("edge", [Edge.LEFT, Edge.RIGHT, Edge.TOP, Edge.BOTTOM])
def test_strip_stays_put_while_qt_does_not_know_yet_that_the_space_is_free(desk, windows, edge):
    desk.start(edge=edge, layer=Layer.RESERVE)
    left, top, right, bottom = windows.work(DISPLAYS[0])
    desk.displays[0] = Display("main", MAIN.area, Rect(left, top, right - left, bottom - top), True)
    before = rect(desk.strip)
    placed = []
    move = desk.strip.setGeometry
    desk.strip.setGeometry = lambda r: (placed.append(r.getRect()), move(r))
    desk.controller.toolbar.clicked.emit(toolbar.LAYER)
    desk.controller.set_config(desk.saved[-1])  # back from being saved
    desk.strip.refit()
    assert not windows.bars
    assert set(placed) <= {before}
    assert rect(desk.strip) == before
    desk.displays[0] = MAIN  # now it does
    desk.strip.refit()
    assert rect(desk.strip) == before
    assert desk.strip.places._freed == {}


def test_length_follows_the_space_that_was_really_reserved(desk, windows):
    windows.bars[6] = Edge.TOP, Area(0, 0, 1600, 400)  # Qt has not heard of it
    desk.start(layer=Layer.RESERVE)
    assert desk.strip.y() >= 400
    assert desk.strip.y() + desk.strip.height() <= 860
    area = windows.bars[5][1]
    assert area.right - area.left == desk.strip.width() < 64
