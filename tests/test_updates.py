"""Looking for updates, against a pretend GitHub on this PC. No request leaves it and no real installer runs."""

import hashlib
import json
import logging
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from sys_stat_widgets import paths, updates
from sys_stat_widgets.cli_tools import app as app_module
from sys_stat_widgets.service import Updates
from sys_stat_widgets.updates import Release, UpdateError, UpdateState, UpdateStatus, is_newer
from tests import fake_pcs

FETCH, START = updates.fetch, updates.start  # the real ones, which conftest.py replaces for each test
SCRIPT = b"Write-Host 'made up'\n"
DIGEST = hashlib.sha256(SCRIPT).hexdigest()
NEW = "999.0.1"


def answer(tag=f"v{NEW}", digest=f"sha256:{DIGEST}", name="install.ps1"):
    assets = [{"name": "sys_stat_widgets.whl", "digest": "sha256:" + "0" * 64}, {"name": name, "digest": digest}]
    return json.dumps({"tag_name": tag, "assets": assets}).encode()


class PretendGitHub:
    """In place of ``updates.fetch``."""

    def __init__(self):
        self.asked = []
        self.latest, self.script = answer(), SCRIPT
        self.gate = threading.Event()
        self.gate.set()

    def __call__(self, address, _most):
        self.asked.append(address)
        self.gate.wait(10)
        found = self.latest if address == updates.LATEST else self.script
        if isinstance(found, Exception):
            raise found
        return found


class PretendInstaller:
    ended = None

    def poll(self):
        return self.ended


@pytest.fixture
def github(monkeypatch):
    pretend = PretendGitHub()
    monkeypatch.setattr(updates, "fetch", pretend)
    yield pretend
    pretend.gate.set()


@pytest.fixture
def started(monkeypatch):
    """The scripts that were run."""
    scripts = []

    def start(script):
        scripts.append(script)
        return PretendInstaller()

    monkeypatch.setattr(updates, "start", start)
    return scripts


@pytest.fixture
def service(qtbot, monkeypatch):
    monkeypatch.setattr(updates, "is_installed", lambda: True)
    s = Updates()
    yield s
    s.close()


def until(qtbot, service, state):
    qtbot.waitUntil(lambda: service.status().state is state)


def available(qtbot, service):
    service.check()
    until(qtbot, service, UpdateState.AVAILABLE)


# --- versions and answers ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("version", "than", "newer"),
    [
        ("1.0.4", "1.0.4-dev0", True),
        ("1.0.3", "1.0.4-dev0", False),
        ("1.0.4", "1.0.4", False),
        ("1.0.10", "1.0.9", True),
        ("1.1.0", "1.0.9", True),
        ("2.0.0", "10.0.0", False),
        ("1.0.4-dev0", "1.0.3", True),
    ],
)
def test_newer(version, than, newer):
    assert is_newer(version, than) is newer


def test_own_version_is_understood():
    assert is_newer(NEW)


def test_latest(github):
    assert updates.latest() == Release(NEW, DIGEST)
    assert github.asked == ["https://api.github.com/repos/bmanc2000/sys-stat-widgets/releases/latest"]


@pytest.mark.parametrize(
    "body",
    [
        *(
            answer(tag)
            for tag in (
                "1.0.4",
                "v1.0",
                "v1.0.4-rc1",
                "v1.0.4/../../x",
                "v1.0.4\n",
                "v\N{ARABIC-INDIC DIGIT ONE}.0.4",
                "",
                None,
                7,
            )
        ),
        *(b"", b"<html>", b"[]", b"{}", b'"v1.0.4"', b'{"tag_name": "v1.0.4", "assets": [7]}', b"\xff\xfe\x00"),
    ],
)
def test_answers_that_are_not_understood(github, body):
    github.latest = body
    with pytest.raises(UpdateError, match="not understood"):
        updates.latest()


@pytest.mark.parametrize(
    "body",
    [
        *(answer(digest=digest) for digest in (None, "", DIGEST, "md5:" + DIGEST, "sha256:" + DIGEST[1:])),
        answer(name="other.ps1"),
    ],
)
def test_without_a_digest_nothing_is_fetched(github, body):
    github.latest = body
    release = updates.latest()
    assert release == Release(NEW, "")
    with pytest.raises(UpdateError, match="can't be verified"):
        updates.download(release)
    assert github.asked == [updates.LATEST]
    assert not paths.update_dir().exists()


def test_download(github):
    paths.update_dir().mkdir()
    (paths.update_dir() / "install-1.0.0.ps1").touch()
    script = updates.download(Release(NEW, DIGEST))
    assert github.asked == [f"https://github.com/bmanc2000/sys-stat-widgets/releases/download/v{NEW}/install.ps1"]
    assert script.read_bytes() == SCRIPT
    assert list(paths.update_dir().iterdir()) == [script]


def test_an_installer_that_is_not_the_one_described(github):
    github.script = SCRIPT + b"more"
    with pytest.raises(UpdateError, match="not the one GitHub describes"):
        updates.download(Release(NEW, DIGEST))
    assert not paths.update_dir().exists()


