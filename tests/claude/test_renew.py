"""Renewing Claude Code's sign-in, with made-up programs in its place. The real one is never started."""

import json
import os
import subprocess
import sys
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from sys_stat_widgets import paths
from sys_stat_widgets.claude import limits_api, renew
from sys_stat_widgets.claude import paths as claude_paths
from sys_stat_widgets.claude.renew import (
    ARGUMENTS,
    MESSAGES,
    Renewal,
    command_line,
    environment,
    find_program,
    last_try,
    save_last_try,
    stamp,
)

SECRET = "sk-secret-XYZ"


def renew_sign_in(credentials, stop=None, wanted=lambda: True, **options):
    return renew.renew_sign_in(credentials, stop or threading.Event(), wanted, **options)


@pytest.fixture
def credentials(claude_dir):
    """Expired."""
    path = claude_paths.credentials_path()
    path.write_text(credentials_until(-60), encoding="utf-8")
    return path


def credentials_until(seconds):
    expires = datetime.now(UTC) + timedelta(seconds=seconds)
    return json.dumps({"claudeAiOauth": {"accessToken": SECRET, "expiresAt": int(expires.timestamp() * 1000)}})


@pytest.fixture
def program(tmp_path, monkeypatch):
    """Put a .cmd in Claude Code's place, as npm does, that runs these lines of Python."""

    def make(*lines, name="with spaces & more"):
        folder = tmp_path / name
        folder.mkdir()
        script = folder / "fake.py"
        script.write_text("\n".join(("import json, os, subprocess, sys, time", *lines)), encoding="utf-8")
        command = folder / "claude.cmd"
        command.write_text(f'@echo off\n"{sys.executable}" "%~dp0fake.py" %*\n', encoding="utf-8")
        monkeypatch.setattr(renew, "find_program", lambda: command)
        return folder

    return make


def renewing(expires_in=3600):
    """A line that does to the file what Claude Code does."""
    path = claude_paths.credentials_path()
    return f"open({str(path)!r}, 'w').write({credentials_until(expires_in)!r})"


def test_command_line_of_a_program():
    line = command_line(Path(r"C:\R&D\claude.exe"))
    assert line.startswith(r'"C:\R&D\claude.exe" -p "Reply with: ok"')
    assert ' --tools "" ' in line


# --- running it -------------------------------------------------------------------------------


