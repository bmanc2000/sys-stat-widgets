import gc
import subprocess
import sys
import threading
import uuid
import weakref
from dataclasses import replace
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QSystemTrayIcon

from sys_stat_widgets import autostart, groups, startup_error, updates
from sys_stat_widgets.cli_tools import app as app_module
from sys_stat_widgets.cli_tools import launcher
from sys_stat_widgets.config import Align, Config, ConfigFile, Design, Edge, GadgetId, Layer, StripConfig
from sys_stat_widgets.groups import next_design
from sys_stat_widgets.model import GpuFigures
from sys_stat_widgets.placement import Display, Rect
from sys_stat_widgets.service import Settings
from sys_stat_widgets.ui import glass as ui_glass
from sys_stat_widgets.ui.settings import Tab
from sys_stat_widgets.ui.tray import Tray, make_icon
from sys_stat_widgets.updates import UpdateState
from sys_stat_widgets.win32.zorder import FullScreen
from tests import fake_pcs


@pytest.fixture
def app(qtbot, monkeypatch):
    monkeypatch.setattr("sys_stat_widgets.sensors.source.WindowsSource", fake_pcs.hybrid_32_threads)
    opened = []
    monkeypatch.setattr(app_module, "open_url", lambda _url: True)
    ConfigFile().save(Config())  # one group, as 0.1.0 made it
    a = app_module.App(opener=opened.append)
    a.opened = opened
    yield a
    a.close()


def test_showing_and_hiding_starts_and_stops_sampling(app):
    app.set_shown(True)
    assert app.controller.strip.isVisible()
    assert app.service.running
    assert app.tray.show_action.text() == "Hide"
    app.tray.show_action.trigger()
    assert not app.controller.strip.isVisible()
    assert not app.service.running
    assert app.tray.show_action.text() == "Show"
    app.tray.activated.emit(QSystemTrayIcon.ActivationReason.Trigger)
    assert app.controller.strip.isVisible()


def test_settings_file_is_made_before_it_is_opened(app):
    app.tray.settings_action.trigger()
    app.settings_window.file_button.click()
    assert app.opened == [app.settings.path]
    assert "[[strips]]" in open(app.settings.path, encoding="utf-8").read()  # noqa: PTH123, SIM115


def test_settings_window_and_strip_follow_each_other(app):
    app.set_shown(True)
    app.controller.settings_requested.emit()
    window = app.settings_window
    assert window.isVisible()
    assert window.performance.gpu.count() > 1
    assert window.performance.network.count() > 1
    window.groups.design.buttons[Design.PANELS].click()
    assert app.controller.strip.width() == 136
    window.groups.transparency.setValue(70)
    assert app.controller.strip.opacity == 0.3
    assert app.settings._save_timer.isActive()  # not for every step of the slider
    app.tray.on_top_action.trigger()
    assert window.groups.layer.buttons[Layer.NORMAL].isChecked()
    saved = Settings().config.strips[0]
    assert (saved.design, saved.opacity, saved.layer) == (Design.PANELS, 0.3, Layer.NORMAL)
    QTest.keyClick(window.groups.map.blocks[0], Qt.Key.Key_Left, Qt.KeyboardModifier.ControlModifier)
    strip = app.controller.strip
    assert strip.x() + strip.width() == strip.screen().availableGeometry().right() + 1 - 24


def test_closing_the_app_saves_and_closes_the_settings_window(app):
    app.open_settings()
    app.open_settings()  # brings the same one forward
    app.settings_window.second_hand.click()
    app.close()
    assert Settings().config.strips[0].second_hand
    assert not app.settings_window.isVisible()


def test_no_installer_starts_after_the_app_has_closed(app, qtbot, monkeypatch, tmp_path):
    gate, started = threading.Event(), []
    monkeypatch.setattr(updates, "latest", lambda: updates.Release("999.0.1", ""))
    monkeypatch.setattr(updates, "download", lambda _release: gate.wait(10) and tmp_path / "install.ps1")
    monkeypatch.setattr(updates, "start", started.append)
    app.updates._installed = True
    app.updates.check()
    qtbot.waitUntil(lambda: app.updates.status().state is UpdateState.AVAILABLE)
    app.updates.update()
    app.close()
    gate.set()
    for thread in threading.enumerate():
        if thread.name == "update":
            thread.join(10)
    QCoreApplication.processEvents()  # where the download is answered
    assert started == []


