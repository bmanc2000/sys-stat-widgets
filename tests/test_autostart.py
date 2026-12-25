"""The Startup shortcut. conftest.py points the Startup folder at a temporary one."""

import os
import subprocess
import sys

import pytest
from PySide6.QtGui import QIcon

from sys_stat_widgets import autostart
from sys_stat_widgets.cli_tools import launcher

# Shell.Application, unlike WScript.Shell, reads any file name.
_READ = (
    "$ErrorActionPreference = 'Stop'; "
    "$item = (New-Object -ComObject Shell.Application).NameSpace($env:FOLDER).ParseName('sys-stat-widgets.lnk'); "
    "$s = $item.GetLink; $icon = ''; [void]$s.GetIconLocation([ref]$icon); "
    "[IO.File]::WriteAllLines($env:OUT, [string[]]($s.Path, $s.Arguments, $s.WorkingDirectory, $s.Description))"
)


def read_shortcut(folder, tmp_path):
    """Target, arguments, working folder and description, as Windows reads them."""
    out = tmp_path / "shortcut.txt"
    command = ["powershell", "-NoProfile", "-NonInteractive", "-Command", _READ]
    env = {**os.environ, "FOLDER": str(folder), "OUT": str(out)}
    subprocess.run(command, env=env, check=True, capture_output=True, timeout=60)
    return out.read_text(encoding="utf-8-sig").splitlines()


def test_startup_folder(monkeypatch, tmp_path):
    assert autostart.startup_dir() == tmp_path / "Startup"
    monkeypatch.delenv("SYS_STAT_WIDGETS_STARTUP_DIR")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    assert autostart.startup_dir() == tmp_path / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


@pytest.mark.parametrize("name", ["it's Startup", "Łukasz Иван José"])
def test_a_real_shortcut(monkeypatch, tmp_path, name):
    folder = tmp_path / name
    folder.mkdir()
    target = folder / "sys-stat-widgets.exe"
    target.touch()
    monkeypatch.setenv("SYS_STAT_WIDGETS_STARTUP_DIR", str(folder))
    monkeypatch.setattr(autostart, "launch_target", lambda: (target, "-m sys-stat-widgets"))
    assert not autostart.is_enabled()
    autostart.set_enabled(True)
    assert autostart.is_enabled()
    assert read_shortcut(folder, tmp_path) == [str(target), "-m sys-stat-widgets", str(folder), "Desktop gadget strip"]
    assert "sys-stat-widgets.ico".encode("utf-16-le") in (folder / "sys-stat-widgets.lnk").read_bytes()
    autostart.set_enabled(False)
    autostart.set_enabled(False)  # already gone
    assert not autostart.is_enabled()


def test_failure_is_logged_not_raised(monkeypatch, caplog, tmp_path):
    monkeypatch.setenv("SYS_STAT_WIDGETS_STARTUP_DIR", str(tmp_path / "no such folder"))
    autostart.set_enabled(True)
    assert "Start at login" in caplog.text
    assert not autostart.is_enabled()


@pytest.mark.parametrize(("folder", "code"), [("made", 0), ("no such folder", 1)])
def test_the_installer_has_shortcuts_made(monkeypatch, tmp_path, root_logger, folder, code):
    (tmp_path / "made").mkdir()
    target = tmp_path / "sys-stat-widgets.exe"
    target.touch()
    monkeypatch.setattr(autostart, "launch_target", lambda: (target, ""))
    monkeypatch.setattr(sys, "argv", ["sys-stat-widgets", "--make-shortcut", str(tmp_path / folder)])
    monkeypatch.setattr(launcher.importlib, "import_module", lambda _name: pytest.fail("Qt is not needed"))
    with pytest.raises(SystemExit) as ended:
        launcher.main()
    assert ended.value.code == code
    assert (tmp_path / folder / "sys-stat-widgets.lnk").exists() == (code == 0)


def test_what_is_started(monkeypatch, tmp_path):
    monkeypatch.setattr(autostart.shutil, "which", lambda _name: None)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "python.exe"))
    (tmp_path / "pythonw.exe").touch()
    assert autostart.launch_target() == (tmp_path / "pythonw.exe", "-m sys_stat_widgets.cli_tools.launcher")
    (tmp_path / "sys-stat-widgets.exe").touch()
    assert autostart.launch_target() == (tmp_path / "sys-stat-widgets.exe", "")


def test_icon_file(qapp):
    assert {s.width() for s in QIcon(str(autostart.ICON)).availableSizes()} == {16, 24, 32, 48, 64, 128, 256}
