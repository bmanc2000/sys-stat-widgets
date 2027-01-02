import ctypes
from ctypes import wintypes

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QImage

from sys_stat_widgets.config import Theme
from sys_stat_widgets.ui import glass as ui_glass
from sys_stat_widgets.ui.glass import GlassWindow
from sys_stat_widgets.win32 import glass, messages, zorder
from sys_stat_widgets.win32.glass import Shape
from sys_stat_widgets.win32.messages import Event

SWP_NOZORDER = 4


# --- Windows' side ----------------------------------------------------------------------------


def test_older_windows_has_no_glass_and_every_call_is_harmless(monkeypatch):
    monkeypatch.setattr(glass, "FIRST_BUILD", 10**6)
    g = glass.Glass()
    assert not g.create()
    assert not any(
        (g.set_shapes([Shape(0, 0, 9, 9)]), g.move(0, 0, 1, 1), g.place_below(1), g.show(), g.hide(), g.refresh())
    )
    g.close()


def test_transparency_effects_turned_off(monkeypatch):
    monkeypatch.setattr(glass, "effects_enabled", lambda: False)
    assert not glass.available()
    assert not glass.Glass().create()


def test_failure_is_logged_not_raised(monkeypatch, caplog):
    def fail():
        raise OSError("no compositor")

    monkeypatch.setattr(glass, "available", lambda: True)
    monkeypatch.setattr(glass, "_shared", fail)
    g = glass.Glass()
    assert not g.create()
    assert not g.hwnd
    assert "no compositor" in caplog.text


def test_asking_windows_about_effects_fails(monkeypatch, caplog):
    def fail():
        raise OSError("no such class")

    monkeypatch.setattr(glass, "FIRST_BUILD", 0)
    monkeypatch.setattr(glass, "effects_enabled", fail)
    assert not glass.available()
    assert "no such class" in caplog.text


def test_interface_ids():
    assert bytes(glass._IUNKNOWN.data).hex() == "0000000000000000c000000000000046"
    assert bytes(glass._IINSPECTABLE.data).hex() == "e0e286af2db16a4c9c5ad7aa65101e90"


def test_invalid_windows_are_refused():
    assert glass.window_rect(0) is None
    assert not zorder.keep_on_top(0)
    assert not zorder.keep_on_top(0xFFFFFFF0)
    assert not zorder.place_below(0, 0xFFFFFFF0)
    assert not zorder.place_below(0xFFFFFFF0, 0)


def test_colours_of_windows():
    colors = glass.system_colors()
    assert all(0 <= part <= 255 for color in colors for part in color)
    assert colors.window != colors.text


def read(message, wparam=0, lparam=0):
    msg = wintypes.MSG(None, message, wparam, lparam)
    return messages.read_event(ctypes.addressof(msg))


@pytest.mark.parametrize(
    ("message", "wparam", "event"),
    [
        (0x001A, 0, Event.SETTINGS),
        (0x0015, 0, Event.SETTINGS),  # colours, which can come after the news of another contrast theme
        (0x031A, 0, Event.SETTINGS),
        (messages.APP_BAR, 1, Event.SPACE),
        (messages.APP_BAR, 2, None),  # an app went full screen
        (0x007E, 32, Event.RENEW),
        (0x0218, 0x12, Event.AWAKE),
        (0x0218, 0x04, Event.SLEEP),
        (0x0218, 0x0A, None),  # battery
        (0x02B1, 0x8, Event.UNLOCKED),
        (0x02B1, 0x7, Event.LOCKED),
        (0x02B1, 0x5, None),  # logging on
        (0x0215, 0, Event.MOUSE_LOST),
        (messages._taskbar_created(), 0, Event.TASKBAR),
        (0x0200, 0, None),  # mouse
    ],
)
def test_messages(message, wparam, event):
    assert read(message, wparam) is event


