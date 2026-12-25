"""Tests for the view model: database state plus the current time to what the UI shows."""

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from sys_stat_widgets.claude import store
from sys_stat_widgets.claude.models import LimitSnapshot, MessageUsage, Split, Usage
from sys_stat_widgets.claude.view import (
    LastPoll,
    bar_color,
    build_view,
    empty_view,
    format_age,
    format_cost,
    format_reset,
    format_tokens,
    share,
    window_label,
)
from sys_stat_widgets.config import Config

TZ = ZoneInfo("America/Los_Angeles")
NOW = datetime(2026, 12, 23, 9, 18, tzinfo=TZ).astimezone(UTC)  # a Wednesday
FRIDAY = datetime(2026, 12, 25, 12, 0, tzinfo=TZ).astimezone(UTC)
MONDAY_9AM = datetime(2026, 12, 28, 9, 0, tzinfo=TZ).astimezone(UTC)
RESET_TEXT = "Has reset, waiting for new data"
EMPTY_TEXT = "No data yet · open Claude Code"


def snap(window, pct=10.0, resets_in=timedelta(hours=2), age=timedelta(minutes=3), source="statusline"):
    resets_at = None if resets_in is None else NOW + resets_in
    return LimitSnapshot(window, pct, resets_at, NOW - age, source)


def message(n, ts, tokens):
    return MessageUsage(f"m{n}", f"r{n}", ts, "claude-opus-5-5", "p", tokens, 0, 0, 0)


def view(conn, **kwargs):
    kwargs.setdefault("tz", TZ)
    return build_view(conn, NOW, Config(), kwargs.pop("plan", None), **kwargs)


def row(conn, key="five_hour"):
    return next(r for r in view(conn).limits if r.key == key)


@pytest.mark.parametrize(
    "n,s",
    [
        (0, "0"),
        (999, "999"),
        (1_000, "1.0K"),
        (12_300, "12.3K"),
        (999_900, "999.9K"),
        (999_960, "1.0M"),
        (4_500_000, "4.5M"),
        (999_960_000, "1.0B"),
        (1_200_000_000, "1.2B"),
        (1_500_000_000_000, "1500.0B"),
    ],
)
def test_format_tokens(n, s):
    assert format_tokens(n) == s


@pytest.mark.parametrize(
    "dollars,s",
    [
        (0, "$0"),
        (0.0001, "<$0.01"),
        (0.0099, "<$0.01"),
        (0.01, "$0.01"),
        (0.42, "$0.42"),
        (9.8, "$9.80"),
        (9.994, "$9.99"),
        (9.996, "$10"),
        (47.3, "$47"),
        (999.6, "$1,000"),
        (1234.4, "$1,234"),
        (9999.4, "$9,999"),
        (9999.6, "$10.0K"),
        (12_345, "$12.3K"),
        (999_960, "$1.0M"),
    ],
)
def test_format_cost(dollars, s):
    assert format_cost(dollars) == s


@pytest.mark.parametrize(
    "part,whole,s",
    [
        (26, 100, "26%"),
        (1, 3, "33%"),
        (0.001, 100, "<1%"),
        (0.9, 100, "<1%"),
        (1, 100, "1%"),
        (0, 100, "0%"),
        (0, 0, "0%"),
        (5, 0, "0%"),
        (7, 7, "100%"),
    ],
)
def test_share(part, whole, s):
    assert share(part, whole) == s


@pytest.mark.parametrize(
    "seconds,s",
    [
        (0, "just now"),
        (59.9, "just now"),
        (60, "1 min ago"),
        (3599, "59 min ago"),
        (3600, "1h ago"),
        (7300, "2h ago"),
        (90_000, "25h ago"),
    ],
)
def test_format_age(seconds, s):
    assert format_age(seconds) == s


