"""Claude Code's status line. Only ever touches a temporary folder."""

import json
import logging
import subprocess
import sys

import pytest

from sys_stat_widgets.claude import paths, setup
from sys_stat_widgets.claude.setup import Line, add_line, line_state, remove_line
from sys_stat_widgets.cli_tools import claude_setup

OURS = {"type": "command", "command": "sys-stat-widgets-statusline"}
OTHERS = {"type": "command", "command": "my-line.ps1"}


@pytest.fixture(autouse=True)
def installed(monkeypatch):
    monkeypatch.setattr(setup.shutil, "which", lambda name: f"C:/bin/{name}.exe")


@pytest.fixture
def settings(claude_dir):
    return paths.settings_path()


def put(settings, **data):
    settings.write_text(json.dumps(data), encoding="utf-8")


def read(settings):
    return json.loads(settings.read_text(encoding="utf-8"))


def backup(settings):
    return settings.with_name("settings.json.bak-sys-stat-widgets")


def test_added_when_there_is_none_and_other_settings_are_kept(settings):
    put(settings, model="opus", env={"A": "é"})
    before = settings.read_bytes()
    assert add_line() is Line.OURS
    assert read(settings) == {"model": "opus", "env": {"A": "é"}, "statusLine": OURS}
    assert backup(settings).read_bytes() == before
    assert sorted(p.name for p in settings.parent.iterdir()) == [
        "projects",
        "settings.json",
        "settings.json.bak-sys-stat-widgets",
    ]


def test_made_when_there_is_no_settings_file(settings):
    assert line_state() is Line.NONE
    assert add_line() is Line.OURS
    assert read(settings) == {"statusLine": OURS}
    assert not backup(settings).exists()


@pytest.mark.parametrize(
    ("entry", "state"),
    [
        (OURS, Line.OURS),
        (OTHERS, Line.OTHER),
        ("text", Line.OTHER),
        ({"type": "command", "command": ["x"]}, Line.OTHER),
        ({"type": "command", "command": "claude-usage-statusline"}, Line.CLAUDE_USAGE),
    ],
)
def test_a_line_that_is_there_is_left_alone(settings, entry, state):
    put(settings, statusLine=entry)
    before = settings.read_bytes()
    assert line_state() is add_line() is state
    if state is not Line.OURS:
        assert remove_line() is state
    assert settings.read_bytes() == before
    assert not backup(settings).exists()


@pytest.mark.parametrize("content", [b"{ not json", b"[]", b"\xff\xfe", b"[" * 100_000])
def test_unreadable_settings_are_not_touched(settings, content):
    settings.write_bytes(content)
    assert line_state() is add_line() is remove_line() is Line.UNREADABLE
    assert settings.read_bytes() == content


def test_settings_with_a_byte_order_mark(settings):
    settings.write_bytes(b"\xef\xbb\xbf" + json.dumps({"model": "opus"}).encode())
    assert add_line() is Line.OURS
    assert read(settings) == {"model": "opus", "statusLine": OURS}


def test_each_change_keeps_a_copy_and_the_first_one_stays(settings):
    def copies():
        return {p.read_text(encoding="utf-8") for p in settings.parent.glob("settings.json.bak-sys-stat-widgets-*")}

    backup(settings).write_text("original", encoding="utf-8")
    put(settings, model="opus")
    contents = set()
    for change in (add_line, remove_line, add_line):
        contents.add(settings.read_text(encoding="utf-8"))
        change()
        assert backup(settings).read_text(encoding="utf-8") == "original"
        assert copies() == contents


@pytest.mark.parametrize(
    "value",
    [
        "1e999",  # not a number Python can hold
        "NaN",
        "0.12345678901234567890123",  # more digits than it keeps
        '{"a": 1, "a": 2}',
        f'"{chr(92)}ud800"',  # half a character
    ],
)
def test_nothing_is_written_if_a_setting_would_change(settings, value, caplog):
    before = f'{{"other": {value}}}'.encode()
    settings.write_bytes(before)
    assert add_line() is Line.FAILED
    assert settings.read_bytes() == before
    assert not list(settings.parent.glob("settings.json?*"))


