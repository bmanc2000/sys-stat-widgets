"""Tests for session-log and stats-cache ingestion."""

import builtins
import json
import logging
import os
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from sys_stat_widgets.claude import ingest
from sys_stat_widgets.claude.ingest import ingest_all, ingest_file, load_backfill, parse_line
from sys_stat_widgets.claude.paths import long_path
from sys_stat_widgets.claude.store import get_ingest_state, usage_by_day

FIX = Path(__file__).parents[1] / "fixtures" / "claude"
D = date(2026, 12, 14)


def record(mid="msg_1", rid="req_1", model="claude-opus-5-6", ts="2026-12-23T17:18:47.202Z", output=294, **extra):
    usage = {
        "input_tokens": 2,
        "cache_creation_input_tokens": 107040,
        "cache_read_input_tokens": 40299,
        "output_tokens": output,
    }
    message = {"id": mid, "model": model, "content": [], "usage": usage}
    return {"type": "assistant", "timestamp": ts, "requestId": rid, "message": message, **extra}


def line(**kwargs):
    return json.dumps(record(**kwargs))


def data(*lines):
    return "".join(f"{x}\n" for x in lines).encode()


def backfilled(conn, *days):
    """Tokens per day that come from the backfill."""
    return [sum(d.backfill.values()) for day in days for d in usage_by_day(conn, day, day)]


def rows(conn):
    return conn.execute("SELECT * FROM message_usage ORDER BY message_id").fetchall()


def ids(conn):
    return [r["message_id"] for r in rows(conn)]


def append(path, content):
    with path.open("ab") as f:
        f.write(content)


@pytest.fixture
def log(tmp_path):
    return tmp_path / "session.jsonl"


def test_parse_line_assistant():
    m = parse_line(line(), "proj")
    assert (m.input_tokens, m.output_tokens, m.cache_read_tokens, m.cache_write_tokens) == (2, 294, 40299, 107040)
    assert (m.message_id, m.request_id, m.model, m.project) == ("msg_1", "req_1", "claude-opus-5-6", "proj")
    assert m.ts == datetime(2026, 12, 23, 17, 18, 47, 202000, UTC)


def test_parse_line_missing_or_null_counts_are_zero():
    rec = record()
    rec["message"]["usage"] = {"input_tokens": None, "output_tokens": 5, "cache_read_input_tokens": "7"}
    m = parse_line(json.dumps(rec), "p")
    assert (m.input_tokens, m.output_tokens, m.cache_read_tokens, m.cache_write_tokens) == (0, 5, 0, 0)


@pytest.mark.parametrize(
    ("extra", "expected"),
    [
        ({}, (None, None)),
        ({"cache_creation": {"ephemeral_1h_input_tokens": 100}, "speed": "fast"}, (100, True)),
        ({"cache_creation": {"ephemeral_1h_input_tokens": 0}, "speed": "standard"}, (0, False)),
        ({"cache_creation": {"ephemeral_1h_input_tokens": 107041}}, (107040, None)),  # at most all of the writes
        ({"cache_creation": {"ephemeral_1h_input_tokens": "5"}, "speed": 1}, (None, None)),
        ({"cache_creation": {"ephemeral_1h_input_tokens": -1}, "speed": None}, (None, None)),
        ({"cache_creation": {"ephemeral_1h_input_tokens": True}, "speed": ["fast"]}, (None, None)),
        ({"cache_creation": {}, "speed": {}}, (None, None)),
        ({"cache_creation": [1]}, (None, None)),
    ],
)
def test_parse_line_cost_details(extra, expected):
    rec = record()
    rec["message"]["usage"] |= extra
    m = parse_line(json.dumps(rec), "p")
    assert (m.cache_write_1h_tokens, m.fast) == expected
    assert m.cache_write_tokens == 107040


@pytest.mark.parametrize(
    "text",
    [
        '{"type":"user"}',
        "{bad json",
        "",
        "[1]",
        "[" * 100_000,
        '{"type":"assistant","message":{"model":"<synthetic>","usage":{}}}',
        '{"type":"assistant","message":"x"}',
        line(model="<synthetic>"),
        line(model=""),
        line(mid=""),
        line(mid=5),
        line(rid=None),
        line(ts="yesterday"),
        line(ts=None),
        line(ts="2026-12-23T17:18:47"),
        line(ts="0001-01-01T00:00:00+05:00"),
        json.dumps({**record(), "type": "system"}),
        json.dumps({**record(), "message": {"id": "m", "model": "claude-opus-5-6"}}),
    ],
)
def test_parse_line_skips(text):
    assert parse_line(text, "p") is None


