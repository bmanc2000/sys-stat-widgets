"""scripts/install.ps1 is only checked here, never run."""

import subprocess
from pathlib import Path

from winfo.autostart import ICON, SHORTCUT_NAME, _powershell

SCRIPT = Path(__file__).parent.parent / "scripts" / "install.ps1"
TEXT = SCRIPT.read_text(encoding="utf-8")


def test_it_parses_in_windows_powershell():
    check = (
        "$errors = $null; "
        f"[void][System.Management.Automation.Language.Parser]::ParseFile('{SCRIPT}', [ref]$null, [ref]$errors); "
        "if ($errors) { $errors | ForEach-Object { $_.Message }; exit 1 }"
    )
    command = [str(_powershell()), "-NoProfile", "-NonInteractive", "-Command", check]
    result = subprocess.run(command, capture_output=True, text=True, check=False, timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr


def test_it_agrees_with_the_app():
    assert TEXT.isascii()  # Windows PowerShell 5.1 reads a file without a byte order mark in the PC's code page
    assert SHORTCUT_NAME in TEXT
    assert ICON.name in TEXT
    assert "'--quit'" in TEXT
    code = [line.split("#")[0] for line in TEXT.splitlines()]
    assert not any("$ErrorActionPreference" in line for line in code)
    (login,) = (line for line in code if "New-WinfoShortcut $Startup" in line)
    assert login.startswith("if ($StartAtLogin)")
