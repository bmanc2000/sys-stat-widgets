"""Full-screen apps, locking, sleep, the display going off, Explorer starting again."""

import ctypes
from ctypes import wintypes

import pytest

from sys_stat_widgets.cli_tools import app as app_module
from sys_stat_widgets.config import Config, ConfigFile, Layer, StripConfig
from sys_stat_widgets.ui.glass import Backing
from sys_stat_widgets.win32 import appbar, messages, zorder
from sys_stat_widgets.win32.messages import Event, Presence
from sys_stat_widgets.win32.zorder import TopWindow, is_full_screen
from tests import fake_pcs
from tests.test_appbar import PretendWindows

MONITOR = (0, 0, 1920, 1080)
FRAMED, BORDERLESS = 0x16CF0000, 0x96000000


def top(rect, style=BORDERLESS, extended=0, window_class="App"):
    return TopWindow(rect, style, extended, window_class)


FULL = top(MONITOR)


@pytest.mark.parametrize(
    ("windows", "covered"),
    [
        ([], False),
        ([FULL], True),
        ([top((-1, -1, 1921, 1081))], True),  # some games
        ([top(MONITOR, FRAMED, window_class="ApplicationFrameWindow")], True),  # a Store app
        ([top((-8, -8, 1928, 1088), FRAMED), FULL], False),  # maximized, with a taskbar that hides itself
        ([top((-8, -8, 1928, 1040), FRAMED)], False),
        ([top(MONITOR, window_class="Progman")], False),
        ([top((0, 1032, 1920, 1080), extended=0x88, window_class="Shell_TrayWnd"), FULL], True),
        ([top(MONITOR, window_class="XamlExplorerHostIslandWindow")], False),  # Alt+Tab
        ([top(MONITOR, extended=0x80028)], False),  # an overlay that lets clicks through
        ([top(MONITOR, extended=0x80008)], False),
        ([top((100, 100, 500, 400), FRAMED), FULL], False),  # the user went to another window
        ([top((100, 100, 500, 400), FRAMED, extended=0x8), FULL], True),  # picture in picture
        ([top((1912, -8, 3848, 1048), FRAMED), FULL], True),  # maximized on the next display
        ([top((1920, 0, 3840, 1080)), top((1, 1, 900, 900), FRAMED)], False),  # full screen on the next display
        ([top((2000, 50, 2500, 900), FRAMED), FULL], True),  # working there while a video plays here
    ],
)
def test_what_counts_as_full_screen(windows, covered):
    assert bool(is_full_screen(windows, MONITOR)) == covered


MAXIMIZED = FRAMED | 0x01000000


@pytest.mark.parametrize(
    ("window", "taskbar", "covered"),
    [
        (top(MONITOR, MAXIMIZED), False, False),  # draws its own title bar, maximized
        (top(MONITOR, 0x17040000), False, False),  # the same without a caption style
        (top(MONITOR, FRAMED), False, False),
        (top(MONITOR, MAXIMIZED), True, False),
        (top(MONITOR, BORDERLESS), False, True),
        (top(MONITOR, BORDERLESS | 0x01000000), False, True),  # a browser that went full screen while maximized
        (top(MONITOR, FRAMED), True, True),  # a Store app
    ],
)
def test_maximized_is_not_full_screen(window, taskbar, covered):
    assert bool(is_full_screen([window, FULL], MONITOR, taskbar=taskbar)) == covered


def test_looking_at_the_real_windows():
    assert zorder.full_screen_beside(0) is None
    assert isinstance(zorder.full_screen_beside(0xFFFFFF0), zorder.FullScreen | None)
    gone = zorder.FullScreen("App", 0xFFFFFF0, MONITOR, 0)
    assert not zorder.unchanged(gone)


# --- messages ---------------------------------------------------------------------------------


def power(state, guid=messages._DISPLAY_STATE):
    setting = messages._PowerSetting(guid, 4, state)
    msg = wintypes.MSG(None, 0x0218, 0x8013, ctypes.addressof(setting))
    return messages.read_event(ctypes.addressof(msg))