def test_ingest_dedupes_streaming_copies(conn, log):
    log.write_bytes((FIX / "session_dupes.jsonl").read_bytes())
    assert ingest_file(conn, log, "proj") == 1
    (row,) = rows(conn)
    assert row["output_tokens"] == 294  # the last of the 24 copies


def test_ingest_unchanged_file_does_nothing(conn, log):
    log.write_bytes(data(line()))
    assert ingest_file(conn, log, "p") == 1
    assert ingest_file(conn, log, "p") == 0


def test_ingest_incremental_reads_only_new_bytes(conn, log):
    log.write_bytes(data(line()))
    ingest_file(conn, log, "p")
    append(log, data(line(mid="msg_2")))
    assert ingest_file(conn, log, "p") == 1
    assert ids(conn) == ["msg_1", "msg_2"]
    st = get_ingest_state(conn, str(log))
    assert st.offset == st.size == log.stat().st_size
    assert st.mtime == log.stat().st_mtime


def test_ingest_partial_last_line_waits(conn, log):
    half = data(line(mid="msg_2"))
    log.write_bytes(half[:40])
    assert ingest_file(conn, log, "p") == 0
    assert get_ingest_state(conn, str(log)).offset == 0
    append(log, half[40:])
    assert ingest_file(conn, log, "p") == 1
    assert ids(conn) == ["msg_2"]


def test_ingest_file_shrank_restarts(conn, log):
    log.write_bytes(data(line(), line(mid="msg_2")))
    ingest_file(conn, log, "p")
    log.write_bytes(data(line(output=1)))
    assert ingest_file(conn, log, "p") == 1
    assert ids(conn) == ["msg_1", "msg_2"]
    assert rows(conn)[0]["output_tokens"] == 1
    assert get_ingest_state(conn, str(log)).offset == log.stat().st_size


def test_ingest_file_replaced_with_longer_content_restarts(conn, log):
    old = data(line(mid="old_1"), line(mid="old_2"))
    log.write_bytes(old)
    ingest_file(conn, log, "p")
    new = data(*(line(mid=f"new_{i}", model="claude-sonnet-5-6") for i in range(1, 5)))
    assert len(new) > len(old)
    assert new[len(old) - 1 : len(old)] != b"\n"
    log.write_bytes(new)
    assert ingest_file(conn, log, "p") == 4
    assert ids(conn) == ["new_1", "new_2", "new_3", "new_4", "old_1", "old_2"]


def test_ingest_file_shrank_below_size_but_not_offset_restarts(conn, log):
    first = data(line())
    log.write_bytes(first + b"x" * (2 * len(first)))  # a long partial line: size > offset
    ingest_file(conn, log, "p")
    st = get_ingest_state(conn, str(log))
    new = data(line(mid="msg_2"), line(mid="msg_3"))
    assert st.offset == len(first) <= len(new) < st.size
    assert new[st.offset - 1 : st.offset] == b"\n"  # only the size shows the replacement
    log.write_bytes(new)
    assert ingest_file(conn, log, "p") == 2
    assert ids(conn) == ["msg_1", "msg_2", "msg_3"]


def test_ingest_non_utf8_bytes(conn, log):
    log.write_bytes(data(line()) + b'{"x":"\xff"}\n' + data(line(mid="msg_2")))
    assert ingest_file(conn, log, "p") == 2
    assert get_ingest_state(conn, str(log)).offset == log.stat().st_size


def test_ingest_all_project_is_first_folder(conn, claude_dir):
    projects = claude_dir / "projects"
    (projects / "proj-a" / "sub" / "deeper").mkdir(parents=True)
    (projects / "proj-a" / "sub" / "deeper" / "s.jsonl").write_bytes(data(line()))
    (projects / "proj-a" / "notes.txt").write_bytes(data(line(mid="msg_2")))
    assert ingest_all(conn, projects) == 1
    assert [r["project"] for r in rows(conn)] == ["proj-a"]
    assert get_ingest_state(conn, str(projects / "proj-a" / "sub" / "deeper" / "s.jsonl")) is not None


def test_ingest_all_missing_dir(conn, tmp_path):
    assert ingest_all(conn, tmp_path / "nope") == 0


def test_ingest_all_locked_file_does_not_stop_others(conn, claude_dir, monkeypatch, caplog):
    project = claude_dir / "projects" / "p"
    project.mkdir()
    (project / "locked.jsonl").write_bytes(data(line()))
    (project / "ok.jsonl").write_bytes(data(line(mid="msg_2")))

    def fake_open(file, *args, **kwargs):
        if str(file).endswith("locked.jsonl"):
            raise PermissionError(13, "Permission denied", str(file))
        return builtins.open(file, *args, **kwargs)  # noqa: PTH123  stands in for ingest's builtin open()

    monkeypatch.setattr(ingest, "open", fake_open, raising=False)
    with caplog.at_level(logging.WARNING):
        assert ingest_all(conn, claude_dir / "projects") == 1
    assert ids(conn) == ["msg_2"]
    assert "locked.jsonl" in caplog.text
    assert "claude-opus" not in caplog.text


