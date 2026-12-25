import subprocess
import sys
import uuid

import pytest
from PySide6.QtWidgets import QSystemTrayIcon

from tests import fake_pcs
from winfo import autostart, startup_error
from winfo.cli_tools import app as app_module
from winfo.cli_tools import launcher
from winfo.config import Design, Edge, Layer, StripConfig
from winfo.service import Settings
from winfo.ui.tray import Tray, make_icon


@pytest.fixture
def app(qtbot, monkeypatch):
    monkeypatch.setattr("winfo.sensors.source.WindowsSource", fake_pcs.hybrid_32_threads)
    opened = []
    monkeypatch.setattr(app_module, "open_url", lambda _url: True)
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
    assert window.gpu.count() > 1
    assert window.network.count() > 1
    window.designs[Design.PANELS].click()
    assert app.controller.strip.width() == 136
    window.transparency.setValue(70)
    assert app.controller.strip.opacity == 0.3
    assert app.settings._save_timer.isActive()  # not for every step of the slider
    app.tray.on_top_action.trigger()
    assert window.layer.buttons[Layer.BEHIND].isChecked()
    saved = Settings().config.strips[0]
    assert (saved.design, saved.opacity, saved.layer) == (Design.PANELS, 0.3, Layer.BEHIND)
    window.edge.buttons[Edge.FLOAT].click()
    strip = app.controller.strip
    assert strip.x() + strip.width() == strip.screen().availableGeometry().right() + 1 - 24


def test_closing_the_app_saves_and_closes_the_settings_window(app):
    app.open_settings()
    app.open_settings()  # brings the same one forward
    app.settings_window.second_hand.click()
    app.close()
    assert Settings().config.strips[0].second_hand
    assert not app.settings_window.isVisible()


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
    monkeypatch.setattr("winfo.service.threading.Thread.start", lambda _self: None)  # so that nothing is asked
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
    assert "no graphics card" in app.settings_window.gadget_note.text()


def test_layer_from_the_tray_is_saved(app):
    app.set_shown(True)
    app.tray.sync()
    assert app.tray.on_top_action.isChecked()
    app.tray.on_top_action.trigger()
    assert app.settings.config.strips[0].layer is Layer.BEHIND
    assert not app.controller.strip.backing.on_top
    app.tray.on_top_action.trigger()
    assert app.settings.config.strips[0].layer is Layer.TOP


def test_quit(app, qtbot):
    with qtbot.waitSignal(app.tray.quit_requested):
        app.tray.quit_action.trigger()


def test_icon_has_every_size(qapp):
    assert len(make_icon().availableSizes()) == 5
    assert Tray(lambda: True, lambda: True, lambda: True).toolTip() == "winfo"


def test_second_launch_asks_the_first_to_show(qapp, qtbot):
    name = f"winfo-test-{uuid.uuid4().hex}"
    code = (
        "import sys; from PySide6.QtCore import QCoreApplication; "
        "from winfo.cli_tools.app import ensure_single_instance; "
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
            command = [sys.executable, "-m", "winfo.cli_tools.launcher", app_module.QUIT_OPTION]
            second = subprocess.Popen(command)
            qtbot.waitUntil(lambda: second.poll() is not None, timeout=20_000)
        assert second.returncode == 0
    finally:
        first.close()
    monkeypatch.setattr(sys, "argv", ["winfo", app_module.QUIT_OPTION])
    assert app_module._run() == 0  # nothing to end


def test_each_data_folder_has_its_own_instance(monkeypatch, tmp_path):
    names = {app_module.server_name()}
    monkeypatch.setenv("WINFO_HOME", str(tmp_path / "other"))
    names.add(app_module.server_name())
    monkeypatch.delenv("WINFO_HOME")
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
    assert "winfo.log" in shown[0]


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
    app.settings.change_strip(StripConfig(design=Design.WIDE))
    assert watched == {app.controller}
    app.controller.pin_toggled.emit("blender")
    assert app.settings.config.pinned_processes == ("blender",)
    assert [p.name for p in app.controller._view.programs.pinned] == ["blender"]
    app.set_shown(False)
    assert watched == set()
    app.close()
    assert Settings().config.pinned_processes == ("blender",)
