import io
import json
import logging
import os
import sqlite3
import statistics
import subprocess
import sys
import time
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest

from sys_stat_widgets import paths as app_paths
from sys_stat_widgets.claude import paths
from sys_stat_widgets.claude.statusline import format_line, parse_rate_limits, run
from sys_stat_widgets.claude.store import connect, latest_limits
from sys_stat_widgets.cli_tools import statusline as cli

NOW = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)
FIXTURES = Path(__file__).parents[1] / "fixtures" / "claude"
FULL_LINE = "Opus 5.5 ███░░░░░░░ 34% · 5h 23%"


@pytest.fixture(autouse=True)
def isolated(widgets_home):
    """Keep every test off the real profile and drop the log handlers it added."""
    root = logging.getLogger()
    before, level = list(root.handlers), root.level
    yield
    for h in root.handlers[:]:
        if h not in before:
            root.removeHandler(h)
            h.close()
    root.setLevel(level)


@pytest.fixture
def full():
    return json.loads((FIXTURES / "statusline_full.json").read_text(encoding="utf-8"))


@pytest.fixture
def out():
    return io.StringIO()


def saved(db):
    with closing(connect(db)) as conn:
        return latest_limits(conn)


def test_format_line_matches_current():
    data = {"model": {"display_name": "Opus 5.5"}, "context_window": {"used_percentage": 34}}
    assert format_line(data) == "Opus 5.5 ███░░░░░░░ 34%"


def test_format_line_with_five_hour(full):
    assert format_line(full).endswith(" · 5h 23%")


def test_format_line_missing_everything():
    assert format_line({}) == "Claude ░░░░░░░░░░ 0%"


@pytest.mark.parametrize(
    ("used", "expected"),
    [(39.9, "███░░░░░░░ 39%"), (100, "██████████ 100%"), (250, "██████████ 100%"), (-5, "░░░░░░░░░░ 0%")],
)
def test_format_line_floors_and_clamps(used, expected):
    assert format_line({"context_window": {"used_percentage": used}}) == f"Claude {expected}"


@pytest.mark.parametrize(
    "data",
    [
        {"model": None, "context_window": None, "rate_limits": None},
        {"model": "x", "context_window": [], "rate_limits": []},
        {"model": {"display_name": 5}, "context_window": {"used_percentage": "34"}},
        {"context_window": {"used_percentage": float("nan")}, "rate_limits": {"five_hour": "x"}},
        {"context_window": {"used_percentage": float("inf")}, "rate_limits": {"five_hour": {}}},
        {"context_window": {"used_percentage": True}},
    ],
)
def test_format_line_malformed_fields(data):
    assert format_line(data) == "Claude ░░░░░░░░░░ 0%"


def test_format_line_keeps_one_line():
    assert format_line({"model": {"display_name": "Opus\n5.5"}}).startswith("Opus 5.5 ")


def test_parse_rate_limits_both_windows(full):
    s = parse_rate_limits(full, NOW)
    assert {x.window for x in s} == {"five_hour", "seven_day"} and s[0].source == "statusline"
    assert s[0].used_pct == 23.4 and s[0].captured_at == NOW
    assert s[0].resets_at == datetime.fromtimestamp(1798045200, UTC)
    assert s[0].resets_at.tzinfo is UTC


def test_parse_rate_limits_absent():
    assert parse_rate_limits({}, NOW) == []


@pytest.mark.parametrize("limits", [None, "x", [], 5])
def test_parse_rate_limits_non_object(limits):
    assert parse_rate_limits({"rate_limits": limits}, NOW) == []


def test_parse_rate_limits_skips_malformed_and_keeps_unknown_windows():
    limits = {
        "five_hour": "x",
        "seven_day": {"used_percentage": "12"},
        "huge": {"used_percentage": 10**400},
        "seven_day_opus": {"used_percentage": 7, "resets_at": 1798045200.5},
        "no_reset": {"used_percentage": 8},
        "bad_reset": {"used_percentage": 9, "resets_at": 1e30},
    }
    s = {x.window: x for x in parse_rate_limits({"rate_limits": limits}, NOW)}
    assert set(s) == {"seven_day_opus", "no_reset", "bad_reset"}
    assert s["seven_day_opus"].resets_at == datetime.fromtimestamp(1798045200.5, UTC)
    assert s["no_reset"].resets_at is None and s["bad_reset"].resets_at is None


def test_run_prints_and_saves(tmp_path, full, out):
    run(json.dumps(full), out, tmp_path / "u.db", now=NOW)
    assert out.getvalue() == FULL_LINE + "\n"
    rows = saved(tmp_path / "u.db")
    assert len(rows) == 2 and rows["five_hour"].captured_at == NOW


def test_run_without_limits_saves_nothing(tmp_path, out):
    run((FIXTURES / "statusline_no_limits.json").read_text(encoding="utf-8"), out, tmp_path / "u.db")
    assert out.getvalue() == "Opus 5.5 ███░░░░░░░ 34%\n"
    assert not (tmp_path / "u.db").exists() or saved(tmp_path / "u.db") == {}


