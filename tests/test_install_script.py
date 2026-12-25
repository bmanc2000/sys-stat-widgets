"""scripts/install.ps1: its functions, and the runs that change nothing outside the test's folder.

The whole script is only run as a copy whose shortcut folders are redirected, with a stand-in for uv.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from winfo.autostart import SHORTCUT_NAME

SCRIPT = Path(__file__).parent.parent / "scripts" / "install.ps1"
TEXT = SCRIPT.read_text(encoding="utf-8")
POWERSHELL = shutil.which("powershell") or "powershell"
NAME = "Łukasz Иван José"

# Defines the script's functions without running the rest of it.
LOAD = f"""
$ast = [System.Management.Automation.Language.Parser]::ParseFile('{SCRIPT}', [ref]$null, [ref]$null)
$functions = $ast.FindAll({{ $args[0] -is [System.Management.Automation.Language.FunctionDefinitionAst] }}, $true)
foreach ($f in $functions) {{ Invoke-Expression $f.Extent.Text }}
"""


def powershell(tmp_path, body, **env):
    """Run ``body`` with the script's functions; returns the lines it put in $result."""
    harness, out = tmp_path / "harness.ps1", tmp_path / "out.txt"
    end = "[IO.File]::WriteAllLines($env:OUT, [string[]]@($result))"
    harness.write_text("\n".join((LOAD, body, end, "")), encoding="utf-8-sig")
    command = [POWERSHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(harness)]
    done = subprocess.run(command, env={**os.environ, **env, "OUT": str(out)}, capture_output=True, timeout=60)
    assert done.returncode == 0, done.stdout + done.stderr
    return out.read_text(encoding="utf-8-sig").splitlines()


def test_it_parses_in_windows_powershell():
    check = (
        "$errors = $null; "
        f"[void][System.Management.Automation.Language.Parser]::ParseFile('{SCRIPT}', [ref]$null, [ref]$errors); "
        "if ($errors) { $errors | ForEach-Object { $_.Message }; exit 1 }"
    )
    command = [POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", check]
    result = subprocess.run(command, capture_output=True, text=True, check=False, timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr


def test_it_agrees_with_the_app():
    assert TEXT.isascii()  # Windows PowerShell 5.1 reads a file without a byte order mark in the PC's code page
    assert SHORTCUT_NAME in TEXT
    assert "'--quit'" in TEXT
    assert "'--make-shortcut'" in TEXT
    code = [line.split("#")[0] for line in TEXT.splitlines()]
    assert not any("$ErrorActionPreference" in line for line in code)
    (login,) = (line for line in code if "New-WinfoShortcut $Startup" in line)
    assert login.startswith("if ($StartAtLogin ")
    # Everything is fetched and tried before the running winfo is closed.
    assert TEXT.index("tool run --isolated") < TEXT.index("\nClose-Winfo") < TEXT.index("tool install --force")


@pytest.mark.parametrize("page", [437, 850])
def test_uv_folders_with_any_user_name(tmp_path, page):
    folder = tmp_path / NAME
    folder.mkdir()
    body = f"""
    [Console]::OutputEncoding = [Text.Encoding]::GetEncoding({page})
    function Invoke-Uv {{
        & '{sys.executable}' -c "import os, sys; sys.stdout.buffer.write(os.environ['FOLDER'].encode())"
    }}
    $result = @(Get-UvFolders)
    $result += [Console]::OutputEncoding.CodePage
    $result += Test-UvFolder $result[0]
    """
    tools = str(folder / "tools")
    assert powershell(tmp_path, body, FOLDER=tools) == [tools, tools, str(page), "True"]


@pytest.mark.parametrize(
    ("folder", "usable"),
    [
        ("{tmp}/not made yet/tools", True),
        ("{tmp}/Jos├⌐/AppData/tools", False),  # José, read as code page 437
        ("{tmp}/????/tools", False),
        ("", False),
        ("error: something", False),
    ],
)
def test_a_folder_that_can_not_be_right(tmp_path, folder, usable):
    folder = folder.replace("{tmp}", str(tmp_path)).replace("/", os.sep)
    assert powershell(tmp_path, "$result = Test-UvFolder $env:FOLDER", FOLDER=folder) == [str(usable)]


@pytest.mark.parametrize(("session", "found"), [("$mine", ["7"]), ("($mine + 1)", [])])
def test_a_winfo_that_hides_its_path(tmp_path, session, found):
    body = f"""
    $mine = [Diagnostics.Process]::GetCurrentProcess().SessionId
    function Get-Process {{ [pscustomobject]@{{ Id = 7; Path = $null; SessionId = {session} }} }}
    $result = @(Get-UnknownWinfo | ForEach-Object Id)
    """
    assert powershell(tmp_path, body) == found


def run_copy(tmp_path, *arguments, path):
    """Run a copy of the script that keeps its shortcuts in the test's folder, with only ``path`` to find uv on."""
    text = TEXT
    for name in ("Programs", "Startup"):
        line = f"${name} = [Environment]::GetFolderPath('{name}')"
        assert text.count(line) == 1
        text = text.replace(line, f"${name} = '{tmp_path / name}'")
    assert "GetFolderPath" not in text
    copy = tmp_path / "install.ps1"
    copy.write_text(text, encoding="utf-8-sig")
    system = Path(os.environ["SYSTEMROOT"]) / "System32"
    env = {**os.environ, "PATH": os.pathsep.join([*path, str(system)])}
    command = [POWERSHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(copy)]
    done = subprocess.run([*command, *arguments], env=env, capture_output=True, text=True, timeout=60)
    return done.returncode, done.stdout + done.stderr


def test_uninstall_without_uv_removes_the_shortcuts(tmp_path):
    for name in ("Programs", "Startup"):
        (tmp_path / name).mkdir(exist_ok=True)
        (tmp_path / name / SHORTCUT_NAME).touch()
    code, said = run_copy(tmp_path, "-Uninstall", path=[])
    assert code == 1
    assert "still installed" in said
    assert not list(tmp_path.glob(f"*/{SHORTCUT_NAME}"))


@pytest.mark.parametrize(("fails", "message"), [("run", "Nothing was changed"), ("install", "Installing failed")])
def test_an_update_that_fails(tmp_path, fails, message):
    lines = (
        "@echo off",
        'echo %*>>"%~dp0calls.txt"',
        'if "%1"=="--version" (echo uv 9.9.0& exit /b 0)',
        'if "%1 %2 %3"=="tool dir --bin" (echo %~dp0bin& exit /b 0)',
        'if "%1 %2"=="tool dir" (echo %~dp0tools& exit /b 0)',
        f'if "%2"=="{fails}" exit /b 1',
        "exit /b 0",
    )
    (tmp_path / "uv.cmd").write_text("\n".join(lines) + "\n")
    wheel = tmp_path / "winfo-9-py3-none-any.whl"
    wheel.touch()
    code, said = run_copy(tmp_path, "-Wheel", str(wheel), "-NoStart", path=[str(tmp_path)])
    assert code == 1
    assert message in said
    calls = (tmp_path / "calls.txt").read_text()
    assert ("tool install" in calls) == (fails == "install")
