"""Views and usage for the tests of what the user sees."""

from datetime import UTC, datetime, timedelta

from sys_stat_widgets.claude.models import DayUsage, Split, Usage
from sys_stat_widgets.claude.view import ClaudeView, LimitRow, format_reset, window_label

NOW = datetime(2026, 12, 24, 12, 0, tzinfo=UTC)  # a Thursday
TODAY = NOW.date()


def limit(key="five_hour", pct=23.0, color="ok", state="fresh", resets_in=timedelta(hours=2, minutes=14), age=3):
    """``age`` is in minutes."""
    resets_at = None if resets_in is None else NOW + resets_in
    text = "" if resets_at is None else format_reset(resets_at, NOW, UTC)
    return LimitRow(
        key, *window_label(key), pct, color, text, state, "statusline", NOW - timedelta(minutes=age), resets_at
    )


def empty_limit(key="five_hour"):
    return LimitRow(key, *window_label(key), None, "ok", "No data yet · open Claude Code", "empty", None, None)


def usage(new=1_000_000, write=3_000_000, read=49_000_000, dollars=(20.0, 17.0, 9.8), **more):
    tokens = Split(new // 4, new - new // 4, write, read)
    cost = Split(dollars[0] / 4, dollars[0] * 3 / 4, dollars[1], dollars[2])
    more.setdefault("by_model", {"Opus 5.6": (int(tokens.total), cost.total)})
    return Usage(tokens, cost, **more)


def view(limits=None, days=None, **more):
    """``days`` are the usages of the last days, the last one today."""
    limits = [limit(), limit("seven_day", 64.0, "warn", resets_in=timedelta(hours=38))] if limits is None else limits
    usages = [Usage()] * 90 + list([usage()] if days is None else days)
    usages = usages[-90:]
    usage_days = [DayUsage(TODAY - timedelta(days=89 - i), u) for i, u in enumerate(usages)]
    today, week, month = (sum(usages[-n:], Usage()) for n in (1, 7, 30))
    fields = {"plan": "Max plan", "now": NOW, "tokens_read_at": NOW - timedelta(minutes=2)} | more
    return ClaudeView(limits=limits, today=today, week=week, month=month, usage_days=usage_days, **fields)