@pytest.mark.parametrize(
    "delta,s",
    [
        (timedelta(hours=2, minutes=14), "Resets in 2h 14m · 11:32 AM"),
        (timedelta(hours=2, minutes=14, seconds=59), "Resets in 2h 14m · 11:32 AM"),
        (timedelta(hours=1), "Resets in 1h 0m · 10:18 AM"),
        (timedelta(minutes=45), "Resets in 45m · 10:03 AM"),
        (timedelta(hours=3), "Resets in 3h 0m · 12:18 PM"),
        (timedelta(hours=15), "Resets in 15h 0m · 12:18 AM"),
        (timedelta(hours=23, minutes=59), "Resets in 23h 59m · 9:17 AM"),
        (timedelta(hours=24), "Resets Thu 9:18 AM"),
        (timedelta(0), RESET_TEXT),
        (timedelta(minutes=-1), RESET_TEXT),
    ],
)
def test_format_reset(delta, s):
    assert format_reset(NOW + delta, NOW, TZ) == s


def test_format_reset_weekday():
    assert format_reset(MONDAY_9AM, FRIDAY, TZ) == "Resets Mon 9:00 AM"


def test_format_reset_defaults_to_system_local_time():
    local = (NOW + timedelta(hours=30)).astimezone()
    assert format_reset(NOW + timedelta(hours=30), NOW, None).endswith(f":{local.minute:02d} {local:%p}")


@pytest.mark.parametrize("pct,c", [(0, "ok"), (59.9, "ok"), (60, "warn"), (84.9, "warn"), (85, "bad")])
def test_bar_color(pct, c):
    assert bar_color(pct, Config()) == c


@pytest.mark.parametrize(
    "key,labels",
    [
        ("five_hour", ("Current session (5-hour)", "5-hour")),
        ("seven_day", ("Weekly · all models", "Weekly")),
        ("seven_day_opus", ("Weekly · Opus", "Weekly · Opus")),
        ("seven_day_oauth_apps", ("Weekly · Oauth Apps", "Weekly · Oauth Apps")),
        ("extra_usage", ("Extra Usage", "Extra Usage")),
    ],
)
def test_window_labels(key, labels):
    assert window_label(key) == labels


def test_empty_db_view(conn):
    v = view(conn)
    assert [r.key for r in v.limits] == ["five_hour", "seven_day"]
    for r in v.limits:
        assert (r.state, r.used_pct, r.color, r.reset_text) == ("empty", None, "ok", EMPTY_TEXT)
        assert (r.source, r.captured_at) == (None, None)
    assert v.tokens_read_at is None
    assert v.backup_error is None
    assert v.plan is None
    assert v.usage_days[-1].day == date(2026, 12, 23)
    assert v == empty_view(NOW, TZ)


def test_fresh_row(conn):
    store.save_limit_snapshots(conn, [snap("five_hour", pct=72.0, resets_in=timedelta(hours=2, minutes=14))])
    r = row(conn)
    assert (r.state, r.used_pct, r.color, r.source) == ("fresh", 72.0, "warn", "statusline")
    assert r.reset_text == "Resets in 2h 14m · 11:32 AM"
    assert r.captured_at == NOW - timedelta(minutes=3)
    assert (r.label, r.short_label) == ("Current session (5-hour)", "5-hour")
    assert r.resets_at == NOW + timedelta(hours=2, minutes=14)


def test_missing_reset_time_gives_no_reset_text(conn):
    store.save_limit_snapshots(conn, [snap("five_hour", resets_in=None)])
    r = row(conn)
    assert (r.state, r.reset_text) == ("fresh", "")


@pytest.mark.parametrize("age,state", [(900, "fresh"), (901, "stale"), (16 * 60, "stale")])
def test_stale_after_15_min(conn, age, state):
    store.save_limit_snapshots(conn, [snap("five_hour", pct=90.0, age=timedelta(seconds=age))])
    v = view(conn)
    r = v.limits[0]
    assert (r.state, r.used_pct, r.color) == (state, 90.0, "bad")


