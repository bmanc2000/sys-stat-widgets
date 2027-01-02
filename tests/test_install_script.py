"""scripts/install.ps1: its functions, and the runs that change nothing outside the test's folder.

The whole script is only run as a copy whose shortcut folders are redirected, with a stand-in for uv.
"""

import functools
import os
import shutil
import subprocess
import sys
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from sys_stat_widgets.autostart import SHORTCUT_NAME

SCRIPT = Path(__file__).parent.parent / "scripts" / "install.ps1"
TEXT = SCRIPT.read_text(encoding="utf-8")
POWERSHELL = shutil.which("powershell") or "powershell"
PWSH = shutil.which("pwsh")
SHELLS = [POWERSHELL, pytest.param(PWSH, marks=pytest.mark.skipif(not PWSH, reason="no PowerShell 7"))]
NAME = "Łukasz Иван José"
VERSION = "9.8.7"
WHEEL_NAME = f"sys_stat_widgets-{VERSION}-py3-none-any.whl"
RELEASE = f"https://github.com/bmanc2000/sys-stat-widgets/releases/download/v{VERSION}/{WHEEL_NAME}"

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
    (login,) = (line for line in code if "New-AppShortcut $Startup" in line)
    assert login.strip().startswith("if ($StartAtLogin ")
    # Everything is fetched and tried before the running sys-stat-widgets is closed.
    assert TEXT.index("tool run --isolated") < TEXT.index("\n        Close-App\n") < TEXT.index("tool install --force")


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
def test_an_app_that_hides_its_path(tmp_path, session, found):
    body = f"""
    $mine = [Diagnostics.Process]::GetCurrentProcess().SessionId
    function Get-Process {{ [pscustomobject]@{{ Id = 7; Path = $null; SessionId = {session} }} }}
    $result = @(Get-UnknownApp | ForEach-Object Id)
    """
    assert powershell(tmp_path, body) == found


@pytest.mark.parametrize(
    ("function", "name", "path"),
    [
        ("Get-AppProcess", "pythonw", "C:\\tools\\app\\pythonw.exe"),
        ("Get-StatusLineProcess", "sys-stat-widgets-statusline", "C:\\bin\\sys-stat-widgets-statusline.exe"),
        ("Get-FormerProcess", "winfo-statusline", "C:\\bin\\winfo-statusline.exe"),
    ],
)
def test_a_program_that_ends_while_it_is_looked_at(tmp_path, function, name, path):
    """Its path can be read once, and is gone after that."""
    body = f"""
    $Installed = 'C:\\tools\\app'; $Former = 'C:\\tools\\winfo'; $Bin = 'C:\\bin'
    $Command = 'C:\\bin\\sys-stat-widgets.exe'
    function Get-Process {{
        $ending = [pscustomobject]@{{ Id = 7; Name = '{name}'; Reads = 0 }}
        $ending | Add-Member ScriptProperty Path {{ $this.Reads++; if ($this.Reads -eq 1) {{ '{path}' }} }} -PassThru
    }}
    $result = @({function} | ForEach-Object Id)
    $result += $Error.Count
    """
    assert powershell(tmp_path, body) == ["7", "0"]


def test_it_leaves_the_session_alone():
    assert TEXT.count("'__VERSION__'") == 1  # the release workflow puts the version there
    code = "\n".join(line.split("#")[0] for line in TEXT.splitlines())
    for word in ("$script:", "$global:", "$PSScriptRoot"):
        assert word not in code
    assert code.count("exit 1") == 1  # only for a script that runs from a file
    assert "if ($File) { exit 1 }" in code


def copy_of_the_script(tmp_path, version=None):
    """A copy that keeps its shortcuts in the test's folder, as a release's script if ``version`` is given."""
    text = TEXT
    if version:
        text = text.replace("__VERSION__", version)
    for name in ("Programs", "Startup"):
        line = f"${name} = [Environment]::GetFolderPath('{name}')"
        assert text.count(line) == 1
        text = text.replace(line, f"${name} = '{tmp_path / name}'")
    assert "GetFolderPath" not in text
    # Programs that hide their path are looked for on the whole PC, where a test that runs beside this one may have its
    # stand-in just ending. What is done about them has a test of its own.
    hidden = "Get-Process sys-stat-widgets, winfo "
    assert text.count(hidden) == 1
    text = text.replace(hidden, "Get-Process no-such-program ")
    copy = tmp_path / "install.ps1"
    copy.write_text(text, encoding="ascii")
    return copy