def test_moving_is_not_stacking():
    pos = messages._WindowPos(flags=SWP_NOZORDER)
    assert read(0x0047, lparam=ctypes.addressof(pos)) is None
    pos.flags = 0
    assert read(0x0047, lparam=ctypes.addressof(pos)) is Event.STACKED


# --- a window and its glass -------------------------------------------------------------------


class FakeGlass:
    """Stands in for ``win32.glass.Glass`` and keeps what it was asked."""

    allowed = True
    works = True

    def __init__(self):
        self.hwnd = 0
        self.calls = []
        self.below = False

    def create(self):
        self.hwnd = 77 if self.allowed else 0
        self.calls.append("create")
        return self.allowed

    def is_below(self, _content):
        return self.below

    def place_below(self, content):
        self.below = True
        self.calls.append(("below", content))

    def show(self):
        self.calls.append("show")
        return True

    def hide(self):
        self.calls.append("hide")

    def refresh(self):
        self.calls.append("refresh")

    def close(self):
        self.hwnd = 0
        self.below = False
        self.calls.append("close")

    def set_shapes(self, shapes):
        self.calls.append(("shapes", *shapes))
        return self.works

    def move(self, *rect):
        self.calls.append(("move", *rect))
        return self.works


@pytest.fixture
def layers(monkeypatch):
    """A PC where glass works, without real windows."""
    asked = []
    monkeypatch.setattr(ui_glass.native, "Glass", FakeGlass)
    monkeypatch.setattr(ui_glass.native, "window_rect", lambda _hwnd: (10, 20, 60, 90))
    monkeypatch.setattr(ui_glass.native, "available", lambda: FakeGlass.allowed)
    monkeypatch.setattr(FakeGlass, "allowed", True)
    monkeypatch.setattr(ui_glass.zorder, "keep_on_top", lambda _hwnd: asked.append("top"))
    monkeypatch.setattr(ui_glass.zorder, "bring_forward", lambda _hwnd: asked.append("front"))
    monkeypatch.setattr(ui_glass.Backing, "handle", lambda _self: 5)
    monkeypatch.setattr(ui_glass.messages, "watch_session", lambda *_a, **_k: None)
    return asked


@pytest.fixture
def window(qtbot, layers):
    w = GlassWindow("test")
    qtbot.addWidget(w)
    w.resize(40, 60)
    w.set_panes((Shape(0, 0, 40, 60, 10),), 1.5)
    return w


def test_glass_is_made_when_the_window_shows_and_put_below_before_it_is_visible(window):
    calls = window.backing._glass.calls
    assert "create" not in calls
    window.show()
    shape = ("shapes", Shape(0, 0, 60, 90, 15))
    assert calls[-5:] == ["create", shape, ("move", 10, 20, 60, 90), ("below", 5), "show"]


def test_blur_is_refreshed_a_little_after_the_glass_was_made_or_restacked(window, qtbot):
    """Otherwise Windows can go on showing blur of something that is no longer behind it."""
    window.show()
    calls = window.backing._glass.calls
    calls.clear()
    qtbot.waitUntil(lambda: calls == ["refresh"], timeout=2000)
    window.backing._glass.below = False
    window.backing.restack()
    qtbot.waitUntil(lambda: calls == ["refresh", ("below", 5), "refresh"], timeout=2000)


def test_hidden_glass_is_not_refreshed(window):
    window.show()
    window.backing.refresh()
    assert window.backing._glass.calls[-1] == "refresh"
    window.hide()
    window.backing.refresh()
    assert window.backing._glass.calls[-1] == "hide"


def test_unchanged_window_asks_windows_for_nothing(window):
    window.show()
    calls = window.backing._glass.calls
    calls.clear()
    window.backing.follow()
    window.update()
    assert calls == []


def test_glass_hides_with_its_window_and_with_a_concealed_one(window):
    window.show()
    window.hide()
    assert window.backing._glass.calls[-1] == "hide"
    window.show()
    window.conceal(True)
    assert window.backing._glass.calls[-1] == "hide"
    window.conceal(False)
    assert window.backing._glass.calls[-1] == "show"