def test_reset_passed_hides_pct(conn):
    # Old as well as past its reset: "reset" wins over "stale".
    store.save_limit_snapshots(
        conn, [snap("five_hour", pct=90.0, resets_in=timedelta(minutes=-1), age=timedelta(hours=1))]
    )
    v = view(conn)
    r = v.limits[0]
    assert (r.state, r.used_pct, r.color, r.reset_text) == ("reset", None, "ok", RESET_TEXT)


def test_row_order(conn):
    windows = ["seven_day_sonnet", "seven_day", "five_hour", "seven_day_opus"]
    store.save_limit_snapshots(conn, [snap(w) for w in windows])
    assert [r.key for r in view(conn).limits] == ["five_hour", "seven_day", "seven_day_opus", "seven_day_sonnet"]


def test_stale_row_shows_its_age(conn):
    store.save_limit_snapshots(
        conn,
        [
            snap("five_hour", resets_in=timedelta(hours=2, minutes=14), age=timedelta(minutes=47, seconds=10)),
            snap("seven_day", resets_in=None, age=timedelta(hours=2, minutes=5)),
            snap("seven_day_opus", age=timedelta(minutes=3)),
        ],
    )
    rows = {r.key: r for r in view(conn).limits}
    assert rows["five_hour"].reset_text == "Resets in 2h 14m · 11:32 AM · 47 min old"
    assert rows["seven_day"].reset_text == "2h old"
    assert rows["seven_day_opus"].reset_text == "Resets in 2h 0m · 11:18 AM"


def test_backup_error_surfaces(conn):
    store.record_api_status(conn, NOW - timedelta(minutes=10), None)
    store.record_api_status(conn, NOW - timedelta(minutes=5), "Rate limited (HTTP 429)")
    assert view(conn).backup_error == "Rate limited (HTTP 429)"


def test_backup_error_surfaces_without_any_success(conn):
    store.record_api_status(conn, NOW, "Offline")
    assert view(conn).backup_error == "Offline"


def test_backup_error_cleared_by_success(conn):
    store.record_api_status(conn, NOW - timedelta(minutes=5), "Offline")
    store.record_api_status(conn, NOW, None)
    assert view(conn).backup_error is None


def test_backup_error_older_than_success_is_ignored(conn):
    # The store never writes this state itself; the rule is pinned anyway.
    store.record_api_status(conn, NOW, "Offline")
    conn.execute("UPDATE api_status SET last_success = ?", ((NOW + timedelta(minutes=1)).isoformat(),))
    assert view(conn).backup_error is None


def _fresh_core(conn):
    store.save_limit_snapshots(conn, [snap(w, age=timedelta(seconds=20)) for w in ("five_hour", "seven_day")])


def test_old_backup_error_hidden_while_core_rows_are_fresh(conn):
    _fresh_core(conn)
    store.record_api_status(conn, NOW - timedelta(hours=3), "Login token expired")
    assert view(conn).backup_error is None


def test_recent_backup_error_shown_even_with_fresh_core_rows(conn):
    _fresh_core(conn)
    store.record_api_status(conn, NOW - timedelta(minutes=2), "Offline")
    assert view(conn).backup_error == "Offline"


def test_old_backup_error_shown_while_a_core_row_is_stale(conn):
    store.save_limit_snapshots(
        conn,
        [snap("five_hour", age=timedelta(hours=3), source="api"), snap("seven_day", age=timedelta(seconds=20))],
    )
    store.record_api_status(conn, NOW - timedelta(hours=3), "Login token expired")
    assert view(conn).backup_error == "Login token expired"


def test_backup_error_never_shown_when_backup_is_off(conn):
    store.record_api_status(conn, NOW, "Offline")
    v = build_view(conn, NOW, Config(claude_backup_source=False), None, tz=TZ)
    assert v.backup_error is None


def test_model_row_the_last_successful_poll_did_not_return_is_hidden(conn):
    store.save_limit_snapshots(
        conn, [snap("seven_day_opus", age=timedelta(hours=2), source="api"), snap("five_hour", source="api")]
    )
    polled = LastPoll(NOW - timedelta(minutes=3), frozenset({"five_hour", "seven_day"}))
    v = view(conn, last_poll=polled)
    assert [r.key for r in v.limits] == ["five_hour", "seven_day"]