def test_a_color_that_is_only_tried_is_never_saved(app, qtbot):
    app.settings.save(replace(app.settings.config, color_by_load=True))
    app.set_shown(True)
    app.open_settings()
    pair = app.settings_window.performance.colors.pair
    app.settings_window.show_tab(Tab.PERFORMANCE)
    pair.high.click()
    pair.dialog.setCurrentColor(QColor("#00ff00"))
    assert app.controller.view.colors.pair.high == "#00ff00"
    app.settings.change_strip(replace(app.settings.config.strips[0], opacity=0.3))  # saves everything meanwhile
    app.settings.flush()
    assert Settings().config.color_high == "#ff5a4f"  # what is left if the app crashes now
    app.close()
    saved = Settings().config
    assert (saved.color_high, saved.strips[0].opacity) == ("#ff5a4f", 0.3)


def test_google_is_connected_from_the_settings(app, tmp_path):
    app.open_settings()
    card = app.settings_window.google
    app._ask_for_file = lambda _window: ""  # the user changed their mind
    card.main.click()
    assert card.main.text() == "Choose file"
    path = tmp_path / "client.json"
    path.write_text('{"installed": {"client_id": "1.apps.googleusercontent.com", "client_secret": "s"}}')
    app._ask_for_file = lambda _window: str(path)
    card.main.click()
    assert card.main.text() == "Connect Google Calendar"
    card.main.click()  # no browser: the test replaces it
    assert card.other.text() == "Cancel"
    card.other.click()
    assert card.main.text() == "Connect Google Calendar"


def test_calendar_link_is_added_from_the_settings(app, monkeypatch):
    app.open_settings()
    card = app.settings_window.link
    card.field.setText("http://example.com/calendar.ics")
    card.add_button.click()
    assert "https://" in card.problem.text()
    monkeypatch.setattr(
        "sys_stat_widgets.service.threading.Thread.start", lambda _self: None
    )  # so that nothing is asked
    card.field.setText("https://example.com/calendar.ics")
    card.add_button.click()
    assert not card.cancel_button.isHidden()
    card.cancel_button.click()
    assert not card.add_button.isHidden()


def test_settings_say_what_is_missing(app, monkeypatch):
    app.open_settings()
    app.service._sampler._source.gpu_list = []
    app.service._sampler._list_gpus()
    app.set_shown(True)
    assert "no graphics card" in app.settings_window.groups.gadget_note.text()


def test_layer_from_the_tray_is_saved(app):
    app.set_shown(True)
    app.tray.sync()
    assert app.tray.on_top_action.isChecked()
    app.tray.on_top_action.trigger()
    assert app.settings.config.strips[0].layer is Layer.NORMAL
    assert not app.controller.strip.backing.on_top
    app.tray.on_top_action.trigger()
    assert app.settings.config.strips[0].layer is Layer.TOP


def test_quit(app, qtbot):
    with qtbot.waitSignal(app.tray.quit_requested):
        app.tray.quit_action.trigger()


def test_icon_has_every_size(qapp):
    assert len(make_icon().availableSizes()) == 5
    assert Tray(lambda: True, lambda: True, lambda: True).toolTip() == "sys-stat-widgets"


def test_second_launch_asks_the_first_to_show(qapp, qtbot):
    name = f"sys-stat-widgets-test-{uuid.uuid4().hex}"
    code = (
        "import sys; from PySide6.QtCore import QCoreApplication; "
        "from sys_stat_widgets.cli_tools.app import ensure_single_instance; "
        "app = QCoreApplication([]); sys.exit(0 if ensure_single_instance(app, sys.argv[1]) is None else 3)"
    )
    first = app_module.ensure_single_instance(qapp, name)
    try:
        with qtbot.waitSignal(first.show_requested, timeout=20_000):
            second = subprocess.Popen([sys.executable, "-c", code, name])
            qtbot.waitUntil(lambda: second.poll() is not None, timeout=20_000)
        assert second.returncode == 0
    finally:
        first.close()
    again = app_module.ensure_single_instance(qapp, name)
    assert again is not None
    again.close()


