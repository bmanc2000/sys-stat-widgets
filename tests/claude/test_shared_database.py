"""One file, two programs: sys-stat-widgets and claude-usage write to the same database at the same time."""

import json
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from sys_stat_widgets.claude import ingest, paths, statusline, store
from sys_stat_widgets.claude.models import LimitSnapshot, MessageUsage

ROOT = Path(__file__).parents[2]
FIXTURES = ROOT / "tests" / "fixtures" / "claude"
NOW = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)
# A copy of claude-usage, where there is one: in this folder, or in the one this is a worktree of.
_PLACES = [root / "build" / "ref" / "claude-usage" for root in (ROOT, *ROOT.parents[1:2])]
SOURCE = next((p for p in _PLACES if (p / "claude_usage" / "store.py").is_file()), None)
ROWS = 150

_OTHER_PROGRAM = """
import sys
from contextlib import closing
from datetime import UTC, datetime, timedelta
from claude_usage import store
from claude_usage.models import LimitSnapshot, MessageUsage

now = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)
print("ready", flush=True)
sys.stdin.readline()
for i in range(int(sys.argv[1])):
    at = now + timedelta(seconds=i)
    with closing(store.connect()) as conn:
        store.upsert_messages(conn, [MessageUsage(f"theirs{i}", "r", at, "claude-opus-5-6", "p", 1, 0, 0, 0)])
        store.upsert_messages(conn, [MessageUsage("both", "r", at, "claude-opus-5-6", "p", 5, 0, 0, 0)])
        store.save_limit_snapshots(conn, [LimitSnapshot("five_hour", i, None, at, "api")])
"""


def schema(conn):
    rows = conn.execute("SELECT type, name, sql FROM sqlite_master ORDER BY name").fetchall()
    # Comments and layout do not matter, but every column does.
    return [(kind, name, " ".join((sql or "").split())) for kind, name, sql in rows]


def test_same_schema_as_claude_usage(conn):
    with closing(sqlite3.connect(":memory:")) as theirs:
        theirs.executescript((FIXTURES / "usage_v3.sql").read_text(encoding="utf-8"))
        assert schema(theirs) == schema(conn)
        assert theirs.execute("PRAGMA user_version").fetchone()[0] == store.SCHEMA_VERSION == 3


@pytest.mark.skipif(SOURCE is None, reason="needs a copy of claude-usage in build/ref")
def test_both_programs_write_at_once(usage_db, conn):
    env = {**os.environ, "PYTHONPATH": str(SOURCE), "PYTHONDONTWRITEBYTECODE": "1"}
    command = [sys.executable, "-c", _OTHER_PROGRAM, str(ROWS)]
    other = subprocess.Popen(command, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    assert other.stdout.readline().strip() == "ready"
    other.stdin.write("go\n")
    other.stdin.flush()
    for i in range(ROWS):
        at = NOW + timedelta(seconds=i)
        with closing(store.connect()) as ours:
            store.upsert_messages(ours, [MessageUsage(f"ours{i}", "r", at, "claude-opus-5-6", "p", 1, 0, 0, 0)])
            store.upsert_messages(ours, [MessageUsage("both", "r", at, "claude-opus-5-6", "p", 5, 0, 0, 0)])
            store.save_limit_snapshots(ours, [LimitSnapshot("seven_day", i, None, at, "statusline")])
    other.communicate(timeout=60)
    assert other.returncode == 0
    with closing(store.connect(usage_db)) as both:
        (day,) = store.usage_by_day(both, date(2026, 1, 15), date(2026, 1, 15), UTC)
        assert sum(r.total for r in day.messages) == 2 * ROWS + 5  # each once, also the one both saved
        limits = store.latest_limits(both)
        assert {w: s.used_pct for w, s in limits.items()} == {"five_hour": ROWS - 1, "seven_day": ROWS - 1}
        assert both.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert schema(both) == schema(conn)


@pytest.fixture
def newer_db(usage_db):
    with closing(store.connect(usage_db)) as c:
        store.save_limit_snapshots(c, [LimitSnapshot("five_hour", 23.0, None, NOW, "statusline")])
        c.execute("ALTER TABLE limit_snapshot ADD COLUMN new_column TEXT")
        c.execute("PRAGMA user_version = 4")
    return usage_db


def test_a_newer_database_is_only_read(newer_db, claude_dir):
    with closing(store.connect(newer_db)) as c:
        before = "\n".join(c.iterdump())
        assert store.is_newer(c)
        assert store.latest_limits(c)["five_hour"].used_pct == 23
        project = claude_dir / "projects" / "p"
        project.mkdir()
        log = (FIXTURES / "session_dupes.jsonl").read_bytes()
        (project / "s.jsonl").write_bytes(log)
        for write in (
            lambda: ingest.ingest_all(c, paths.projects_dir()),
            lambda: store.save_limit_snapshots(c, [LimitSnapshot("five_hour", 1, None, NOW, "api")]),
            lambda: store.record_api_status(c, NOW, None),
            lambda: store.upsert_backfill(c, {(date(2026, 1, 1), "claude-opus-5-6"): 1}),
        ):
            with pytest.raises(store.NewerDatabaseError):
                write()
        assert "\n".join(c.iterdump()) == before
        assert c.execute("PRAGMA user_version").fetchone()[0] == 4


def test_the_status_line_says_nothing_about_a_newer_database(newer_db, capsys, caplog, root_logger):
    text = json.dumps({"rate_limits": {"five_hour": {"used_percentage": 50}}})
    statusline.run(text, sys.stdout)
    assert capsys.readouterr().out.endswith("5h 50%\n")
    assert caplog.text == ""
    with closing(store.connect(newer_db)) as c:
        assert store.latest_limits(c)["five_hour"].used_pct == 23


def test_a_database_that_became_newer_meanwhile(usage_db):
    with closing(store.connect(usage_db)) as ours, closing(sqlite3.connect(usage_db)) as theirs:
        theirs.execute("PRAGMA user_version = 4")
        with pytest.raises(store.NewerDatabaseError):
            store.record_api_status(ours, NOW, None)