def test_old_installers_are_removed():
    folder = paths.update_dir()
    updates.remove_old()  # there is none
    folder.mkdir()
    for version in ("0.9.0", updates.__version__, NEW, "x"):
        (folder / f"install-{version}.ps1").touch()
    updates.remove_old()
    assert {path.name for path in folder.iterdir()} == {f"install-{NEW}.ps1", "install-x.ps1"}
    for path in folder.iterdir():
        path.unlink()
    updates.remove_old()
    assert not folder.exists()


def test_installed_by_uv(tmp_path):
    assert not updates.is_installed(str(tmp_path))
    (tmp_path / "uv-receipt.toml").touch()
    assert updates.is_installed(str(tmp_path))


# --- requests ---------------------------------------------------------------------------------


@pytest.fixture
def server():
    asked, answers = [], []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append(dict(self.headers))
            status, headers, body = answers.pop(0)
            self.send_response(status)
            for name, value in ({"Content-Length": str(len(body))} | headers).items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    web = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    web.asked, web.answers = asked, answers
    web.address = f"http://127.0.0.1:{web.server_address[1]}/secret?private=1"
    thread = threading.Thread(target=web.serve_forever, daemon=True)
    thread.start()
    yield web
    web.shutdown()
    web.server_close()
    thread.join()


def test_fetch(server):
    server.answers.append((200, {}, b"hello"))
    assert FETCH(server.address, 5) == b"hello"
    (headers,) = server.asked
    assert headers.pop("User-Agent") == "sys-stat-widgets"
    assert set(headers) <= {"Host", "Connection", "Accept-Encoding"}


@pytest.mark.parametrize(
    ("status", "headers", "body", "said"),
    [
        (403, {}, b"", "Try again in an hour"),
        (429, {}, b"", "Try again in an hour"),
        (404, {}, b"", "no release"),
        (500, {}, b"", r"\(500\)"),
        (200, {}, b"123456", "not understood"),  # too large
        (200, {"Content-Length": "4"}, b"123", "can't be reached"),  # cut off
        (302, {"Location": "http://127.0.0.1:1/x"}, b"", "not understood"),
        (302, {"Location": "ftp://127.0.0.1/x"}, b"", "not understood"),
    ],
)
def test_requests_that_fail(server, caplog, status, headers, body, said):
    caplog.set_level(logging.INFO)
    server.answers.append((status, headers, body))
    with pytest.raises(UpdateError, match=said):
        FETCH(server.address, 5)
    assert len(server.asked) == 1
    assert caplog.text
    assert "secret" not in caplog.text
    assert "127.0.0.1" not in caplog.text


def test_the_whole_request_has_a_time_limit(server, monkeypatch):
    monkeypatch.setattr(updates, "_WHOLE_S", -1)  # it has passed when the first part comes
    server.answers.append((200, {}, b"hello"))
    with pytest.raises(UpdateError, match="can't be reached"):
        FETCH(server.address, 5)


def test_offline(server):
    server.shutdown()
    server.server_close()
    with pytest.raises(UpdateError, match="can't be reached"):
        FETCH(server.address, 5)


# --- the service ------------------------------------------------------------------------------


def test_old_installers_are_removed_at_the_start(qtbot):
    paths.update_dir().mkdir()
    (paths.update_dir() / "install-0.9.0.ps1").touch()
    Updates().close()
    assert not paths.update_dir().exists()


def test_nothing_is_asked_before_a_click(qtbot, github, service):
    qtbot.wait(50)
    service.update()  # nothing is known to update to
    assert service.status() == UpdateStatus()
    assert github.asked == []


def test_up_to_date(qtbot, github, service):
    github.latest = answer("v1.0.0")
    github.gate.clear()
    service.check()
    assert service.status().state is UpdateState.CHECKING
    service.check()
    service.update()
    github.gate.set()
    until(qtbot, service, UpdateState.UP_TO_DATE)
    assert len(github.asked) == 1  # one at a time
    assert service.status().version == ""


def test_update(qtbot, github, service, started):
    available(qtbot, service)
    assert service.status() == UpdateStatus(UpdateState.AVAILABLE, NEW)
    assert started == []
    service.update()
    service.update()
    service.check()
    assert service.status().state is UpdateState.UPDATING
    qtbot.waitUntil(lambda: bool(started))
    assert started == [paths.update_dir() / f"install-{NEW}.ps1"]
    assert len(github.asked) == 2
    service._look_at_installer()
    assert service.status().state is UpdateState.UPDATING
    service._installer.ended = 0  # and this app still runs
    qtbot.waitUntil(lambda: service.status().state is UpdateState.FAILED)
    assert "did not finish" in service.status().problem
    available(qtbot, service)  # it can be tried again
    assert service.status().problem == ""