def test_quit_option_ends_the_running_one(qapp, qtbot, monkeypatch):
    first = app_module.ensure_single_instance(qapp)
    try:
        with qtbot.waitSignal(first.quit_requested, timeout=20_000):
            command = [sys.executable, "-m", "sys_stat_widgets.cli_tools.launcher", app_module.QUIT_OPTION]
            second = subprocess.Popen(command)
            qtbot.waitUntil(lambda: second.poll() is not None, timeout=20_000)
        assert second.returncode == 0
    finally:
        first.close()
    monkeypatch.setattr(sys, "argv", ["sys-stat-widgets", app_module.QUIT_OPTION])
    assert app_module._run() == 0  # nothing to end


def test_each_data_folder_has_its_own_instance(monkeypatch, tmp_path):
    names = {app_module.server_name()}
    monkeypatch.setenv("SYS_STAT_WIDGETS_HOME", str(tmp_path / "other"))
    names.add(app_module.server_name())
    monkeypatch.delenv("SYS_STAT_WIDGETS_HOME")
    names.add(app_module.server_name())
    assert len(names) == 3


def test_opening_the_settings_falls_back_to_notepad():
    tried = []

    def no_app(_path):
        raise OSError("no app for .toml")

    app_module.open_file("config.toml", no_app, tried.append)
    assert tried == ["config.toml"]
    app_module.open_file("config.toml", no_app, no_app)  # logged, not raised


def test_failure_while_starting_is_shown(monkeypatch, root_logger):
    def fail():
        raise RuntimeError("no display\nsecond line")

    monkeypatch.setattr(app_module, "_run", fail)
    monkeypatch.setattr(sys, "excepthook", sys.excepthook)
    shown = []
    with pytest.raises(SystemExit) as stop:
        app_module.main(shown.append)
    assert stop.value.code == 1
    assert "RuntimeError: no display" in shown[0]
    assert "second line" not in shown[0]
    assert "sys-stat-widgets.log" in shown[0]


def test_launcher_says_so_when_qt_does_not_load(monkeypatch, root_logger):
    def fail(_name):
        raise ImportError("DLL load failed")

    monkeypatch.setattr(launcher.importlib, "import_module", fail)
    shown = []
    with pytest.raises(SystemExit):
        launcher.main(shown.append)
    assert "DLL load failed" in shown[0]


def test_long_errors_are_shortened():
    assert len(startup_error.startup_message(ValueError("x" * 5000))) < 700


def test_start_at_login_from_tray_and_settings(app, monkeypatch):
    calls = []

    def enable(target, _arguments=""):
        calls.append(target)
        (autostart.startup_dir() / autostart.SHORTCUT_NAME).touch()

    monkeypatch.setattr(autostart, "enable", enable)
    app.open_settings()
    box = app.settings_window.start_at_login
    assert not box.isChecked()
    assert not app.tray.login_action.isChecked()
    app.tray.login_action.trigger()
    assert box.isChecked()
    assert len(calls) == 1
    box.click()
    assert not autostart.is_enabled()
    assert not app.tray.login_action.isChecked()
    monkeypatch.setattr(autostart, "enable", lambda *_: None)  # PowerShell did nothing
    box.click()
    assert not box.isChecked()  # shows how it is


def test_pinning_in_the_strip_is_saved(app):
    app.set_shown(True)
    watched = app.service._watchers
    assert watched == set()
    app.settings.change_strip(StripConfig(design=Design.WIDE), 0)
    assert watched == {app.controller}
    app.controller.pin_toggled.emit("blender")
    assert app.settings.config.pinned_processes == ("blender",)
    assert [p.name for p in app.controller._view.programs.pinned] == ["blender"]
    app.set_shown(False)
    assert watched == set()
    app.close()
    assert Settings().config.pinned_processes == ("blender",)