def test_display_going_off_and_on(monkeypatch):
    monkeypatch.setattr(messages, "_is_remote", lambda: False)
    assert [power(state) for state in (0, 1, 2)] == [Event.DISPLAY_OFF, Event.DISPLAY_ON, Event.DISPLAY_ON]
    assert power(0, (ctypes.c_ubyte * 16)()) is None
    monkeypatch.setattr(messages, "_is_remote", lambda: True)
    assert power(0) is None  # someone works on this PC from another one


def test_presence():
    p = Presence()
    for event in (Event.DISPLAY_OFF, Event.LOCKED, Event.SLEEP):
        p.note(event)
    p.note(Event.AWAKE)
    p.note(Event.DISPLAY_ON)
    assert p.away  # still locked
    p.note(Event.UNLOCKED)
    assert not p.away
    p.note(Event.LOCKED)
    p.note(Event.STACKED)
    assert p.away
    p.seen()
    assert not p.away


# --- the app ----------------------------------------------------------------------------------


@pytest.fixture
def app(qtbot, monkeypatch):
    monkeypatch.setattr("sys_stat_widgets.sensors.source.WindowsSource", fake_pcs.hybrid_32_threads)
    ConfigFile().save(Config())  # one group, as 0.1.0 made it
    a = app_module.App()
    a.full = ""
    a._full_screen_beside = lambda _hwnd: a.full
    a.same = True
    a._unchanged = lambda _found: a.same
    a.set_shown(True)
    yield a
    a.close()


def visible(app):
    return app.controller.strip.isVisible()


@pytest.mark.parametrize(
    ("away", "back"),
    [(Event.LOCKED, Event.UNLOCKED), (Event.SLEEP, Event.AWAKE), (Event.DISPLAY_OFF, Event.DISPLAY_ON)],
)
def test_nothing_is_sampled_while_nobody_can_see_it(app, qtbot, away, back):
    views = []
    app.service.updated.connect(views.append)
    app.controller.strip.noticed(away)
    assert not app.service.running
    qtbot.wait(20)
    assert not app.service.running
    assert visible(app)
    app.controller.strip.noticed(back)
    qtbot.waitUntil(lambda: app.service.running, timeout=1000)
    assert len(views) == 1  # at once, so nothing old is on show


def test_a_hidden_strip_stays_hidden_after_unlocking(app, qtbot):
    app.controller.strip.noticed(Event.LOCKED)
    app.set_shown(False)
    app.controller.strip.noticed(Event.UNLOCKED)
    qtbot.wait(20)
    assert not visible(app)
    assert not app.service.running


def test_a_pointer_on_the_strip_shows_that_someone_is_there(app, qtbot):
    app.controller.strip.noticed(Event.DISPLAY_OFF)
    qtbot.wait(20)
    app.controller.strip.pointed_at.emit(None)
    assert app.service.running


def test_full_screen_hides_the_strip_until_it_ends(app, qtbot):
    app._covered_timer.setInterval(20)
    app.full = "Game"
    app.service._tick()
    assert not visible(app)
    assert not app.service.running
    assert app.shown
    assert app.tray.show_action.text() == "Show"
    app.controller.strip.noticed(Event.LOCKED)
    qtbot.wait(20)
    assert not app._covered_timer.isActive()
    app.controller.strip.noticed(Event.UNLOCKED)
    qtbot.wait(60)
    assert not visible(app)
    app.full = ""
    qtbot.waitUntil(lambda: visible(app), timeout=1000)
    assert app.service.running
    assert not app._covered_timer.isActive()


def test_hiding_and_showing_during_full_screen(app, qtbot):
    app._covered_timer.setInterval(20)
    app.full = "Game"
    app.service._tick()
    app.set_shown(False)
    app.full = ""
    qtbot.wait(60)
    assert not visible(app)
    app.set_shown(True)
    qtbot.waitUntil(lambda: visible(app), timeout=1000)
    app.full = "Game"
    app.set_shown(False)
    app.set_shown(True)
    assert not visible(app)  # found while showing it