def test_failures_are_told_and_can_be_tried_again(qtbot, github, service, started, caplog):
    github.latest = UpdateError("Oh")
    service.check()
    until(qtbot, service, UpdateState.FAILED)
    assert service.status().problem == "Oh"
    github.latest = ZeroDivisionError()
    service.check()
    until(qtbot, service, UpdateState.CHECKING)
    until(qtbot, service, UpdateState.FAILED)
    assert "went wrong" in service.status().problem
    for github.latest, github.script in ((answer(), b"other"), (answer(digest=None), SCRIPT)):
        available(qtbot, service)
        service.update()
        until(qtbot, service, UpdateState.FAILED)
        assert "was not run" in service.status().problem
    assert started == []


def test_an_installer_that_does_not_start(qtbot, github, service, monkeypatch):
    def refused(_script):
        raise PermissionError

    monkeypatch.setattr(updates, "start", refused)
    available(qtbot, service)
    service.update()
    until(qtbot, service, UpdateState.FAILED)
    assert "could not be started" in service.status().problem


def test_from_a_source_folder_it_only_checks(qtbot, github, started, monkeypatch):
    monkeypatch.setattr(updates, "is_installed", lambda: False)
    service = Updates()
    available(qtbot, service)
    assert not service.status().installed
    service.update()
    assert service.status().state is UpdateState.AVAILABLE
    assert len(github.asked) == 1
    service.close()


def test_quitting_meanwhile_starts_nothing(qtbot, github, service, started):
    available(qtbot, service)
    github.gate.clear()
    service.update()
    qtbot.waitUntil(lambda: len(github.asked) == 2)
    service.close()
    github.gate.set()
    qtbot.waitUntil(lambda: (paths.update_dir() / f"install-{NEW}.ps1").exists())
    qtbot.wait(100)
    assert started == []


def test_from_the_settings(qtbot, github, started, monkeypatch):
    monkeypatch.setattr("sys_stat_widgets.sensors.source.WindowsSource", fake_pcs.hybrid_32_threads)
    monkeypatch.setattr(updates, "is_installed", lambda: True)
    app = app_module.App()
    app.open_settings()
    button = app.settings_window.updates.button
    assert github.asked == []
    button.click()
    assert not button.isEnabled()
    qtbot.waitUntil(lambda: button.text() == f"Update to {NEW}")
    button.click()
    qtbot.waitUntil(lambda: bool(started))
    assert not button.isEnabled()
    app.close()


# --- the window of the installer --------------------------------------------------------------


@pytest.mark.parametrize("name", ["plain", "O'Brien \N{RIGHT SINGLE QUOTATION MARK} [1] $x & Łukasz Иван"])
@pytest.mark.parametrize("ending", ["", "exit 1", "throw 'Oh'"])
def test_the_window_closes_after_success_only(tmp_path, name, ending):
    folder = tmp_path / name / "update"
    folder.mkdir(parents=True)
    script = folder / f"install-{NEW}.ps1"
    # As the real one: all of it in a block, and a program that failed without harm before.
    script.write_text(
        "& { $file = $MyInvocation.MyCommand.ScriptBlock.File; cmd /c exit 3; "
        f"[IO.File]::WriteAllText(\"$file.ran\", $file); Write-Host 'some message'\n"
        f"{ending} }}\n",
        encoding="ascii",
    )
    process = subprocess.Popen(
        updates.command(script),
        cwd=folder.parent,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    try:
        if ending:
            said = b""
            while b"Press Enter to close" not in said:
                part = process.stdout.read1()
                assert part, said
                said += part
            time.sleep(0.5)
            assert process.poll() is None  # it waits
            assert b"some message" in said
            process.stdin.write(b"\r\n")
            process.stdin.flush()
            assert process.wait(30) == 0
        else:
            assert process.wait(60) == 0  # without a key
            assert b"Press Enter" not in process.stdout.read()
    finally:
        process.kill()
        process.communicate()
    assert (folder / f"{script.name}.ran").read_text(encoding="utf-8") == str(script)


def test_the_installer_gets_the_whole_path_of_the_data_folder(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(subprocess, "Popen", lambda *_, **named: calls.append(named["env"]))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("sys_stat_widgets_home", "data")
    START(tmp_path / "update" / f"install-{NEW}.ps1")
    (env,) = calls
    (home,) = (value for name, value in env.items() if name.upper() == "SYS_STAT_WIDGETS_HOME")
    assert home == str(tmp_path / "data")


def test_the_installer_gets_a_window_of_its_own(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **named: calls.append((a, named)))
    monkeypatch.setenv("PSModulePath", "that of PowerShell 7")
    START(tmp_path / "update" / f"install-{NEW}.ps1")
    (((command,), named),) = calls
    assert command[0].lower().endswith(r"\system32\windowspowershell\v1.0\powershell.exe")
    assert named["creationflags"] == subprocess.CREATE_NEW_CONSOLE
    assert named["cwd"] == tmp_path
    assert named["close_fds"]
    assert "PSMODULEPATH" not in {key.upper() for key in named["env"]}
    assert not {"stdin", "stdout", "stderr"} & set(named)  # they would make handles be inherited
