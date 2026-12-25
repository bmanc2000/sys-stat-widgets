"""Tests for the SQLite store."""

import sqlite3
import threading
import time
from contextlib import closing
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from sys_stat_widgets.claude.models import LimitSnapshot, MessageUsage
from sys_stat_widgets.claude.store import (
    SCHEMA_VERSION,
    ApiStatus,
    IngestState,
    UsageRow,
    connect,
    get_api_status,
    get_ingest_state,
    is_damage,
    latest_capture,
    latest_limits,
    record_api_status,
    save_limit_snapshots,
    set_aside,
    set_ingest_state,
    upsert_backfill,
    upsert_messages,
    usage_by_day,
)

T0 = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)
NAIVE = datetime(2026, 12, 23, 12, 0)  # noqa: DTZ001  naive on purpose: the store must reject it
LA = ZoneInfo("America/Los_Angeles")


@pytest.fixture
def conn(tmp_path):
    with closing(connect(tmp_path / "u.db")) as c:
        yield c


def snap(at=T0, pct=10.0, window="five_hour", source="statusline", resets_at=None):
    return LimitSnapshot(window, pct, resets_at, at, source)


def msg(mid="m1", rid="r1", ts=T0, model="claude-opus-5-5", tokens=(1, 2, 3, 4)):
    return MessageUsage(mid, rid, ts, model, "proj", *tokens)


def count(conn, table):
    return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def test_connect_creates_schema_and_wal(conn):
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION == 3
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert conn.execute("PRAGMA busy_timeout").fetchone()[0] == 5000
    assert conn.row_factory is sqlite3.Row
    names = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master")}
    expected = {"limit_snapshot", "limit_snapshot_window_time", "message_usage", "message_usage_ts", "daily_backfill"}
    assert expected | {"ingest_file", "api_status"} <= names


def test_v1_database_migrates_to_latest(tmp_path):
    from sys_stat_widgets.claude import store

    path = tmp_path / "v1.db"
    with closing(sqlite3.connect(path, isolation_level=None)) as raw:
        for statement in store.MIGRATIONS[0].split(";"):
            raw.execute(statement)
        raw.execute("PRAGMA user_version = 1")
        raw.execute(
            "INSERT INTO message_usage VALUES ('m', 'r', ?, 'claude-opus-5-5', 'p', 1, 2, 3, 4)", (T0.isoformat(),)
        )
    with closing(connect(path)) as c:
        assert c.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        index = c.execute("SELECT sql FROM sqlite_master WHERE name = 'message_usage_ts'").fetchone()
        assert index is not None and "message_usage(ts," in "".join(index[0].split())
        assert count(c, "message_usage") == 1


def test_v2_database_migrates_to_v3_keeping_messages(tmp_path):
    from sys_stat_widgets.claude import store

    path = tmp_path / "v2.db"
    with closing(sqlite3.connect(path, isolation_level=None)) as raw:
        for statement in ";".join(store.MIGRATIONS[:2]).split(";"):
            raw.execute(statement)
        raw.execute("PRAGMA user_version = 2")
        raw.execute(
            "INSERT INTO message_usage VALUES ('m1', 'r1', ?, 'claude-opus-5-5', 'proj', 1, 2, 3, 4)",
            (T0.isoformat(),),
        )
        raw.execute("INSERT INTO ingest_file VALUES ('a.jsonl', 10, 1.5, 10)")
    with closing(connect(path)) as c:
        row = c.execute("SELECT * FROM message_usage").fetchone()
        assert tuple(row)[5:] == (1, 2, 3, 4, None, None)
        assert get_ingest_state(c, "a.jsonl") is None  # so the log is read again
        upsert_messages(c, [replace(msg(), cache_write_1h_tokens=3, fast=True)])
        row = c.execute("SELECT * FROM message_usage").fetchone()
        assert (row["cache_write_1h_tokens"], row["fast"]) == (3, 1)


def test_connect_defaults_to_data_dir(widgets_home):
    with closing(connect()):
        pass
    assert (widgets_home / "claude.db").is_file()


def test_connect_twice_is_idempotent(tmp_path):
    with closing(connect(tmp_path / "u.db")) as first:
        save_limit_snapshots(first, [snap()])
    with closing(connect(tmp_path / "u.db")) as second:
        assert second.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        assert count(second, "limit_snapshot") == 1