def test_layer_is_set_again_each_time_the_window_shows(window, layers):
    window.show()
    window.hide()
    window.show()
    assert layers == ["top", "top"]
    window.set_appearance(Theme.DARK, 0.5, True, on_top=False)
    window.hide()
    window.show()
    assert layers == ["top", "top", "front"]  # then it has its own place among the others


def test_blur_can_be_turned_off(window):
    window.show()
    window.set_appearance(Theme.DARK, 0.5, False)
    assert window.backing._glass.calls[-1] == "hide"
    assert not window.backing.missing


def alpha(window):
    image = QImage(window.size(), QImage.Format.Format_ARGB32)
    image.fill(0)
    window.render(image)
    return image.pixelColor(20, 30).alphaF()


class Painted(GlassWindow):
    def paintEvent(self, _event):
        from PySide6.QtGui import QPainter

        self.paint_glass(QPainter(self))


def test_tint_is_stronger_where_windows_does_not_blur(qtbot, layers):
    w = Painted("test")
    qtbot.addWidget(w)
    w.resize(40, 60)
    w.set_panes((Shape(0, 0, 40, 60, 10),))
    w.set_appearance(Theme.DARK, 0.5, True)
    FakeGlass.allowed = False
    w.show()
    assert w.backing.missing
    assert w.backing._glass.calls.count("create") == 1
    assert alpha(w) == pytest.approx(0.7, abs=0.02)
    w.backing.follow()
    assert w.backing._glass.calls.count("create") == 1  # it does not keep trying
    FakeGlass.allowed = True
    w.backing.settings_changed()  # transparency effects were turned on
    assert w.backing.active
    assert alpha(w) == pytest.approx(0.5, abs=0.02)
    FakeGlass.allowed = False
    w.backing.settings_changed()
    assert w.backing.missing


def test_renewing_makes_the_glass_again(window):
    window.show()
    calls = window.backing._glass.calls
    calls.clear()
    window.backing.renew()
    assert calls[:3] == ["hide", "close", "create"]
    assert calls[-1] == "show"
    window.hide()
    window.backing.renew()
    assert not window.backing.active  # not before it is needed


def test_dragging_moves_window_and_glass_in_one_step(window, monkeypatch):
    window.show()
    moved = []
    monkeypatch.setattr(ui_glass.native, "move_together", lambda places: moved.append(places) or True)
    window.drag_to(QPointF(300, 200), QPointF(20, 30))
    ratio = window.screen().devicePixelRatio()
    assert moved == [[(5, 270 * ratio, 155 * ratio, 60, 90), (77, 270 * ratio, 155 * ratio, 60, 90)]]


def test_scaling_change_redoes_the_shapes(window, monkeypatch):
    window.show()
    monkeypatch.setattr(window, "devicePixelRatioF", lambda: 2.0)
    window.event(QEvent(QEvent.Type.DevicePixelRatioChange))
    assert ("shapes", Shape(0, 0, 120, 180, 30)) in window.backing._glass.calls


# --- shadow -----------------------------------------------------------------------------------


@pytest.fixture
def shadowed(qtbot, layers):
    w = GlassWindow("test", shadow=True)
    qtbot.addWidget(w)
    w.setGeometry(300, 200, 100, 60)
    w.set_panes((Shape(0, 0, 100, 60, 10),))
    yield w
    w.close()


def test_shadow_comes_goes_and_moves_with_its_window(shadowed):
    shadow = shadowed.shadow
    assert not shadow.isVisible()
    shadowed.show()
    assert shadow.isVisible()
    assert shadow.geometry().getRect() == (276, 179, 148, 108)
    shadowed.move(400, 200)
    assert shadow.x() == 376
    shadowed.conceal(True)
    assert not shadow.isVisible()
    shadowed.conceal(False)
    assert shadow.isVisible()
    shadowed.hide()
    assert not shadow.isVisible()