def test_unusual_settings_stay_as_they_are(settings):
    settings.write_text(
        '{"n": 12345678901234567890123, "f": 1.50, "e": 1e-7, "t": [true, null, "é"]}', encoding="utf-8"
    )
    assert add_line() is Line.OURS
    assert remove_line() is Line.NONE
    assert read(settings) == {"n": 12345678901234567890123, "f": 1.5, "e": 1e-7, "t": [True, None, "é"]}


def test_nothing_is_made_without_claude_code():
    assert line_state() is add_line() is remove_line() is Line.NO_CLAUDE
    assert not paths.claude_dir().exists()


def test_not_added_when_claude_code_would_not_find_the_command(settings, monkeypatch):
    monkeypatch.setattr(setup.shutil, "which", lambda _name: None)
    assert add_line() is Line.NO_COMMAND
    assert not settings.exists()


def test_only_ours_is_removed(settings):
    put(settings, model="opus", statusLine=OURS)
    assert remove_line() is Line.NONE
    assert read(settings) == {"model": "opus"}
    assert remove_line() is Line.NONE


def test_a_change_at_the_same_moment_wins(settings, monkeypatch, caplog):
    """Claude Code writes to the same file."""
    put(settings, model="opus")
    write = type(settings).write_bytes

    def write_and_be_overtaken(path, data):
        write(path, data)
        put(settings, model="secret-model")

    monkeypatch.setattr(type(settings), "write_bytes", write_and_be_overtaken)
    with caplog.at_level(logging.DEBUG):
        assert add_line() is Line.FAILED
    assert read(settings) == {"model": "secret-model"}
    assert not list(settings.parent.glob("*.tmp-sys-stat-widgets"))
    assert "secret-model" not in caplog.text


def test_a_file_that_cannot_be_replaced(settings, monkeypatch):
    put(settings)

    def refuse(*_args):
        raise PermissionError("in use")

    monkeypatch.setattr(type(settings), "replace", refuse)
    assert add_line() is Line.FAILED
    assert read(settings) == {}
    assert not list(settings.parent.glob("*.tmp-sys-stat-widgets"))


def test_command(settings, capsys):
    assert claude_setup.main(["--add"]) == 0
    assert claude_setup.main(["--remove"]) == 0
    put(settings, statusLine=OTHERS)
    assert claude_setup.main(["--add"]) == 1
    assert "left alone" in capsys.readouterr().out
    assert claude_setup.main(["--remove"]) == 0  # nothing of sys-stat-widgets' is left
    settings.write_text("{ not json", encoding="utf-8")
    assert claude_setup.main(["--remove"]) == 1
    put(settings, statusLine=OTHERS)
    assert read(settings) == {"statusLine": OTHERS}
    with pytest.raises(SystemExit):
        claude_setup.main([])
    assert set(setup.MESSAGES) == set(Line)


WINFOS = {"type": "command", "command": "winfo-statusline"}


def test_the_line_of_winfo_is_replaced(settings):
    put(settings, model="opus", statusLine=WINFOS)
    assert claude_setup.main(["--replace-winfo"]) == 0
    assert read(settings) == {"model": "opus", "statusLine": OURS}
    assert backup(settings).exists()


def test_connecting_replaces_the_line_of_winfo(settings):
    put(settings, statusLine=WINFOS)
    assert line_state() is Line.NONE
    assert add_line() is Line.OURS
    assert read(settings) == {"statusLine": OURS}


@pytest.mark.parametrize("data", [{}, {"statusLine": OTHERS}, {"statusLine": OURS}, {"statusLine": {}}])
def test_nothing_else_is_replaced(settings, data):
    put(settings, **data)
    before = settings.read_bytes()
    assert claude_setup.main(["--replace-winfo"]) == 0
    assert settings.read_bytes() == before


def test_the_line_of_winfo_stays_if_ours_can_not_be_found(settings, monkeypatch):
    put(settings, statusLine=WINFOS)
    monkeypatch.setattr(setup.shutil, "which", lambda _name: None)
    assert claude_setup.main(["--replace-winfo"]) == 1
    assert read(settings) == {"statusLine": WINFOS}


def test_command_does_not_load_qt():
    code = (
        "import sys, sys_stat_widgets.cli_tools.claude_setup; "
        "sys.exit(any(m.startswith('PySide6') for m in sys.modules))"
    )
    assert subprocess.run([sys.executable, "-c", code], check=False).returncode == 0
