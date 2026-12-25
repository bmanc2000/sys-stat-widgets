"""The Startup shortcut. conftest.py points the Startup folder at a temporary one."""

import subprocess
import sys
from pathlib import Path

import pytest
from PySide6.QtGui import QIcon

from winfo import autostart


def test_startup_folder(monkeypatch, tmp_path):
    assert autostart.startup_dir() == tmp_path / "Startup"
    monkeypatch.delenv("WINFO_STARTUP_DIR")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    assert autostart.startup_dir() == tmp_path / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def test_a_real_shortcut_in_a_folder_with_a_quote(monkeypatch, tmp_path):
    folder = tmp_path / "it's Startup"
    folder.mkdir()
    monkeypatch.setenv("WINFO_STARTUP_DIR", str(folder))
    assert not autostart.is_enabled()
    autostart.set_enabled(True)
    assert autostart.is_enabled()
    data = (folder / "winfo.lnk").read_bytes()
    assert "winfo.ico".encode("utf-16-le") in data
    autostart.set_enabled(False)
    autostart.set_enabled(False)  # already gone
    assert not autostart.is_enabled()


@pytest.mark.parametrize(
    "error", [subprocess.TimeoutExpired("powershell", 15), subprocess.CalledProcessError(1, "x", stderr=b"denied")]
)
def test_failure_is_logged_not_raised(monkeypatch, caplog, error):
    def fail(command, **kwargs):
        assert kwargs["timeout"] == autostart.POWERSHELL_TIMEOUT_S
        assert Path(command[0]).is_absolute()
        assert "-ExecutionPolicy" not in command
        raise error

    monkeypatch.setattr(autostart.subprocess, "run", fail)
    autostart.set_enabled(True)
    assert "Start at login" in caplog.text
    assert not autostart.is_enabled()


def test_what_is_started(monkeypatch, tmp_path):
    monkeypatch.setattr(autostart.shutil, "which", lambda _name: None)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "python.exe"))
    (tmp_path / "pythonw.exe").touch()
    assert autostart.launch_target() == (tmp_path / "pythonw.exe", "-m winfo.cli_tools.launcher")
    (tmp_path / "winfo.exe").touch()
    assert autostart.launch_target() == (tmp_path / "winfo.exe", "")


def test_icon_file(qapp):
    assert {s.width() for s in QIcon(str(autostart.ICON)).availableSizes()} == {16, 24, 32, 48, 64, 128, 256}