# --- groups -----------------------------------------------------------------------------------


def make_app(monkeypatch):
    monkeypatch.setattr("sys_stat_widgets.sensors.source.WindowsSource", fake_pcs.hybrid_32_threads)
    a = app_module.App(opener=lambda _path: None)
    a.full = {}  # a full-screen app by the window it was asked for
    a._full_screen_beside = a.full.get
    a._unchanged = lambda _found: True
    return a


@pytest.fixture
def three(qtbot, monkeypatch):
    first, second = groups.first_groups(claude=False)
    third = StripConfig(name="Left", edge=Edge.LEFT, order=(GadgetId.GPU,))
    first = groups.fill((first,), 0, [(g, True) for g in first.order if g is not GadgetId.GPU])[0]
    ConfigFile().save(Config(strips=(first, second, third)))
    a = make_app(monkeypatch)
    a.set_shown(True)
    yield a
    a.close()


def strips_of(a):
    return [c.strip for c in a.controllers]


def names(a):
    return [s.name for s in a.settings.config.strips]


@pytest.mark.parametrize(("height", "edges"), [(1032, [Edge.RIGHT, Edge.RIGHT]), (420, [Edge.LEFT, Edge.RIGHT])])
def test_first_run_makes_groups(qtbot, monkeypatch, height, edges):
    a = make_app(monkeypatch)
    display = Display("main", Rect(0, 0, 1920, height), Rect(0, 0, 1920, height), True)
    a.places._all_displays = lambda: (display,)
    a.set_shown(True)
    try:
        assert names(a) == ["Performance", "Time"]
        assert [s.name for s in Settings().config.strips] == names(a)
        assert all(s.isVisible() for s in strips_of(a))
        # How high they are is known once the graphics card has said how much there is to show.
        qtbot.waitUntil(lambda: not a._just_made, timeout=3000)
        assert [s.edge for s in a.settings.config.strips] == edges
        assert a.service._sampler.gpu_figures
        a.set_shown(False)
        assert not a.service._sampler.gpu_figures
    finally:
        a.close()


def test_settings_of_0_1_0_stay_one_group(app):
    app.set_shown(True)
    assert len(app.controllers) == 1
    assert app.settings.config.strips == Config().strips
    assert app.controller.toolbar.name == ""


def test_every_group_shares_the_services(three):
    assert len(three.controllers) == 3
    assert {c._calendar for c in three.controllers} == {three.calendar}
    assert [c.toolbar.name for c in three.controllers] == ["Performance", "Time", "Left"]
    rects = [s.geometry() for s in strips_of(three)]
    assert not [1 for i, a in enumerate(rects) for b in rects[i + 1 :] if a.intersects(b)]


def test_tray_hides_and_shows_one_group_or_all(three):
    three.tray.sync()
    actions = three.tray.groups_menu.actions()
    assert [(a.text(), a.isChecked()) for a in actions] == [("Performance", True), ("Time", True), ("Left", True)]
    actions[1].trigger()
    assert [s.isVisible() for s in strips_of(three)] == [True, False, True]
    assert [s.visible for s in Settings().config.strips] == [True, False, True]
    three.tray.show_action.trigger()
    assert not any(s.isVisible() for s in strips_of(three))
    assert not three.service.running
    three.tray.show_action.trigger()
    assert [s.isVisible() for s in strips_of(three)] == [True, False, True]
    for n in (0, 2):
        three.tray.groups_menu.actions()[n].trigger()
    assert not three.service.running
    assert three.tray.show_action.text() == "Show"
    three.tray.show_action.trigger()  # none is left, so all come back
    assert all(s.isVisible() for s in strips_of(three))


def test_one_group_alone_from_the_tray_while_all_are_hidden(three):
    three.set_shown(False)
    three.tray.groups_menu.actions()[2].trigger()
    assert [s.isVisible() for s in strips_of(three)] == [False, False, True]


