"""Tests for the view model: database state plus the current time to what the UI shows."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from sys_stat_widgets.claude import store
from sys_stat_widgets.claude.models import Caveats, DayUsage, LimitSnapshot, MessageUsage, Split, Usage
from sys_stat_widgets.claude.view import (
    LastPoll,
    assign_colors,
    bar_color,
    build_view,
    empty_view,
    format_age,
    format_cost,
    format_moment,
    format_reset,
    format_tokens,
    share,
    window_label,
)
from sys_stat_widgets.config import ClaudeSplit, Config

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


def test_format_moment():
    assert format_moment(NOW, TZ) == "Dec 23, 2026, 9:18 AM"
    assert format_moment(datetime(2027, 1, 2, 0, 5, tzinfo=TZ), TZ) == "Jan 2, 2027, 12:05 AM"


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


def test_usage_cost_by_type_and_model(conn):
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
    assert today.by_model == {
        "Opus 5.6": (14 * m, pytest.approx(39)),
        "Opus 5.5": (m, pytest.approx(40)),
        "Haiku 4.5": (m, pytest.approx(1)),
    }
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
    assert today.by_model["gpt-x"] == (5, 0)
    assert today.by_model["Mythos 5.2"] == (1_000_000, pytest.approx(8))


def test_ids_of_the_same_model_are_one(conn):
    ids = ("claude-haiku-4-5", "claude-haiku-4-5-20251001", "us.anthropic.claude-haiku-4-5-20251001-v1:0")
    store.upsert_messages(conn, [usage_message(i, model, (1_000_000, 0, 0, 0)) for i, model in enumerate(ids)])
    assert view(conn).today.by_model == {"Haiku 4.5": (3_000_000, pytest.approx(3))}


def test_backfilled_days_have_tokens_without_types_or_cost(conn):
    day = date(2026, 12, 20)
    store.upsert_backfill(conn, {(day, "claude-sonnet-5-6"): 40, (day, "claude-opus-5-5"): 2})
    v = view(conn)
    caveats = {"Opus 5.5": Caveats(untyped_tokens=2), "Sonnet 5.6": Caveats(untyped_tokens=40)}
    expected = Usage(untyped_tokens=42, by_model={"Opus 5.5": (2, 0.0), "Sonnet 5.6": (40, 0.0)}, caveats=caveats)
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


# --- models since a limit's window began ------------------------------------------------------


def in_window(conn, key, resets_in):
    store.save_limit_snapshots(conn, [snap(key, resets_in=resets_in)])
    return row(conn, key).by_model


@pytest.mark.parametrize(
    ("key", "length", "resets_in"),
    [
        ("five_hour", timedelta(hours=5), timedelta(hours=2)),
        ("five_hour", timedelta(hours=5), timedelta(minutes=1)),
        ("seven_day", timedelta(days=7), timedelta(days=2, hours=3)),
        ("seven_day", timedelta(days=7), timedelta(days=6, hours=23)),
        ("seven_day", timedelta(days=7), timedelta(minutes=5)),
    ],
)
def test_models_since_the_window_began(conn, key, length, resets_in):
    since = length - resets_in
    second = timedelta(seconds=1)
    ages = [since + second, since, since - second, since / 2, timedelta(0)]
    store.upsert_messages(
        conn, [usage_message(i, "claude-opus-5-6", (10**i, 0, 0, 0), age) for i, age in enumerate(ages)]
    )
    assert in_window(conn, key, resets_in)["Opus 5.6"][0] == 11_110


def test_a_window_from_before_midnight(conn):
    """It is 9:18 AM; this one began at 11 PM. Whole days after the first are taken from what is known of them."""
    now = datetime(2026, 12, 23, 3, 0, tzinfo=TZ).astimezone(UTC)
    limit = LimitSnapshot("five_hour", 1.0, now + timedelta(hours=1), now, "api")
    store.save_limit_snapshots(conn, [limit])
    at = {1: timedelta(hours=4, minutes=1), 10: timedelta(hours=3, minutes=30), 100: timedelta(hours=1)}
    store.upsert_messages(conn, [message(n, now - age, n) for n, age in at.items()])
    rows = build_view(conn, now, Config(), None, tz=TZ).limits
    assert rows[0].by_model["Opus 5.5"][0] == 110


def test_a_weekly_limit_of_one_model_lists_its_family(conn):
    ids = ("claude-opus-5-6", "claude-opus-5-5", "claude-sonnet-5-6", "claude-mythos-5-2", "gpt-x")
    store.upsert_messages(conn, [usage_message(i, model, (5, 0, 0, 0)) for i, model in enumerate(ids)])
    day = timedelta(days=1)
    assert set(in_window(conn, "seven_day_opus", day)) == {"Opus 5.6", "Opus 5.5"}
    assert set(in_window(conn, "seven_day_mythos", day)) == {"Mythos 5.2"}
    assert in_window(conn, "seven_day_haiku", day) == {}  # known, but not used
    assert in_window(conn, "seven_day_oauth_apps", day) is None  # not a model
    assert len(in_window(conn, "seven_day", day)) == 5


@pytest.mark.parametrize(
    ("key", "resets_in"),
    [
        ("five_hour", None),
        ("five_hour", timedelta(minutes=-1)),
        ("five_hour", timedelta(0)),
        ("five_hour", timedelta(hours=6)),  # it can't have begun yet
        ("seven_day", timedelta(minutes=-1)),
        ("extra_usage", timedelta(hours=1)),  # nobody knows how long that is
    ],
)
def test_no_models_without_a_known_window(conn, key, resets_in):
    store.upsert_messages(conn, [usage_message(1, "claude-opus-5-6", (5, 0, 0, 0))])
    assert in_window(conn, key, resets_in) is None


def test_looking_up_the_window_uses_the_index(conn):
    plan = conn.execute(f"EXPLAIN QUERY PLAN {store._USAGE_SQL}", (1, "a", "b")).fetchall()
    assert "COVERING INDEX message_usage_ts" in plan[0]["detail"]


# --- colors of models -------------------------------------------------------------------------


def test_the_four_largest_models_have_colors(conn):
    models = [("opus-5-6", 100, 0), ("sonnet-5-6", 100, 80), ("haiku-4-5", 100, 1), ("fable-5-2", 100, 50)]
    messages = [
        usage_message(i, f"claude-{m}", (n * 1000, 0, 0, 0), timedelta(days=d)) for i, (m, n, d) in enumerate(models)
    ]
    messages.append(usage_message(9, "gpt-x", (10**9, 0, 0, 0)))  # the most tokens, but without a price
    store.upsert_messages(conn, messages)
    v = view(conn)
    assert v.model_colors == {}  # by type
    colors = replace(v, split=ClaudeSplit.MODEL).model_colors
    assert list(colors) == ["Fable 5.2", "Opus 5.6", "Sonnet 5.6", "Haiku 4.5"]
    assert colors == {"Fable 5.2": "model1", "Haiku 4.5": "model2", "Opus 5.6": "model3", "Sonnet 5.6": "model4"}
    for days in (7, 30, 90):
        assert replace(v, split=ClaudeSplit.MODEL, chart_days=days).model_colors == colors
    # Haiku overtakes Sonnet: both keep their colors.
    store.upsert_messages(conn, [usage_message(10, "claude-haiku-4-5", (10**6, 0, 0, 0))])
    assert replace(view(conn), split=ClaudeSplit.MODEL).model_colors == colors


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


def test_a_limit_carries_what_its_cost_leaves_out_or_guesses(conn):
    ids = ("claude-opus-9", "claude-sonnet-5-6", "gpt-x")
    store.upsert_messages(conn, [usage_message(i, model, (10**i, 0, 0, 0)) for i, model in enumerate(ids)])
    store.save_limit_snapshots(
        conn,
        [snap(key, resets_in=timedelta(days=1)) for key in ("seven_day", "seven_day_opus", "seven_day_sonnet")],
    )
    assert row(conn, "seven_day").caveats == Caveats(guessed_tokens=1, unpriced_tokens=100)
    assert row(conn, "seven_day_opus").caveats == Caveats(guessed_tokens=1)  # only of its family
    assert row(conn, "seven_day_sonnet").caveats == Caveats()


def test_a_limit_counts_backfilled_tokens_but_not_those_of_its_first_day(conn):
    today = date(2026, 12, 23)
    first = today - timedelta(days=6)  # the window resets in a day, so it began 6 days ago
    store.upsert_backfill(conn, {(first, "claude-opus-5-6"): 1, (first + timedelta(days=1), "claude-opus-5-6"): 20})
    store.save_limit_snapshots(conn, [snap("seven_day", resets_in=timedelta(days=1))])
    found = row(conn, "seven_day")
    assert found.by_model == {"Opus 5.6": (20, 0.0)}
    assert found.caveats == Caveats(untyped_tokens=20)


def test_a_model_keeps_its_color_and_a_new_one_takes_the_free_one():
    def days(**tokens):
        return [DayUsage(date(2026, 12, 23), Usage(by_model={name: (n, 0.0) for name, n in tokens.items()}))]

    before = assign_colors(days(b=50, c=40, d=30, e=20), {})
    assert before == {"b": "model1", "c": "model2", "d": "model3", "e": "model4"}
    # "a" comes first by name and takes the place of "c". By name alone every color would move.
    after = assign_colors(days(a=60, b=50, d=30, e=20, c=1), before)
    assert after == {"a": "model2", "b": "model1", "d": "model3", "e": "model4"}
    assert list(after) == ["a", "b", "d", "e"]  # the largest first
    assert before == {"b": "model1", "c": "model2", "d": "model3", "e": "model4"}  # not changed