def test_connect_from_many_openers_at_once(tmp_path):
    errors = []

    def opener(path, barrier):
        barrier.wait()
        try:
            connect(path).close()
        except Exception as exc:
            errors.append(exc)

    for i in range(20):
        barrier = threading.Barrier(8)
        threads = [threading.Thread(target=opener, args=(tmp_path / f"{i}.db", barrier)) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
    assert errors == []


@pytest.mark.parametrize(
    ("second", "rows"),
    [
        (snap(T0 + timedelta(seconds=30)), 1),
        (snap(T0 + timedelta(seconds=90)), 2),
        (snap(T0 + timedelta(seconds=10), pct=11.0), 2),
        (snap(T0 + timedelta(seconds=10), resets_at=T0 + timedelta(hours=1)), 2),
        (snap(T0 + timedelta(seconds=10), source="api"), 2),
        (snap(T0 + timedelta(seconds=10), window="seven_day"), 2),
    ],
)
def test_snapshot_dedupe(conn, second, rows):
    assert save_limit_snapshots(conn, [snap()]) == 1
    assert save_limit_snapshots(conn, [second]) == rows - 1
    assert count(conn, "limit_snapshot") == rows


def test_snapshot_dedupe_compares_with_same_source(conn):
    save_limit_snapshots(conn, [snap(), snap(T0 + timedelta(seconds=5), pct=50.0, source="api")])
    assert save_limit_snapshots(conn, [snap(T0 + timedelta(seconds=10))]) == 0


def test_latest_limits_newest_across_sources(conn):
    reset = T0 + timedelta(hours=5)
    newer = snap(T0 + timedelta(seconds=1), pct=20.0, source="api", resets_at=reset)
    weekly = snap(window="seven_day", pct=30.0)
    save_limit_snapshots(conn, [snap(), newer, weekly])
    assert latest_limits(conn) == {"five_hour": newer, "seven_day": weekly}


def test_latest_capture(conn):
    assert latest_capture(conn, "statusline") is None
    save_limit_snapshots(conn, [snap(), snap(T0 + timedelta(microseconds=5), pct=11.0)])
    assert latest_capture(conn, "statusline") == T0 + timedelta(microseconds=5)
    assert latest_capture(conn, "api") is None


def test_timestamps_stored_as_utc(conn):
    local = T0.astimezone(timezone(timedelta(hours=-8)))
    save_limit_snapshots(conn, [snap(local, resets_at=local + timedelta(hours=1))])
    row = conn.execute("SELECT captured_at, resets_at FROM limit_snapshot").fetchone()
    assert tuple(row) == (T0.isoformat(), (T0 + timedelta(hours=1)).isoformat())


@pytest.mark.parametrize(
    "write",
    [
        lambda c: save_limit_snapshots(c, [snap(), snap(NAIVE, window="seven_day")]),
        lambda c: save_limit_snapshots(c, [snap(resets_at=NAIVE)]),
        lambda c: upsert_messages(c, [msg(), msg(mid="m2", ts=NAIVE)]),
        lambda c: record_api_status(c, NAIVE, None),
    ],
)
def test_naive_datetimes_rejected_without_partial_writes(conn, write):
    with pytest.raises(ValueError):
        write(conn)
    assert not conn.in_transaction
    for table in ("limit_snapshot", "message_usage", "api_status"):
        assert count(conn, table) == 0


def test_upsert_last_copy_wins(conn):
    assert upsert_messages(conn, [msg(tokens=(1, 5, 0, 0))]) == 1
    assert upsert_messages(conn, iter([msg(tokens=(1, 9, 0, 0))])) == 1
    assert count(conn, "message_usage") == 1
    assert conn.execute("SELECT output_tokens FROM message_usage").fetchone()[0] == 9


def test_ingest_state_roundtrip(conn):
    assert get_ingest_state(conn, "a.jsonl") is None
    set_ingest_state(conn, IngestState("a.jsonl", 10, 1.5, 8))
    set_ingest_state(conn, IngestState("a.jsonl", 20, 2.5, 20))
    assert get_ingest_state(conn, "a.jsonl") == IngestState("a.jsonl", 20, 2.5, 20)


def totals(day):
    """Tokens by model, and whether they come from the backfill."""
    return {r.model: r.total for r in day.messages} | day.backfill, bool(day.backfill)


def test_usage_by_day_local_day_buckets(conn):
    upsert_messages(
        conn,
        [
            msg(mid="a", ts=datetime(2026, 12, 23, 7, 59, tzinfo=UTC)),
            msg(mid="b", ts=datetime(2026, 12, 23, 8, 1, tzinfo=UTC), model="claude-haiku-4-5"),
        ],
    )
    first, second = usage_by_day(conn, date(2026, 12, 22), date(2026, 12, 23), tz=LA)
    assert first.day == date(2026, 12, 22)
    assert first.messages == [UsageRow("claude-opus-5-5", False, False, 1, 2, 3, 4, 0)]
    assert second.day == date(2026, 12, 23)
    assert totals(second) == ({"claude-haiku-4-5": 10}, False)


def test_usage_by_day_backfill_only_for_empty_days(conn):
    d1, d2 = date(2026, 12, 1), date(2026, 12, 2)
    upsert_backfill(conn, {(d1, "claude-sonnet-5-6"): 100, (d1, "claude-sonnet-4"): 1, (d2, "claude-opus-5-5"): 999})
    upsert_messages(conn, [msg(ts=datetime(2026, 12, 2, 12, tzinfo=UTC))])
    first, second = usage_by_day(conn, d1, d2, tz=UTC)
    assert totals(first) == ({"claude-sonnet-5-6": 100, "claude-sonnet-4": 1}, True)
    assert totals(second) == ({"claude-opus-5-5": 10}, False)


def test_upsert_backfill_keeps_days_missing_from_later_loads(conn):
    d1, d2 = date(2026, 12, 1), date(2026, 12, 2)
    upsert_backfill(conn, {(d1, "claude-opus-5-5"): 5, (d2, "claude-opus-5-5"): 6})
    upsert_backfill(conn, {(d2, "claude-opus-5-5"): 7})
    first, second = usage_by_day(conn, d1, d2, tz=UTC)
    assert [sum(d.backfill.values()) for d in (first, second)] == [5, 7]


def test_usage_by_day_has_every_day(conn):
    d = date(2026, 12, 1)
    days = usage_by_day(conn, d, d + timedelta(days=6))
    assert [x.day for x in days] == [d + timedelta(days=i) for i in range(7)]
    assert all(totals(x) == ({}, False) for x in days)


def test_usage_by_day_groups_by_what_decides_the_price(conn):
    haiku = msg(model="claude-haiku-5-5", tokens=(1, 5, 0, 99_999))
    upsert_messages(
        conn,
        [
            haiku,
            replace(haiku, message_id="m2", cache_write_1h_tokens=9, fast=False),
            replace(haiku, message_id="m3", cache_read_tokens=1),  # 100,001 tokens of prompt
            replace(haiku, message_id="m4", fast=True),
        ],
    )
    (day,) = usage_by_day(conn, T0.date(), T0.date(), tz=UTC)
    model = "claude-haiku-5-5"
    assert sorted(day.messages, key=lambda r: (r.long_prompt, r.fast)) == [
        UsageRow(model, False, False, 2, 10, 0, 199_998, 9),
        UsageRow(model, False, True, 1, 5, 0, 99_999, 0),
        UsageRow(model, True, False, 1, 5, 1, 99_999, 0),
    ]
    assert day.backfill == {}


@pytest.mark.parametrize(
    ("zone", "day"),
    [
        ("Asia/Kathmandu", date(2026, 12, 23)),  # +5:45
        ("Asia/Kolkata", date(2026, 12, 23)),  # +5:30
        ("Pacific/Kiritimati", date(2026, 12, 23)),  # +14
        ("America/Los_Angeles", date(2026, 3, 8)),  # 23 hours long
        ("America/Los_Angeles", date(2026, 11, 1)),  # 25 hours long
        ("America/Havana", date(2026, 3, 8)),  # midnight doesn't exist
        ("America/Havana", date(2026, 11, 1)),  # midnight happens twice
    ],
)
def test_usage_by_day_edges_match_the_local_date(conn, zone, day):
    tz = ZoneInfo(zone)
    noon = datetime(day.year, day.month, day.day, 12, tzinfo=tz).astimezone(UTC)
    times = [noon + timedelta(minutes=15 * i, microseconds=us) for i in range(-120, 120) for us in (-1, 0, 1)]
    upsert_messages(conn, [msg(mid=f"m{i}", ts=ts, tokens=(1, 0, 0, 0)) for i, ts in enumerate(times)])
    days = usage_by_day(conn, day - timedelta(days=1), day + timedelta(days=1), tz)
    for d in days:
        assert sum(r.input for r in d.messages) == sum(ts.astimezone(tz).date() == d.day for ts in times)


def test_api_status_roundtrip(conn):
    assert get_api_status(conn) == ApiStatus(None, None, None)
    record_api_status(conn, T0, None)
    assert get_api_status(conn) == ApiStatus(T0, T0, None)
    later = T0 + timedelta(minutes=5)
    record_api_status(conn, later, "offline")
    assert get_api_status(conn) == ApiStatus(later, T0, "offline")
    record_api_status(conn, later, None)
    assert get_api_status(conn) == ApiStatus(later, later, None)


def test_writer_waits_for_lock_then_gives_up(tmp_path):
    path = tmp_path / "u.db"
    with closing(connect(path)) as holder, closing(connect(path, busy_timeout_ms=200)) as waiter:
        holder.execute("BEGIN IMMEDIATE")
        start = time.monotonic()
        with pytest.raises(sqlite3.OperationalError):
            save_limit_snapshots(waiter, [snap()])
        assert 0.1 < time.monotonic() - start < 2
        assert not waiter.in_transaction
        holder.rollback()
        assert save_limit_snapshots(waiter, [snap()]) == 1


# --- an idle session passes old limits --------------------------------------------------------

RESET = T0 + timedelta(hours=2)


def told(minutes, pct, resets_at=RESET, source="statusline"):
    return snap(T0 + timedelta(minutes=minutes), pct, source=source, resets_at=resets_at)


@pytest.mark.parametrize(
    "old",
    [
        told(5, 20.0),  # less use
        told(5, 90.0, RESET - timedelta(hours=5)),  # an earlier window
        told(5, 90.0, T0 + timedelta(minutes=5)),  # one that has ended
        told(5, 20.0, None),
    ],
)
@pytest.mark.parametrize("source", ["statusline", "api"])
def test_what_an_idle_session_says_is_not_the_current_state(conn, old, source):
    known = told(0, 40.0, source=source)
    save_limit_snapshots(conn, [known])
    assert save_limit_snapshots(conn, [old]) == 0
    # claude-usage's status line does save it.
    resets = old.resets_at and old.resets_at.isoformat()
    conn.execute(
        "INSERT INTO limit_snapshot (captured_at, source, window, used_pct, resets_at) VALUES (?, ?, ?, ?, ?)",
        (old.captured_at.isoformat(), old.source, old.window, old.used_pct, resets),
    )
    assert latest_limits(conn) == {"five_hour": known}
    more = told(6, 41.0, RESET + timedelta(seconds=0.4))  # from a session that is used
    assert save_limit_snapshots(conn, [more]) == 1
    assert latest_limits(conn) == {"five_hour": more}


def test_limits_that_start_again_count_at_once(conn):
    save_limit_snapshots(conn, [told(0, 80.0)])
    again = told(125, 1.0, RESET + timedelta(hours=5))
    save_limit_snapshots(conn, [again])
    save_limit_snapshots(conn, [told(126, 80.0)])
    assert latest_limits(conn) == {"five_hour": again}
    early = told(130, 0.0, RESET + timedelta(hours=9))  # before the time that was known
    save_limit_snapshots(conn, [early])
    assert latest_limits(conn) == {"five_hour": early}


def test_the_answer_of_the_endpoint_always_counts(conn):
    answer = told(10, 5.0, source="api")
    save_limit_snapshots(conn, [told(0, 80.0), answer])
    assert latest_limits(conn) == {"five_hour": answer}
    save_limit_snapshots(conn, [told(10.2, 80.0)])
    same = told(10.5, 5.0, source="api")
    save_limit_snapshots(conn, [same])  # not a repeat, as something else was said in between
    assert latest_limits(conn) == {"five_hour": same}


# --- the PC's time zone -----------------------------------------------------------------------


def test_days_begin_where_the_pc_is_now(conn, monkeypatch):
    """Python itself keeps the time zone it found at the start."""
    from sys_stat_widgets.win32 import localtime

    tokyo, to_utc = localtime.find_zone("Asia/Tokyo"), localtime.to_utc
    monkeypatch.setattr(localtime, "to_utc", lambda at, zone=None: to_utc(at, zone or tokyo))
    midnight = datetime(2026, 12, 23, 15, tzinfo=UTC)
    upsert_messages(conn, [msg(ts=midnight - timedelta(minutes=1)), msg("m2", ts=midnight)])
    days = usage_by_day(conn, date(2026, 12, 23), date(2026, 12, 24))
    assert [len(d.messages) for d in days] == [1, 1]


# --- a damaged file ---------------------------------------------------------------------------


def test_a_damaged_database_is_put_aside_under_another_name(tmp_path):
    path = tmp_path / "claude.db"
    path.write_bytes(b"not a database at all" * 100)
    with pytest.raises(sqlite3.DatabaseError) as error:
        connect(path)
    assert is_damage(error.value)
    assert set_aside(path)
    (kept,) = tmp_path.glob("claude.damaged-*.db")
    assert kept.read_bytes().startswith(b"not a database")
    assert not path.exists()
    with closing(connect(path)):
        assert set_aside(path)  # one that is in order stays
    assert path.exists()