def test_full_screen_hides_the_groups_of_its_display_only(three, monkeypatch):
    left = three.controllers[2]
    monkeypatch.setattr(left.strip, "home", lambda: "other display")
    look, other = three._look_at, three._cover_of(left)  # offscreen windows have no handles to tell them apart
    monkeypatch.setattr(three, "_look_at", lambda cover, _hwnd: look(cover, int(cover is other)))
    three.full[1] = FullScreen("Game", 9, (0, 0, 800, 800), 0)
    three._look_for_full_screen()
    assert [s.isVisible() for s in strips_of(three)] == [True, True, False]
    assert three.service.running
    assert three.tray.show_action.text() == "Hide"
    three.full.clear()
    three._look_for_full_screen()
    assert all(s.isVisible() for s in strips_of(three))


def test_groups_keep_their_windows_when_one_is_deleted_or_made(three):
    before = strips_of(three)
    config = three.settings.config
    three.settings.save(replace(config, strips=groups.delete(config.strips, 0)))
    assert strips_of(three) == before[1:]
    assert not before[0].isVisible()
    three.settings.save(replace(config, strips=groups.add(three.settings.config.strips)))
    assert strips_of(three)[:2] == before[1:]
    assert strips_of(three)[2].size().toTuple() == (1, 1)  # nothing is in it yet


def test_change_with_the_mouse_is_saved_for_that_group(three):
    three.open_settings(1)
    three.controllers[1].toolbar.clicked.emit("design")
    assert [s.design for s in Settings().config.strips] == [Design.PANELS, next_design(Design.PANELS), Design.SLIVER]
    window = three.settings_window
    assert window.groups.group == 1
    assert window.groups.design.buttons[next_design(Design.PANELS)].isChecked()
    three.controllers[2].settings_requested.emit()
    assert window.groups.group == 2


def test_arranging_keeps_a_copy_of_the_settings(app):
    app.set_shown(True)
    app.settings_window or app.open_settings()
    app.settings_window.groups.transparency.setValue(70)
    app.settings.flush()
    before = Path(app.settings.path).read_bytes()
    app.settings_window.groups.arrange.click()
    app.settings_window.groups.notice.yes.click()
    assert names(app) == ["Performance", "Time"]
    assert {s.opacity for s in app.settings.config.strips} == {0.3}
    copies = [p.read_bytes() for p in Path(app.settings.path).parent.glob("config*") if p.name != "config.toml"]
    assert before in copies
    assert len(app.controllers) == 2


def test_nothing_is_arranged_without_a_copy(app, monkeypatch):
    app.open_settings()
    monkeypatch.setattr(app.settings, "keep_copy", lambda: False)
    app.settings_window.arrange_requested.emit()
    assert len(app.controllers) == 1
    assert "could not be copied" in app.settings_window.groups.notice.text.text()


def test_group_dropped_in_the_map_lands_beside_the_others(three):
    three.open_settings()
    drop = three.settings_window.groups._drop
    config = drop(2, "", Edge.RIGHT, 0.0)
    assert config.edge is Edge.RIGHT
    three.controllers[2].config_changed.emit(config)
    three.controllers[2].set_config(config)
    rects = [s.geometry() for s in strips_of(three) if s.isVisible()]
    assert not [1 for i, a in enumerate(rects) for b in rects[i + 1 :] if a.intersects(b)]


def test_keys_in_the_map_change_places_with_a_neighbor(three):
    stacked = tuple(
        replace(s, edge=Edge.RIGHT, display="", align=Align.START, along=0.5) for s in three.settings.config.strips
    )
    three.settings.change(replace(three.settings.config, strips=stacked))
    three.open_settings()
    a, b, c = strips_of(three)
    assert a.y() < b.y() < c.y()
    QTest.keyClick(three.settings_window.groups.map.blocks[2], Qt.Key.Key_Up)
    assert a.y() < c.y() < b.y()
    three.settings.flush()
    assert Settings().config.strips == three.settings.config.strips