def test_it_works_through_a_cmd_and_gets_every_argument(program, credentials, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", SECRET)
    folder = program(
        "seen = [sys.argv[1:], os.getcwd(), os.listdir(), sys.stdin.read(), 'ANTHROPIC_API_KEY' in os.environ]",
        "open(os.path.join(os.path.dirname(__file__), 'seen.json'), 'w').write(json.dumps(seen))",
        renewing(),
    )
    assert renew_sign_in(credentials) is Renewal.WORKED
    arguments, cwd, files, given, has_key = json.loads((folder / "seen.json").read_text(encoding="utf-8"))
    assert tuple(arguments) == ARGUMENTS
    assert arguments.count("") == 2
    assert Path(cwd) == paths.data_dir() / "renew"
    assert (files, given, has_key) == ([], "", False)
    assert not Path(cwd).exists()


@pytest.mark.parametrize("name", ["R&D", "p(1)", "a,b;c=d", "x^y", "wow!a!", "it's"])
def test_a_cmd_in_a_folder_that_means_something_to_cmd_exe(program, credentials, name):
    lines = "open(os.path.join(os.path.dirname(__file__), 'seen'), 'w').write(json.dumps(sys.argv[1:]))", renewing()
    folder = program(*lines, name=name)
    assert renew_sign_in(credentials) is Renewal.WORKED
    assert tuple(json.loads((folder / "seen").read_text(encoding="utf-8"))) == ARGUMENTS


def test_the_file_is_not_opened_when_it_is_not_wanted_any_more(program, credentials, monkeypatch):
    monkeypatch.setattr(limits_api, "read_token", lambda *_: pytest.fail("opened"))
    program("pass")
    assert renew_sign_in(credentials, wanted=lambda: False) is Renewal.LEFT


def test_only_the_file_decides(program, credentials):
    program(renewing(), "sys.exit(3)")
    assert renew_sign_in(credentials) is Renewal.WORKED


@pytest.mark.parametrize(
    ("line", "result"),
    [
        ("pass", Renewal.USELESS),
        ("sys.exit(1)", Renewal.FAILED),
        ("os.remove(os.environ['CLAUDE_CONFIG_DIR'] + '/.credentials.json')", Renewal.USELESS),
    ],
)
def test_a_file_that_stays_expired_and_what_it_prints_is_not_logged(program, credentials, caplog, line, result):
    program(f"print({SECRET!r}); print({SECRET!r}, file=sys.stderr)", line)
    with caplog.at_level("DEBUG"):
        assert renew_sign_in(credentials) is result
    assert "exit code" in caplog.text
    assert SECRET not in caplog.text


def test_without_the_program(credentials, monkeypatch, caplog):
    monkeypatch.setattr(renew, "find_program", lambda: None)
    assert renew_sign_in(credentials) is Renewal.NOT_FOUND
    assert "not found" in caplog.text


def test_a_program_that_does_not_start(credentials, monkeypatch, tmp_path, caplog):
    broken = tmp_path / "claude.exe"
    broken.write_bytes(b"not a program")
    monkeypatch.setattr(renew, "find_program", lambda: broken)
    assert renew_sign_in(credentials) is Renewal.FAILED
    assert "(OSError)" in caplog.text


def test_every_failure_has_a_message():
    assert set(MESSAGES) == set(Renewal) - {Renewal.WORKED, Renewal.LEFT}
    assert MESSAGES[Renewal.OFFLINE] == limits_api._OFFLINE


# --- ending it --------------------------------------------------------------------------------

# It starts another program and waits. Each of the two writes the time to a file of its own as long as it lives.
# For some seconds at most, as nothing else ends those that are to go on.
_BEAT = (
    "import sys, time\nuntil = time.time() + 8\n"
    "while time.time() < until: open(sys.argv[1], 'w').write(str(time.time())); time.sleep(0.02)"
)


def beating(folder):
    return [folder / "child", folder / "parent"]


def make_tree(program):
    return program(
        "here = os.path.dirname(__file__)",
        f"beat = {_BEAT!r}",
        "subprocess.Popen([sys.executable, '-c', beat, os.path.join(here, 'child')])",
        "sys.argv = ['', os.path.join(here, 'parent')]",
        "exec(beat)",
    )


def all_beat(files):
    return all(f.exists() for f in files)


def wait_for_beats(files):
    until = time.monotonic() + 20
    while not all_beat(files) and time.monotonic() < until:
        time.sleep(0.02)
    assert all_beat(files)


def assert_alive(files):
    before = [f.stat().st_mtime_ns for f in files]
    time.sleep(0.4)
    assert all(f.stat().st_mtime_ns > b for f, b in zip(files, before, strict=True))


def assert_still(files):
    """Nobody writes to them any more."""
    time.sleep(0.2)  # what was ended can need a moment
    before = [f.stat().st_mtime_ns for f in files]
    time.sleep(0.4)
    assert [f.stat().st_mtime_ns for f in files] == before


def test_after_the_time_limit_everything_it_started_is_ended_and_nothing_else(program, credentials, tmp_path, caplog):
    folder = make_tree(program)
    other = subprocess.Popen([sys.executable, "-c", _BEAT, str(tmp_path / "other")])
    try:
        assert renew_sign_in(credentials, limit_s=3) is Renewal.FAILED
        assert all_beat(beating(folder))
        assert_still(beating(folder))
        assert other.poll() is None
    finally:
        other.kill()
        other.wait()
    assert "timed out" in caplog.text


def test_it_goes_on_when_the_app_ends(program, credentials):
    """Claude Code may be saving its new sign-in just then."""
    folder, stop, results = make_tree(program), threading.Event(), []
    thread = threading.Thread(target=lambda: results.append(renew_sign_in(credentials, stop)))
    thread.start()
    wait_for_beats(beating(folder))
    stop.set()
    thread.join(1)
    assert results == [Renewal.LEFT]
    assert_alive(beating(folder))


def test_it_goes_on_when_the_app_crashes(program, credentials):
    folder = make_tree(program)
    code = (
        "import os, sys, threading, time; from pathlib import Path; from sys_stat_widgets.claude import renew\n"
        "folder = Path(sys.argv[1]); renew.find_program = lambda: folder / 'claude.cmd'\n"
        "arguments = Path(sys.argv[2]), threading.Event(), lambda: True\n"
        "threading.Thread(target=renew.renew_sign_in, args=arguments, daemon=True).start()\n"
        "until = time.monotonic() + 20\n"
        "while time.monotonic() < until and not all((folder / n).exists() for n in ('child', 'parent')):\n"
        "    time.sleep(0.02)\n"
        "os._exit(7)"
    )
    done = subprocess.run([sys.executable, "-c", code, str(folder), str(credentials)], check=False, timeout=40)
    assert done.returncode == 7
    assert_alive(beating(folder))


def test_what_it_leaves_running_goes_on(program, credentials):
    folder = program(
        "child = os.path.join(os.path.dirname(__file__), 'child')",
        f"subprocess.Popen([sys.executable, '-c', {_BEAT!r}, child])",
        "while not os.path.exists(child): time.sleep(0.02)",
        renewing(),
    )
    assert renew_sign_in(credentials) is Renewal.WORKED
    assert_alive([folder / "child"])


def test_time_asleep_does_not_count(program, credentials, monkeypatch):
    class Clock:
        """An hour passes between any two looks, as if the PC slept."""

        now = 0.0

        def monotonic(self):
            self.now += 3600
            return self.now

    program("time.sleep(0.5)", renewing())
    monkeypatch.setattr(renew, "time", Clock())
    assert renew_sign_in(credentials) is Renewal.WORKED


# --- finding it -------------------------------------------------------------------------------


@pytest.fixture
def folders(tmp_path, monkeypatch):
    """Two folders on the PATH, the current one, and a home without Claude Code."""
    made = {name: tmp_path / name for name in ("one", "two", "current", "home")}
    for folder in made.values():
        folder.mkdir()
    monkeypatch.chdir(made["current"])
    monkeypatch.setattr(Path, "home", lambda: made["home"])
    monkeypatch.setenv("PATH", os.pathsep.join(("", ".", f'"{made["one"]}"', str(made["two"]))))
    return made


def put(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"")
    return path


def test_the_program_is_never_taken_from_the_current_folder(folders):
    put(folders["current"] / "claude.exe")
    put(folders["current"] / "claude.cmd")
    assert find_program() is None


def test_the_program_is_found_on_the_path_and_else_where_its_installer_puts_it(folders):
    installed = put(folders["home"] / ".local" / "bin" / "claude.exe")
    assert find_program() == installed
    put(folders["two"] / "claude")  # npm's script for other shells
    assert find_program() == installed
    npm = put(folders["two"] / "claude.cmd")
    assert find_program() == npm
    first = put(folders["one"] / "claude.exe")
    assert find_program() == first


def test_a_cmd_whose_path_cmd_exe_would_change_is_left_alone(folders, monkeypatch, tmp_path):
    odd = tmp_path / "%TEMP%"
    monkeypatch.setenv("PATH", os.pathsep.join((str(odd), str(folders["two"]))))
    put(odd / "claude.cmd")
    assert find_program() is None
    usual = put(folders["two"] / "claude.cmd")
    assert find_program() == usual
    program = put(odd / "claude.exe")  # which needs no cmd.exe
    assert find_program() == program


# --- its environment --------------------------------------------------------------------------


def test_environment_has_nothing_of_another_sign_in_or_session(monkeypatch, tmp_path):
    out = (
        *(
            "ANTHROPIC_API_KEY",
            "ANTHROPIC_AUTH_TOKEN",
            "ANTHROPIC_BASE_URL",
            "ANTHROPIC_PROFILE",
            "CLAUDE_CODE_OAUTH_TOKEN",
        ),
        *("CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY", "CLAUDECODE"),
        *("CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_CHILD_SESSION", "CLAUDE_CODE_SESSION_ID", "claude_code_sse_port"),
    )
    kept = ("HTTPS_PROXY", "NODE_EXTRA_CA_CERTS", "CLAUDE_CODE_CLIENT_CERT", "CLAUDE_CODE_GIT_BASH_PATH", "PATH")
    for name in (*out, *kept):
        monkeypatch.setenv(name, "x")
    env = {name.upper(): value for name, value in environment(tmp_path).items()}
    assert not {name.upper() for name in out} & set(env)
    assert {env[name] for name in kept} == {"x"}
    assert env["CLAUDE_CONFIG_DIR"] == str(claude_paths.claude_dir())
    assert env["ANTHROPIC_CONFIG_DIR"] == str(tmp_path)  # no profile of `ant auth login` is there
    assert env["DISABLE_AUTOUPDATER"] == "1"


def test_a_relative_folder_of_claude_code_stays_the_same_one(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", "mine")
    assert environment(tmp_path)["CLAUDE_CONFIG_DIR"] == str(tmp_path / "mine")


def test_only_the_network_is_taken_from_the_settings_of_claude_code(monkeypatch, tmp_path, claude_dir, caplog):
    monkeypatch.setenv("HTTPS_PROXY", "http://of-this-app")
    network = {
        "https_proxy": f"http://me:{SECRET}@proxy",
        "NO_PROXY": "localhost",
        "NODE_EXTRA_CA_CERTS": "C:/ca.pem",
        "CLAUDE_CODE_CLIENT_KEY_PASSPHRASE": SECRET,
    }
    others = {"ANTHROPIC_API_KEY": "x", "CLAUDE_CODE_USE_BEDROCK": "1", "PATH": "x", "HTTP_PROXY": 5}
    before = environment(tmp_path)
    text = json.dumps({"env": network | others, "apiKeyHelper": "x"})
    claude_paths.settings_path().write_text(text, encoding="utf-8")
    with caplog.at_level("DEBUG"):
        env = environment(tmp_path)
    assert {k: v for k, v in env.items() if before.get(k) != v} == {k.upper(): v for k, v in network.items()}
    assert claude_paths.settings_path().read_text(encoding="utf-8") == text
    assert caplog.text == ""


@pytest.mark.parametrize(
    "text", [None, "{", "[]", "{}", '{"env": null}', '{"env": ["HTTP_PROXY"]}', "\xff", "[" * 99999]
)
def test_settings_of_claude_code_that_are_missing_or_broken(tmp_path, claude_dir, text):
    before = environment(tmp_path)
    if text is not None:
        claude_paths.settings_path().write_text(text, encoding="latin-1")
    assert environment(tmp_path) == before


# --- the last try -----------------------------------------------------------------------------


def test_the_last_try_is_kept(caplog):
    unknown = (None, "")
    assert last_try() == unknown
    at = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)
    for useless in ("", "123 45"):
        save_last_try(at, useless)
        assert last_try() == (at, useless)
    save_last_try(None)
    save_last_try(None)
    assert last_try() == unknown
    path = paths.data_dir() / "claude-renewal.txt"
    path.write_text(at.isoformat(), encoding="ascii")  # only the time
    assert last_try() == (at, "")
    for text in ("", "soon", "soon\n123 45", "2026-01-15T12:00:00", "\xff"):
        path.write_text(text, encoding="latin-1")
        assert last_try() == unknown
    path.unlink()
    path.mkdir()  # can be neither read nor replaced
    save_last_try(at)
    assert last_try() == unknown
    assert "Could not save" in caplog.text


def test_the_stamp_changes_with_the_file_which_is_not_opened(credentials, monkeypatch):
    before = stamp(credentials)
    credentials.write_text(credentials_until(3600) + " ", encoding="utf-8")
    monkeypatch.setattr(Path, "open", lambda *_, **__: pytest.fail("opened"))
    assert "" != stamp(credentials) != before
    assert stamp(credentials.with_name("none")) == ""