def test_model_row_the_last_successful_poll_returned_is_shown_even_if_older(conn):
    """A repeat within a minute isn't saved, so the newest snapshot can predate the poll."""
    store.save_limit_snapshots(conn, [snap("seven_day_opus", age=timedelta(minutes=3), source="api")])
    polled = LastPoll(NOW - timedelta(minutes=2), frozenset({"five_hour", "seven_day", "seven_day_opus"}))
    assert "seven_day_opus" in [r.key for r in view(conn, last_poll=polled).limits]


def test_model_row_newer_than_the_last_successful_poll_is_shown(conn):
    store.save_limit_snapshots(conn, [snap("seven_day_sonnet", age=timedelta(minutes=1), source="statusline")])
    polled = LastPoll(NOW - timedelta(minutes=3), frozenset({"five_hour", "seven_day"}))
    assert "seven_day_sonnet" in [r.key for r in view(conn, last_poll=polled).limits]


def test_model_row_is_kept_before_any_successful_poll(conn):
    store.save_limit_snapshots(conn, [snap("seven_day_opus", age=timedelta(hours=2), source="api")])
    store.record_api_status(conn, NOW - timedelta(minutes=3), None)  # from an earlier run: doesn't count
    assert "seven_day_opus" in [r.key for r in view(conn).limits]


def test_core_rows_the_last_successful_poll_did_not_return_stay(conn):
    store.save_limit_snapshots(conn, [snap("seven_day", age=timedelta(hours=2))])
    polled = LastPoll(NOW - timedelta(minutes=3), frozenset({"five_hour"}))
    assert next(r for r in view(conn, last_poll=polled).limits if r.key == "seven_day").state == "stale"


def usage_message(n, model, tokens=(0, 0, 0, 0), age=timedelta(0), **kwargs):
    """``tokens`` are input, output, cache read and cache write."""
    return MessageUsage(f"u{n}", f"r{n}", NOW - age, model, "p", *tokens, **kwargs)


def test_usage_of_an_empty_database(conn):
    v = view(conn)
    assert v.today == v.week == v.month == Usage()
    assert len(v.usage_days) == 90
    assert v.now == NOW


def test_usage_cost_by_type_and_family(conn):
    m = 1_000_000
    store.upsert_messages(
        conn,
        [
            usage_message(1, "claude-opus-5-6", (m, m, 10 * m, 2 * m), cache_write_1h_tokens=m),
            usage_message(2, "claude-haiku-4-5", (m, 0, 0, 0)),
            usage_message(3, "claude-opus-5-5", (0, m, 0, 0), fast=True),
        ],
    )
    today = view(conn).today
    assert today.tokens == Split(input=2 * m, output=2 * m, cache_write=2 * m, cache_read=10 * m)
    assert today.cost.input == pytest.approx(4 + 1)
    assert today.cost.output == pytest.approx(20 + 40)
    assert today.cost.cache_write == pytest.approx(5 + 8)
    assert today.cost.cache_read == pytest.approx(2)
    assert list(today.by_family) == ["Opus", "Haiku"]
    assert today.by_family["Opus"] == (15 * m, pytest.approx(79))
    assert today.by_family["Haiku"] == (m, pytest.approx(1))
    assert (today.untyped_tokens, today.unpriced_tokens, today.guessed_tokens) == (0, 0, 0)


def test_cache_writes_of_unknown_duration_cost_the_5_minute_price(conn):
    store.upsert_messages(conn, [usage_message(1, "claude-opus-5-6", (0, 0, 0, 1_000_000))])
    assert view(conn).today.cost.cache_write == pytest.approx(5)


def test_haiku_prompt_length_is_judged_per_message(conn):
    store.upsert_messages(
        conn,
        [
            usage_message(1, "claude-haiku-5-5", (100_000, 0, 0, 0)),
            usage_message(2, "claude-haiku-5-5", (100_000, 0, 0, 0)),
            usage_message(3, "claude-haiku-5-5", (1, 0, 100_000, 0)),
        ],
    )
    cost = view(conn).today.cost
    assert cost.input == pytest.approx((200_000 * 0.10 + 0.50) / 1e6)
    assert cost.cache_read == pytest.approx(0.05 * 0.1)