@pytest.mark.parametrize("stdin", ["", "not json", "[]", '{"rate_limits": {"five_hour": "x"}}', "[" * 100_000])
def test_run_never_raises(tmp_path, stdin, out):
    run(stdin, out, tmp_path / "u.db")
    assert out.getvalue() == "Claude ░░░░░░░░░░ 0%\n"


def test_run_prints_when_db_path_is_broken(tmp_path, full, out, caplog):
    run(json.dumps(full), out, tmp_path)  # a directory, not a database file
    assert out.getvalue() == FULL_LINE + "\n"
    assert "Could not save" in caplog.text


def test_run_prints_when_db_locked(tmp_path, full, out, caplog):
    db = tmp_path / "u.db"
    connect(db).close()
    with closing(sqlite3.connect(db, isolation_level=None)) as holder:
        holder.execute("BEGIN IMMEDIATE")
        start = time.perf_counter()
        run(json.dumps(full), out, db)
        elapsed = time.perf_counter() - start
        holder.execute("ROLLBACK")
    assert out.getvalue() == FULL_LINE + "\n"
    assert elapsed < 1
    assert "Could not save" in caplog.text
    assert "database is locked" in app_paths.log_path().read_text(encoding="utf-8")


def cli_run(args, home, stdin=b""):
    env = {**os.environ, "SYS_STAT_WIDGETS_HOME": str(home)}
    return subprocess.run([sys.executable, *args], input=stdin, env=env, capture_output=True, timeout=30)


def test_cli_end_to_end_under_300ms(widgets_home, full):
    connect(paths.db_path()).close()
    for window in full["rate_limits"].values():
        window["resets_at"] = time.time() + 3600  # the command goes by the real clock
    stdin = json.dumps(full).encode()
    times = []
    for _ in range(5):
        start = time.perf_counter()
        result = cli_run(["-m", "sys_stat_widgets.cli_tools.statusline"], widgets_home, stdin)
        times.append(time.perf_counter() - start)
        assert result.returncode == 0, result.stderr
        assert result.stdout.decode("utf-8").splitlines() == [FULL_LINE]
    assert len(saved(paths.db_path())) == 2
    # Shared CI runners are slower and noisier than a desktop; the 300 ms goal is checked locally.
    budget = 1.0 if os.environ.get("CI") == "true" else 0.3
    assert statistics.median(times) < budget, times


@pytest.mark.parametrize(
    "stdin", [b"", b"\xff\xfe garbage", b"\xef\xbb\xbf{}", b'{"model":{"display_name":"\\ud800"}}']
)
def test_cli_exits_zero_on_bad_bytes(widgets_home, stdin):
    result = cli_run(["-m", "sys_stat_widgets.cli_tools.statusline"], widgets_home, stdin)
    assert result.returncode == 0, result.stderr
    assert result.stdout.decode("utf-8").strip().endswith("0%")


def test_cli_reads_input_with_byte_order_mark(widgets_home, full):
    stdin = b"\xef\xbb\xbf" + json.dumps(full).encode()
    result = cli_run(["-m", "sys_stat_widgets.cli_tools.statusline"], widgets_home, stdin)
    assert result.stdout.decode("utf-8").strip() == FULL_LINE


def test_main_prints_and_exits_zero_on_unexpected_error(monkeypatch, capsys):
    calls = []

    def boom(*args, **kwargs):
        calls.append(args)
        raise BaseException("boom")

    monkeypatch.setattr(cli, "run", boom)
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(b"{}")))
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert len(calls) == 1
    assert exc.value.code == 0
    assert capsys.readouterr().out == "Claude ░░░░░░░░░░ 0%\n"


def test_statusline_imports_no_qt(widgets_home):
    code = (
        "import sys, sys_stat_widgets.cli_tools.statusline; "
        "print('PySide6' in sys.modules or 'sys_stat_widgets.win32' in sys.modules)"
    )
    result = cli_run(["-c", code], widgets_home)
    assert result.stdout.decode().strip() == "False", result.stderr


def test_main_does_not_print_twice_when_save_blows_up(monkeypatch, capsys):
    def print_then_boom(stdin_text, out, **kwargs):
        out.write("the line\n")
        raise BaseException("boom")

    monkeypatch.setattr(cli, "run", print_then_boom)
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(b"{}")))
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 0
    assert capsys.readouterr().out == "the line\n"


def test_an_idle_session_does_not_bring_back_old_limits(tmp_path, out):
    db = tmp_path / "u.db"
    reset = NOW.timestamp() + 3600

    def draw(minutes, used, resets_at=reset):
        data = {"rate_limits": {"five_hour": {"used_percentage": used, "resets_at": resets_at}}}
        run(json.dumps(data), out, db, datetime.fromtimestamp(NOW.timestamp() + 60 * minutes, UTC))

    draw(0, 50)
    draw(1, 10)
    draw(2, 90, reset - 7200)
    assert saved(db)["five_hour"].used_pct == 50
    draw(61, 2, reset + 18000)
    assert saved(db)["five_hour"].used_pct == 2