@pytest.mark.parametrize("ask", [lambda a: a.tray.show_action.trigger(), lambda a: a.set_shown(True)])
def test_show_overrules_a_wrong_full_screen_match_until_that_window_changes(app, qtbot, ask):
    app.full = "Editor"
    app.service._tick()
    ask(app)
    assert visible(app)
    assert app.service.running
    assert app.tray.show_action.text() == "Hide"
    app.service._tick()
    assert visible(app)
    app.full = ""  # another window in front of it
    app.service._tick()
    app.full = "Editor"
    app.service._tick()
    assert visible(app)
    app.full, app.same = "", False  # it left that shape
    app.service._tick()
    app.full = "Editor"
    app.service._tick()
    assert not visible(app)
    ask(app)
    app.full = "Game"  # another one
    app.service._tick()
    assert not visible(app)


@pytest.mark.parametrize("full", ["", "Game"])
def test_show_ends_an_absence_whose_end_was_missed(app, qtbot, full):
    app._covered_timer.setInterval(20)
    app.full = full
    app.service._tick()
    app.controller.strip.noticed(Event.LOCKED)  # and no unlock arrives
    qtbot.wait(20)
    app.set_shown(True)
    assert not app.presence.away
    assert visible(app)
    assert app.service.running


@pytest.fixture
def reserving(app, monkeypatch):
    windows = PretendWindows()
    app.windows = windows
    app.appbars._windows = windows
    monkeypatch.setattr(windows, "display_at", lambda _x, _y: appbar.Area(0, 0, 800, 800))
    monkeypatch.setattr(windows, "work", lambda *_a, **_k: appbar.Area(0, 0, 800, 800))
    monkeypatch.setattr(Backing, "handle", lambda _self: 5)
    monkeypatch.setattr(Backing, "follow", lambda _self: None)
    monkeypatch.setattr("sys_stat_widgets.ui.glass.messages.watch_session", lambda *_a, **_k: None)
    monkeypatch.setattr("sys_stat_widgets.ui.glass.messages.watch_display", lambda *_a, **_k: 0)
    app.settings.change(Config(strips=(StripConfig(layer=Layer.RESERVE),)))
    assert windows.bars
    return app


def test_space_stays_reserved_during_full_screen(reserving):
    reserving.full = "Game"
    reserving.service._tick()
    assert not visible(reserving)
    assert reserving.windows.bars
    reserving.controller.strip.refit()
    assert reserving.windows.bars
    reserving.close()
    assert not reserving.windows.bars


def test_hiding_during_full_screen_gives_the_space_back(reserving):
    reserving.full = "Game"
    reserving.service._tick()
    reserving.set_shown(False)
    assert not reserving.windows.bars


def test_space_is_reserved_again_after_explorer_started_again(reserving, qtbot):
    reserving.windows.bars.clear()  # the new Explorer knows of none
    reserving.windows.sent.clear()
    reserving.controller.strip.noticed(Event.TASKBAR)
    qtbot.waitUntil(lambda: bool(reserving.windows.bars), timeout=1000)
    reserving.controller.strip.noticed(Event.TASKBAR)  # also sent when the scaling changes: then it still knows
    qtbot.wait(20)
    assert reserving.windows.bars


def test_space_is_reserved_for_a_new_window(reserving, qtbot, monkeypatch):
    from PySide6.QtCore import QEvent

    monkeypatch.setattr(Backing, "handle", lambda _self: 6)
    reserving.controller.strip.event(QEvent(QEvent.Type.WinIdChange))
    qtbot.waitUntil(lambda: list(reserving.windows.bars) == [6], timeout=1000)


def test_nothing_is_reserved_without_gadgets(reserving):
    from sys_stat_widgets.config import GadgetId

    reserving.settings.change(Config(strips=(StripConfig(layer=Layer.RESERVE, hidden=tuple(GadgetId)),)))
    assert not reserving.windows.bars