def test_guessed_and_unpriced_tokens(conn):
    store.upsert_messages(
        conn,
        [
            usage_message(1, "claude-opus-9", (1, 2, 3, 4)),
            usage_message(2, "gpt-x", (5, 0, 0, 0)),
            usage_message(3, "claude-mythos-5-2", (1_000_000, 0, 0, 0)),
        ],
    )
    today = view(conn).today
    assert (today.guessed_tokens, today.unpriced_tokens) == (10, 5)
    assert today.by_family["Other"] == (1_000_005, pytest.approx(8))


def test_backfilled_days_have_tokens_without_types_or_cost(conn):
    day = date(2026, 12, 20)
    store.upsert_backfill(conn, {(day, "claude-sonnet-5-6"): 40, (day, "claude-opus-5-5"): 2})
    v = view(conn)
    expected = Usage(untyped_tokens=42, by_family={"Opus": (2, 0.0), "Sonnet": (40, 0.0)})
    assert v.usage_days[-4].day == day
    assert v.usage_days[-4].usage == v.week == v.month == expected
    assert v.week.total_tokens == 42
    assert v.today.total_tokens == 0


def test_usage_periods_and_days(conn):
    ages = {0: 1, 6: 10, 7: 100, 29: 1000, 30: 10_000, 89: 100_000, 90: 1_000_000}
    store.upsert_messages(
        conn,
        [usage_message(d, "claude-opus-5-6", (n, 0, 0, 0), timedelta(days=d)) for d, n in ages.items()],
    )
    v = view(conn)
    assert [u.total_tokens for u in (v.today, v.week, v.month)] == [1, 11, 1111]
    assert sum(d.usage.total_tokens for d in v.usage_days) == 111_111
    assert v.usage_days[-1].day == date(2026, 12, 23)
    assert len(v.usage_days) == 90


def test_today_begins_at_local_midnight(conn):
    midnight = datetime(2026, 12, 23, tzinfo=TZ)
    store.upsert_messages(
        conn,
        [message(1, midnight - timedelta(minutes=1), 100), message(2, midnight + timedelta(minutes=1), 7)],
    )
    v = view(conn)
    assert [u.total_tokens for u in (v.today, v.week, v.month)] == [7, 107, 107]


def test_plan_and_age_of_the_tokens(conn):
    v = view(conn, plan="Max", last_ingest=NOW - timedelta(seconds=75))
    assert (v.plan, v.tokens_read_at) == ("Max", NOW - timedelta(seconds=75))


def test_times_are_those_of_the_place_the_pc_is_in_now(conn, monkeypatch):
    """Python itself keeps the time zone it found at the start."""
    from sys_stat_widgets.ui.designs.claude_parts import short_resets
    from sys_stat_widgets.win32 import localtime

    tokyo, from_utc = localtime.find_zone("Asia/Tokyo"), localtime.from_utc
    monkeypatch.setattr(localtime, "from_utc", lambda at, zone=None: from_utc(at, zone or tokyo))
    now = datetime(2026, 12, 23, 20, 0, tzinfo=UTC)  # already the 24th in Tokyo
    resets_at = datetime(2026, 12, 25, 20, 30, tzinfo=UTC)
    assert format_reset(resets_at, now, None) == "Resets Sat 5:30 AM"
    assert empty_view(now).usage_days[-1].day == date(2026, 12, 24)
    store.save_limit_snapshots(conn, [LimitSnapshot("seven_day", 1.0, resets_at, now, "api")])
    built = build_view(conn, now, Config(), None)
    assert built.usage_days[-1].day == date(2026, 12, 24)
    assert short_resets(next(r for r in built.limits if r.key == "seven_day"), now)[0] == "Sat 5:30 AM"