def run(tmp_path, script, *arguments, path, shell=POWERSHELL):
    """Run a script file, with only ``path`` to find uv on."""
    system = Path(os.environ["SYSTEMROOT"]) / "System32"
    env = {**os.environ, "PATH": os.pathsep.join([*path, str(system)])}
    if shell == PWSH:
        env.pop("PSModulePath", None)
    command = [shell, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(script)]
    done = subprocess.run([*command, *arguments], env=env, capture_output=True, text=True, timeout=90)
    return done.returncode, done.stdout + done.stderr


def run_copy(tmp_path, *arguments, path, version=None):
    return run(tmp_path, copy_of_the_script(tmp_path, version), *arguments, path=path)


def stand_in_for_uv(tmp_path, fails="nothing", installs=None):
    """A uv that writes down how it was called, and whether Claude Code could start the app's status line meanwhile.

    ``installs``: a program that "tool install" puts in place.
    """
    install = []
    if installs:
        scripts = "%~dp0tools\\sys-stat-widgets\\Scripts"
        install = [
            f'if "%2"=="install" mkdir "{scripts}" 2>nul',
            f'if "%2"=="install" copy /y "{installs}" "{scripts}\\sys-stat-widgets.exe" >nul',
        ]
    lines = (
        "@echo off",
        'echo %*>>"%~dp0calls.txt"',
        'if exist "%~dp0bin\\sys-stat-widgets-statusline.exe" echo status line can start>>"%~dp0calls.txt"',
        'if "%1"=="--version" (echo uv 9.9.0& exit /b 0)',
        'if "%1 %2 %3"=="tool dir --bin" (echo %~dp0bin& exit /b 0)',
        'if "%1 %2"=="tool dir" (echo %~dp0tools& exit /b 0)',
        f'if "%2"=="{fails}" exit /b 1',
        *install,
        "exit /b 0",
    )
    (tmp_path / "uv.cmd").write_text("\n".join(lines) + "\n")


def calls(tmp_path):
    return (tmp_path / "calls.txt").read_text()


@pytest.fixture(scope="module")
def program(tmp_path_factory):
    """A program without a window that does nothing and succeeds, to stand in for the installed sys-stat-widgets."""
    return compiled(tmp_path_factory, "return 0;")


@pytest.fixture(scope="module")
def slow_program(tmp_path_factory):
    """One that runs for as many seconds as it is told."""
    return compiled(tmp_path_factory, "System.Threading.Thread.Sleep(1000 * int.Parse(a[0])); return 0;")


