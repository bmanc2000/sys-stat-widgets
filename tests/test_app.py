import subprocess
import sys
import uuid

import pytest
from PySide6.QtWidgets import QSystemTrayIcon

from tests import fake_pcs
from winfo import startup_error
from winfo.cli_tools import app as app_module
from winfo.cli_tools import launcher
from winfo.config import Layer
from winfo.ui.tray import Tray, make_icon


@pytest.fixture
def app(qtbot, monkeypatch):
    monkeypatch.setattr("winfo.sensors.source.WindowsSource", fake_pcs.hybrid_32_threads)
    opened = []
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
    assert app.opened == [app.settings.path]
    assert "[[strips]]" in open(app.settings.path, encoding="utf-8").read()  # noqa: PTH123, SIM115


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
    assert Tray(lambda: True, lambda: True).toolTip() == "winfo"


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