def test_ingest_long_path(conn, claude_dir):
    projects = claude_dir / "projects"
    deep = projects / "proj-long"
    for i in range(6):
        deep /= f"{i}" * 50
    os.makedirs(long_path(deep))  # noqa: PTH103  \\?\ long-path string, as ingest uses
    path = deep / "session.jsonl"
    assert len(str(path)) > 260
    with open(long_path(path), "wb") as f:  # noqa: PTH123  \\?\ long-path string, as ingest uses
        f.write(data(line()))
    assert ingest_all(conn, projects) == 1
    assert rows(conn)[0]["project"] == "proj-long"
    assert get_ingest_state(conn, str(path)) is not None


def test_backfill_matches_stats_total(conn):
    assert load_backfill(conn, FIX / "stats_cache.json") == 2
    assert backfilled(conn, D) == [12611159]


def test_backfill_missing_or_bad_file_keeps_existing_rows(conn, tmp_path):
    load_backfill(conn, FIX / "stats_cache.json")
    assert load_backfill(conn, tmp_path / "nope.json") == 0
    bad = tmp_path / "bad.json"
    for content in (b"{bad", b"\xff", b"[]", b'{"dailyModelTokens": 5}'):
        bad.write_bytes(content)
        assert load_backfill(conn, bad) == 0
    assert backfilled(conn, D) == [12611159]


def test_backfill_keeps_days_the_cache_dropped(conn, tmp_path):
    cache = tmp_path / "stats-cache.json"

    def write(days):
        entries = [{"date": d, "tokensByModel": {"claude-opus-5-5": n}} for d, n in days]
        cache.write_text(json.dumps({"dailyModelTokens": entries}), encoding="utf-8")

    write([("2026-12-01", 5), ("2026-12-02", 6)])
    load_backfill(conn, cache)
    write([("2026-12-02", 7)])
    load_backfill(conn, cache)
    assert backfilled(conn, date(2026, 12, 1), date(2026, 12, 2)) == [5, 7]


def test_backfill_skips_malformed_entries(conn, tmp_path):
    entries = [
        5,
        {"date": "not-a-date", "tokensByModel": {"claude-opus-5-5": 1}},
        {"date": "2026-12-14"},
        {"date": 20261214, "tokensByModel": {"claude-opus-5-5": 1}},
        {"date": "2026-12-14", "tokensByModel": {"a": "1", "b": None, "c": -1, "d": True, "": 4, "e": 2**70, "ok": 7}},
    ]
    stats = tmp_path / "stats.json"
    stats.write_text(json.dumps({"dailyModelTokens": entries}))
    assert load_backfill(conn, stats) == 1
    assert backfilled(conn, D) == [7]


def test_one_bad_line_or_file_stops_nothing(conn, tmp_path, monkeypatch):
    """Half a character is allowed in JSON and in file names, but not in SQLite."""
    folder = tmp_path / "projects" / "half \ud83d"
    folder.mkdir(parents=True)
    lines = line(model="claude-\ud83d"), line(mid="\udc00"), line(mid="msg_9")
    (folder / "a.jsonl").write_bytes(data(*lines))
    (folder / "b.jsonl").write_bytes(data(line(mid="msg_2")))
    assert ingest_all(conn, tmp_path / "projects") == 4
    assert ingest_all(conn, tmp_path / "projects") == 0  # and not read again
    assert {"msg_1", "msg_2", "msg_9"} < set(ids(conn))

    read = ingest.ingest_file

    def fail_for_one(conn, path, project):
        if path.name == "a.jsonl":
            raise ValueError("something unforeseen")
        return read(conn, path, project)

    monkeypatch.setattr(ingest, "ingest_file", fail_for_one)
    append(folder / "b.jsonl", data(line(mid="msg_3")))
    assert ingest_all(conn, tmp_path / "projects") == 1


def test_a_backfill_with_half_a_character(conn, tmp_path):
    cache = tmp_path / "stats-cache.json"
    cache.write_text(json.dumps({"dailyModelTokens": [{"date": "2026-12-14", "tokensByModel": {"x\ud83d": 5}}]}))
    assert load_backfill(conn, cache) == 1
    assert backfilled(conn, D) == [5]