def compiled(tmp_path_factory, code):
    exe = tmp_path_factory.mktemp("program") / "program.exe"
    make = (
        f"Add-Type -TypeDefinition 'public static class P {{ public static int Main(string[] a) {{ {code} }} }}' "
        f"-OutputAssembly '{exe}' -OutputType WindowsApplication"
    )
    command = [POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", make]
    env = {k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"}
    subprocess.run(command, env=env, check=True, capture_output=True, timeout=60)
    return exe


@pytest.mark.parametrize("seconds", [1, 60])  # ends by itself, or hangs
@pytest.mark.parametrize(
    ("fails", "arguments", "stays"),
    [("nothing", ["-NoStart"], True), ("install", ["-NoStart"], True), ("nothing", ["-Uninstall"], False)],
)
def test_a_status_line_that_runs(tmp_path, program, slow_program, seconds, fails, arguments, stays):
    stand_in_for_uv(tmp_path, fails, installs=program)
    (tmp_path / "sys_stat_widgets-9-py3-none-any.whl").touch()
    (tmp_path / "bin").mkdir()
    line = tmp_path / "bin" / "sys-stat-widgets-statusline.exe"
    shutil.copy(slow_program, line)
    running = subprocess.Popen([line, str(seconds)])
    try:
        code, said = run_copy(tmp_path, *arguments, path=[str(tmp_path)])
        assert running.poll() is not None
    finally:
        running.kill()
        running.wait()
    assert code == (1 if fails == "install" else 0), said
    called = calls(tmp_path).splitlines()
    step = next(i for i, c in enumerate(called) if c.startswith(("tool install", "tool uninstall")))
    assert "status line can start" in called  # until then
    assert "status line can start" not in called[step:]
    assert [p.name for p in (tmp_path / "bin").iterdir()] == ([line.name] if stays else [])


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
    stand_in_for_uv(tmp_path, fails)
    wheel = tmp_path / "sys_stat_widgets-9-py3-none-any.whl"
    wheel.touch()
    code, said = run_copy(tmp_path, "-Wheel", str(wheel), "-NoStart", path=[str(tmp_path)])
    assert code == 1
    assert message in said
    assert ("tool install" in calls(tmp_path)) == (fails == "install")
    assert ("sys-stat-widgets is not installed now" in said) == (fails == "install")
    if fails == "install":
        again = f'powershell -ExecutionPolicy Bypass -File "{tmp_path / "install.ps1"}" -Wheel "{wheel}" -NoStart'
        assert again in said.replace("\n", "")


def test_a_failed_update_that_leaves_the_app_there(tmp_path, program):
    stand_in_for_uv(tmp_path, "install", installs=program)
    (tmp_path / "tools" / "sys-stat-widgets" / "Scripts").mkdir(parents=True)
    shutil.copy(program, tmp_path / "tools" / "sys-stat-widgets" / "Scripts" / "sys-stat-widgets.exe")
    (tmp_path / "sys_stat_widgets-9-py3-none-any.whl").touch()
    code, said = run_copy(tmp_path, "-NoStart", path=[str(tmp_path)])
    assert code == 1
    assert "To try again, run:" in said
    assert "not installed now" not in said


@pytest.mark.parametrize("result", [0, 1, None])  # done, failed, and an older sys-stat-widgets without the command
def test_uninstalling_takes_the_status_line_out(tmp_path, tmp_path_factory, result):
    stand_in_for_uv(tmp_path)
    (tmp_path / "bin").mkdir()
    told = tmp_path / "told.txt"
    if result is not None:
        code = f'System.IO.File.WriteAllText(@"{told}", a[0]); return {result};'
        shutil.copy(compiled(tmp_path_factory, code), tmp_path / "bin" / "sys-stat-widgets-claude-setup.exe")
    code, said = run_copy(tmp_path, "-Uninstall", path=[str(tmp_path)])
    assert code == 0, said
    assert "tool uninstall sys-stat-widgets" in calls(tmp_path)
    assert (told.read_text() if told.exists() else None) == (None if result is None else "--remove")
    assert ("still has the status line" in said) == (result == 1)


@pytest.mark.parametrize(
    ("version", "beside", "taken"),
    [
        (
            None,
            ["sys_stat_widgets-9-py3-none-any.whl"],
            "sys_stat_widgets-9-py3-none-any.whl",
        ),  # the source folder's script
        (VERSION, [WHEEL_NAME, "sys_stat_widgets-99-py3-none-any.whl"], WHEEL_NAME),  # a release's: its own wheel
        (VERSION, ["sys_stat_widgets-99-py3-none-any.whl"], RELEASE),  # downloaded next to an old wheel
    ],
)
def test_which_wheel_a_script_file_installs(tmp_path, program, version, beside, taken):
    stand_in_for_uv(tmp_path, installs=program)
    for name in beside:
        (tmp_path / name).touch()
    code, said = run_copy(tmp_path, "-NoStart", path=[str(tmp_path)], version=version)
    assert code == 0, said
    wheel = taken if taken.startswith("https:") else str(tmp_path / taken)
    (install,) = (line for line in calls(tmp_path).splitlines() if line.startswith("tool install"))
    assert install.strip().strip('"').endswith(wheel)
    assert "claude-usage" not in said


def test_it_only_mentions_claude_usage(tmp_path, program):
    stand_in_for_uv(tmp_path, installs=program)
    (tmp_path / "tools" / "claude-usage").mkdir(parents=True)
    code, said = run_copy(tmp_path, "-NoStart", path=[str(tmp_path)], version=VERSION)
    assert code == 0, said
    assert "claude-usage is installed too" in said
    assert (tmp_path / "tools" / "claude-usage").is_dir()
    assert "claude-usage" not in calls(tmp_path)


def test_a_script_without_a_version_from_the_web(tmp_path):
    stand_in_for_uv(tmp_path)
    copy = copy_of_the_script(tmp_path)
    harness = tmp_path / "harness.ps1"
    harness.write_text(f"Get-Content -Raw '{copy}' | Invoke-Expression\n'still here'\n", encoding="utf-8-sig")
    _, said = run(tmp_path, harness, path=[str(tmp_path)])
    assert "No sys-stat-widgets wheel found" in said
    assert "tool install" not in (calls(tmp_path) if (tmp_path / "calls.txt").exists() else "")


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *_args):
        pass


@pytest.fixture
def web(tmp_path):
    """The test's folder, served on this PC only. Gives the address."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(tmp_path)))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()
    thread.join()


# What a session has afterwards: whether it goes on, and any new variable or function.
SESSION = """
$names = {{ @(Get-Variable | ForEach-Object Name) + @(Get-ChildItem function: | ForEach-Object Name) }}
$before = $null; $new = $null
$before = & $names
try {{ {install} }} catch {{ "caught: $_" }}
$new = & $names | Where-Object {{ $before -notcontains $_ -and $_ -notin 'LASTEXITCODE', 'Matches', 'PSItem', '_' }}
"new: $new"
'still here'
"""
PIPED = "irm '{url}' | iex"
WITH_OPTIONS = "& ([scriptblock]::Create((irm '{url}'))) -StartAtLogin -NoStart"


@pytest.mark.parametrize("shell", SHELLS)
@pytest.mark.parametrize(("fails", "install"), [("run", PIPED), ("install", PIPED), ("nothing", WITH_OPTIONS)])
def test_from_the_web(tmp_path, program, web, shell, fails, install):
    stand_in_for_uv(tmp_path, fails, installs=program)
    copy_of_the_script(tmp_path, VERSION)
    harness = tmp_path / "harness.ps1"
    harness.write_text(SESSION.format(install=install.format(url=f"{web}/install.ps1")), encoding="utf-8-sig")
    code, said = run(tmp_path, harness, path=[str(tmp_path)], shell=shell)
    assert code == 0, said  # the session was not closed
    assert "still here" in said
    assert "new: \n" in said, said
    assert RELEASE in calls(tmp_path)
    if fails == "nothing":
        assert "Done." in said
        assert "Start at login" not in said  # asked for with -StartAtLogin
        assert "caught:" not in said
    else:
        assert "caught: The sys-stat-widgets installer stopped" in said


def winfo_installed(tmp_path, program):
    """What an installed winfo, the app's former name, leaves on a PC. The stand-in for uv does not remove any of it."""
    scripts = tmp_path / "tools" / "winfo" / "Scripts"
    scripts.mkdir(parents=True)
    shutil.copy(program, scripts / "winfo.exe")
    for name in ("Programs", "Startup"):
        (tmp_path / name).mkdir(exist_ok=True)
        (tmp_path / name / "winfo.lnk").touch()


def test_winfo_is_replaced(tmp_path, tmp_path_factory, program):
    stand_in_for_uv(tmp_path, installs=program)
    winfo_installed(tmp_path, program)
    (tmp_path / "bin").mkdir()
    told = tmp_path / "told.txt"
    code = f'System.IO.File.WriteAllText(@"{told}", a[0]); return 0;'
    shutil.copy(compiled(tmp_path_factory, code), tmp_path / "bin" / "sys-stat-widgets-claude-setup.exe")
    code, said = run_copy(tmp_path, "-NoStart", path=[str(tmp_path)], version=VERSION)
    assert code == 0, said
    called = calls(tmp_path)
    assert called.index("tool install") < called.index("tool uninstall winfo")
    assert told.read_text() == "--replace-winfo"
    assert not list(tmp_path.glob("*/winfo.lnk"))
    assert "Start at login" not in said  # it was on for winfo, so it is on now


def test_winfo_stays_if_installing_fails(tmp_path, program):
    stand_in_for_uv(tmp_path, "install")
    winfo_installed(tmp_path, program)
    code, said = run_copy(tmp_path, "-NoStart", path=[str(tmp_path)], version=VERSION)
    assert code == 1, said
    assert "tool uninstall" not in calls(tmp_path)
    assert len(list(tmp_path.glob("*/winfo.lnk"))) == 2


def test_uninstalling_where_there_is_only_winfo(tmp_path, program):
    stand_in_for_uv(tmp_path)
    winfo_installed(tmp_path, program)
    code, said = run_copy(tmp_path, "-Uninstall", path=[str(tmp_path)])
    assert code == 0, said
    assert "tool uninstall winfo" in calls(tmp_path)
    assert "tool uninstall sys-stat-widgets" not in calls(tmp_path)
    assert not list(tmp_path.glob("*/winfo.lnk"))


def test_an_option_that_is_not_one(tmp_path):
    stand_in_for_uv(tmp_path)
    _code, said = run_copy(tmp_path, "-NoStrat", path=[str(tmp_path)])
    assert "NoStrat" in said
    assert not (tmp_path / "calls.txt").exists()