@pytest.fixture
def glasses(monkeypatch):
    """The panes of glass that there are. None of them reaches Windows."""
    glasses = set()

    class CountedGlass(ui_glass.native.Glass):
        def create(self):
            self.hwnd = id(self)
            glasses.add(self)
            return True

        def close(self):
            self.hwnd = 0
            glasses.discard(self)

        def __getattribute__(self, name):  # nothing reaches Windows
            own = name in ("create", "close", "hwnd") or name.startswith("__")
            return super().__getattribute__(name) if own else lambda *_: True

    monkeypatch.setattr(ui_glass.native, "Glass", CountedGlass)
    monkeypatch.setattr(ui_glass.native, "window_rect", lambda _hwnd: (10, 20, 60, 90))
    monkeypatch.setattr(ui_glass.native, "available", lambda: True)
    monkeypatch.setattr(ui_glass.Backing, "handle", lambda _self: 5)
    monkeypatch.setattr(ui_glass.zorder, "keep_on_top", lambda *_: None)
    monkeypatch.setattr(ui_glass.messages, "watch_session", lambda *_a, **_k: None)
    monkeypatch.setattr(ui_glass.messages, "watch_display", lambda _hwnd: 0)
    return glasses


def test_a_group_that_is_gone_leaves_nothing(glasses, three, qapp):
    """Neither windows nor glass, which each take memory of Windows, nor the controller that has them."""

    def windows():
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        gc.collect()
        return len(qapp.topLevelWidgets())

    config = three.settings.config
    fourth = StripConfig(name="Fourth", design=Design.WIDE, edge=Edge.LEFT, order=(GadgetId.DRIVES, GadgetId.CPU))
    before, kept = windows(), len(glasses)
    gone = []
    for _ in range(5):
        three.settings.save(replace(config, strips=(*config.strips, fourth)))
        controller = three.controllers[3]
        controller.show_flyout(GadgetId.CPU)
        controller.show_toolbar()
        assert len(glasses) == kept + 3
        gone.append(weakref.ref(controller))
        del controller
        three.settings.save(config)
        assert len(glasses) == kept
        assert not three.service._watchers
    assert windows() == before
    assert [ref() for ref in gone] == [None] * 5
    three.service._tick()  # nobody calls a controller that is gone


def test_groups_are_not_spread_before_the_shown_card_was_asked(qtbot, monkeypatch):
    """How high the gadget is depends on it. A card that may be asleep is only asked once it works."""
    pc = fake_pcs.two_gpus(integrated=0.0, dedicated=0.0)
    pc.samples[0].gpu_engines.clear()
    pc.figures = {fake_pcs.DEDICATED.luid: GpuFigures(temperature=50, clock=1e9)}
    monkeypatch.setattr("sys_stat_widgets.sensors.source.WindowsSource", lambda: pc)
    a = app_module.App(opener=lambda _path: None)
    a._full_screen_beside = lambda _hwnd: None
    try:
        a.set_shown(True)
        qtbot.wait(50)
        a.service._tick()
        assert a._view.reading.gpu.adapter == fake_pcs.DEDICATED
        assert a._just_made  # still waiting
        assert pc.figure_reads == []
        pc.samples[0].gpu_engines[fake_pcs.engine(10, fake_pcs.DEDICATED.luid, 0)] = 60.0
        a.service._tick()
        assert a._view.reading.gpu.figures.temperature == 50
        assert not a._just_made
    finally:
        a.close()


def test_groups_do_not_wait_forever_for_a_card_that_sleeps(qtbot, monkeypatch):
    pc = fake_pcs.two_gpus()
    pc.samples[0].gpu_engines.clear()
    monkeypatch.setattr("sys_stat_widgets.sensors.source.WindowsSource", lambda: pc)
    a = app_module.App(opener=lambda _path: None)
    a._full_screen_beside = lambda _hwnd: None
    try:
        a.set_shown(True)
        assert a._just_made
        a._waits_until = 0.0
        a.service._tick()
        assert not a._just_made
    finally:
        a.close()