def test_shadow_lets_clicks_through_and_fades_out(shadowed):
    shadowed.set_appearance(Theme.DARK, 0.8, True)
    shadowed.show()
    shadow = shadowed.shadow
    assert shadow.windowFlags() & Qt.WindowType.WindowTransparentForInput
    image = QImage(shadow.size(), QImage.Format.Format_ARGB32)
    image.fill(0)
    shadow.render(image, QPoint(), shadow.rect(), shadow.RenderFlag(0))
    middle, edge = (image.pixelColor(x, 54).alphaF() for x in (74, 24))
    assert middle == pytest.approx(0.4 * 0.8, abs=0.01)
    assert edge == pytest.approx(middle / 2, abs=0.01)
    assert image.pixelColor(0, 0).alpha() == 0


# --- after Review 2 ---------------------------------------------------------------------------


def test_what_windows_refused_is_tried_again(window, monkeypatch):
    monkeypatch.setattr(FakeGlass, "works", False)
    window.show()
    calls = window.backing._glass.calls
    monkeypatch.setattr(FakeGlass, "works", True)
    calls.clear()
    window.backing.follow()
    assert [c[0] for c in calls] == ["shapes", "move"]
    calls.clear()
    window.backing.follow()
    assert calls == []


class FakeCom:
    """Counts references, and fails when it gets to one particular call."""

    alive = 0
    fail_at = None
    calls = 0

    def __init__(self):
        FakeCom.alive += 1
        self.pointer = 1

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.release()

    def release(self):
        FakeCom.alive -= 1

    def _count(self):
        FakeCom.calls += 1
        if FakeCom.calls == FakeCom.fail_at:
            raise OSError("device lost")

    def call(self, *_):
        self._count()

    def out(self, *_):
        self._count()
        return FakeCom()

    query = out


def test_nothing_leaks_wherever_making_a_pane_fails(monkeypatch):
    names = ("compositor", "compositor3", "compositor5", "compositor6", "desktop")
    shared = type("Shared", (), {name: FakeCom() for name in names})()
    monkeypatch.setattr(glass, "_shared", lambda: shared)
    failed = 0
    for fail_at in range(1, 60):
        g = glass.Glass()
        g.hwnd, g._children, g._brush = 1, FakeCom(), FakeCom()
        FakeCom.calls, FakeCom.fail_at = 0, None
        before = FakeCom.alive
        FakeCom.fail_at = fail_at
        done = g.set_shapes([Shape(0, 0, 9, 9), Shape(0, 9, 9, 9)])
        failed += not done
        assert FakeCom.alive - before == 2 * len(g._panes)
        FakeCom.fail_at = None
        assert g.set_shapes([Shape(0, 0, 9, 9)] * 2)  # and the next try is complete
        assert FakeCom.alive - before == 4
        FakeCom.calls, FakeCom.fail_at = 0, 1
        assert not g.set_shapes([Shape(0, 0, 9, 9)])
        assert FakeCom.alive - before == 2
        FakeCom.fail_at = None
    assert 10 < failed < 59


def test_closing_ends_the_watch_for_good(qtbot, layers, monkeypatch):
    watched = []
    monkeypatch.setattr(ui_glass.messages, "watch_session", lambda hwnd, on=True: watched.append(on))
    monkeypatch.setattr(ui_glass.messages, "watch_display", lambda _hwnd: 9)
    monkeypatch.setattr(ui_glass.messages, "unwatch_display", lambda h: h and watched.append(h))

    class Watching(GlassWindow):
        watches_display = True

    w = Watching("test")
    qtbot.addWidget(w)
    w.show()
    w.close()
    assert watched == [True, False, 9]
    w.show()
    assert watched == [True, False, 9, True]


def test_a_new_glass_starts_at_full_opacity(monkeypatch):
    g = glass.Glass()
    g._nudged = True
    monkeypatch.setattr(glass, "available", lambda: True)
    monkeypatch.setattr(glass, "_shared", lambda: None)
    monkeypatch.setattr(glass, "_create_window", lambda: 0)
    g.create()
    assert not g._nudged
