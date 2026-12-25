"""What is shown about Claude: the database and the current time turned into numbers and words. No Qt.

``tz`` arguments default to the zone the PC is in now (None).
"""

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta, tzinfo
from typing import TYPE_CHECKING, Literal

from sys_stat_widgets.claude import store
from sys_stat_widgets.claude.models import FAMILIES, DayUsage, Split, Usage, model_family
from sys_stat_widgets.claude.pace import CORE_WINDOWS, STALE_S
from sys_stat_widgets.claude.pricing import quote
from sys_stat_widgets.config import ClaudeMeasure
from sys_stat_widgets.view import UNKNOWN
from sys_stat_widgets.win32 import localtime

if TYPE_CHECKING:
    import sqlite3

    from sys_stat_widgets.claude.models import LimitSnapshot
    from sys_stat_widgets.config import Config

type Color = Literal["ok", "warn", "bad"]
type RowState = Literal["fresh", "stale", "reset", "empty"]

_LABELS = {
    "five_hour": ("Current session (5-hour)", "5-hour"),
    "seven_day": ("Weekly · all models", "Weekly"),
}
SOURCE_NAMES = {"statusline": "status line", "api": "backup"}
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_EMPTY_TEXT = "No data yet · open Claude Code"
_RESET_TEXT = "Has reset, waiting for new data"
REFRESH_FAILED_TEXT = "Couldn't refresh, see sys-stat-widgets.log"
_WEEK_DAYS = 7
_MONTH_DAYS = 30
_USAGE_DAYS = 90


@dataclass(frozen=True, slots=True)
class LimitRow:
    """One plan-limit window. ``used_pct`` is None when there is no current number to show."""

    key: str
    label: str
    short_label: str
    used_pct: float | None
    color: Color
    reset_text: str
    state: RowState
    source: str | None
    captured_at: datetime | None
    resets_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class LastPoll:
    """The last successful backup poll: when it ran and which windows it returned."""

    at: datetime
    windows: frozenset[str]


@dataclass(frozen=True, slots=True)
class ClaudeView:
    """Everything that is drawn about Claude."""

    plan: str | None
    limits: list[LimitRow]
    backup_error: str | None = None
    # Today, and the last 7 and 30 local days, today included.
    today: Usage = field(default_factory=Usage)
    week: Usage = field(default_factory=Usage)
    month: Usage = field(default_factory=Usage)
    usage_days: list[DayUsage] = field(default_factory=list)  # always 90 days, the last one today
    now: datetime = field(default_factory=lambda: datetime.now(UTC))
    tokens_read_at: datetime | None = None  # the last scan of the session logs since start
    refresh_error: str | None = None  # why these numbers could not be renewed
    measure: ClaudeMeasure = ClaudeMeasure.COST  # of the chart
    chart_days: int = 30


def format_tokens(n: int) -> str:
    """Compact token count: ``999``, ``12.3K``, ``4.5M``, ``1.2B``."""
    if n < 1000:
        return str(n)
    value = n / 1000
    for unit in ("K", "M"):
        text = f"{value:.1f}"
        if float(text) < 1000:
            return f"{text}{unit}"
        value /= 1000
    return f"{value:.1f}B"


def format_cost(dollars: float) -> str:
    """Compact dollars: ``$0``, ``<$0.01``, ``$9.80``, ``$47``, ``$1,234``, ``$12.3K``."""
    if dollars <= 0:
        return "$0"
    if dollars < 0.01:
        return "<$0.01"
    if round(dollars, 2) < 10:
        return f"${dollars:.2f}"
    whole = round(dollars)
    return f"${whole:,}" if whole < 10_000 else f"${format_tokens(whole)}"


def format_known_cost(usage: Usage) -> str:
    """The cost of ``usage``, or a dash if it has tokens and none of them has a known price."""
    return UNKNOWN if usage.total_tokens and not usage.cost.total else format_cost(usage.cost.total)


def share(part: float, whole: float) -> str:
    """``part`` as a percentage of ``whole``: ``26%``, or ``<1%`` for a little."""
    if part <= 0 or whole <= 0:
        return "0%"
    pct = 100 * part / whole
    return "<1%" if pct < 1 else f"{pct:.0f}%"


def _clock(local: datetime) -> str:
    # Built by hand: Windows strftime has no "%-I", and names must not follow the locale.
    return f"{local.hour % 12 or 12}:{local.minute:02d} {'AM' if local.hour < 12 else 'PM'}"


def format_reset(resets_at: datetime, now: datetime, tz: tzinfo | None) -> str:
    """When a window resets: a countdown under 24 hours away, else the weekday and time."""
    left = resets_at - now
    if left <= timedelta(0):
        return _RESET_TEXT
    local = localtime.in_zone(resets_at, tz)
    if left >= timedelta(hours=24):
        return f"Resets {WEEKDAYS[local.weekday()]} {_clock(local)}"
    hours, minutes = divmod(int(left.total_seconds()) // 60, 60)
    duration = f"{hours}h {minutes}m" if hours else f"{minutes}m"
    return f"Resets in {duration} · {_clock(local)}"


def format_age(seconds: float) -> str:
    """How long ago something happened: ``just now``, ``3 min ago``, ``2h ago``."""
    if seconds < 60:
        return "just now"
    if seconds < 3600:
        return f"{int(seconds // 60)} min ago"
    return f"{int(seconds // 3600)}h ago"


def format_old(seconds: float) -> str:
    """The age of a stale row: ``47 min old``, ``2h old``."""
    if seconds < 3600:
        return f"{int(seconds // 60)} min old"
    return f"{int(seconds // 3600)}h old"


def window_label(key: str) -> tuple[str, str]:
    """The full and short label of a limit window."""
    if key in _LABELS:
        return _LABELS[key]
    if key.startswith("seven_day_"):
        label = f"Weekly · {key.removeprefix('seven_day_').replace('_', ' ').title()}"
    else:
        label = key.replace("_", " ").title()
    return label, label


def bar_color(pct: float, cfg: Config) -> Color:
    if pct >= cfg.claude_critical:
        return "bad"
    return "warn" if pct >= cfg.claude_warn else "ok"


def _limit_row(key: str, snap: LimitSnapshot | None, now: datetime, cfg: Config, tz: tzinfo | None) -> LimitRow:
    label, short_label = window_label(key)
    if snap is None:
        return LimitRow(key, label, short_label, None, "ok", _EMPTY_TEXT, "empty", None, None)
    used_pct: float | None = snap.used_pct
    reset_text = "" if snap.resets_at is None else format_reset(snap.resets_at, now, tz)
    state: RowState
    if snap.resets_at is not None and snap.resets_at <= now:
        state, used_pct = "reset", None
    elif (now - snap.captured_at).total_seconds() > STALE_S:
        state = "stale"
        old = format_old((now - snap.captured_at).total_seconds())
        reset_text = f"{reset_text} · {old}" if reset_text else old
    else:
        state = "fresh"
    color = "ok" if used_pct is None else bar_color(used_pct, cfg)
    return LimitRow(
        key, label, short_label, used_pct, color, reset_text, state, snap.source, snap.captured_at, snap.resets_at
    )


def _backup_error(status: store.ApiStatus, rows: list[LimitRow], now: datetime, cfg: Config) -> str | None:
    """The last backup failure, while it still matters.

    Shown only when the backup is on, no success has happened since the failure, and either a core
    row is stale or empty (the backup is needed) or the failure is recent. An old failure would
    otherwise linger while fresh status line data makes polling unnecessary.
    """
    if not cfg.claude_backup_source or not status.last_error or status.last_attempt is None:
        return None
    if status.last_success is not None and status.last_attempt <= status.last_success:
        return None
    needed = any(r.state in ("stale", "empty") for r in rows if r.key in CORE_WINDOWS)
    recent = (now - status.last_attempt).total_seconds() < STALE_S
    return status.last_error if needed or recent else None


def current_limits(snaps: dict[str, LimitSnapshot], last_poll: LastPoll | None) -> dict[str, LimitSnapshot]:
    """Drop per-model windows that the last successful backup poll no longer returned.

    The endpoint sends a null for a per-model window that has gone away, and nothing is saved for it,
    so its last snapshot would otherwise be shown (and drive model polling) forever. The decision uses
    the set of windows the poll returned, not snapshot times: a repeat of the previous values within a
    minute is not saved, so a returned window's newest snapshot can be older than the poll. A snapshot
    newer than the poll (from the status line) is kept. The core windows always stay, and before the
    first successful poll since start (``last_poll`` None) nothing is dropped.
    """
    if last_poll is None:
        return snaps
    return {
        k: s for k, s in snaps.items() if k in CORE_WINDOWS or k in last_poll.windows or s.captured_at > last_poll.at
    }


def _day_usage(rows: store.DayRows) -> DayUsage:
    """One day's tokens with their estimated cost."""
    tokens, cost = Split(), Split()
    unpriced = guessed = 0
    families: dict[str, tuple[int, float]] = {}

    def add_family(model: str, count: int, dollars: float) -> None:
        family = model_family(model)
        so_far = families.get(family, (0, 0.0))
        families[family] = (so_far[0] + count, so_far[1] + dollars)

    for r in rows.messages:
        tokens += Split(r.input, r.output, r.cache_write, r.cache_read)
        row_cost = Split()
        found = quote(r.model, long_prompt=r.long_prompt, fast=r.fast)
        if found is None:
            unpriced += r.total
        else:
            row_cost = found.price.cost(
                input=r.input,
                output=r.output,
                cache_write=r.cache_write,
                cache_write_1h=r.cache_write_1h,
                cache_read=r.cache_read,
            )
            cost += row_cost
            guessed += r.total if found.guessed else 0
        add_family(r.model, r.total, row_cost.total)
    for model, count in rows.backfill.items():
        add_family(model, count, 0.0)

    by_family = {f: families[f] for f in FAMILIES if f in families and families[f][0]}
    return DayUsage(rows.day, Usage(tokens, cost, sum(rows.backfill.values()), unpriced, guessed, by_family))


def _total(days: list[DayUsage]) -> Usage:
    return sum((d.usage for d in days), Usage())


def empty_view(now: datetime, tz: tzinfo | None = None) -> ClaudeView:
    """What to show before anything could be read."""
    rows = [LimitRow(key, *window_label(key), None, "ok", _EMPTY_TEXT, "empty", None, None) for key in CORE_WINDOWS]
    today = localtime.in_zone(now, tz).date()
    days = [DayUsage(today - timedelta(days=n), Usage()) for n in range(_USAGE_DAYS - 1, -1, -1)]
    return ClaudeView(None, rows, usage_days=days, now=now)


def build_view(
    conn: sqlite3.Connection,
    now: datetime,
    cfg: Config,
    plan: str | None,
    last_ingest: datetime | None = None,
    tz: tzinfo | None = None,
    last_poll: LastPoll | None = None,
) -> ClaudeView:
    """Read the database and describe what is drawn as of ``now`` (tz-aware).

    ``last_poll`` is the last successful backup poll since start, if any (see ``current_limits``).
    """
    status = store.get_api_status(conn)
    snaps = current_limits(store.latest_limits(conn), last_poll)
    keys = [*CORE_WINDOWS, *sorted(snaps.keys() - set(CORE_WINDOWS))]
    rows = [_limit_row(key, snaps.get(key), now, cfg, tz) for key in keys]

    today = localtime.in_zone(now, tz).date()
    day_rows = store.usage_by_day(conn, today - timedelta(days=_USAGE_DAYS - 1), today, tz)
    usage_days = [_day_usage(rows) for rows in day_rows]
    usage_today, week, month = (_total(usage_days[-n:]) for n in (1, _WEEK_DAYS, _MONTH_DAYS))

    return ClaudeView(
        plan=plan,
        limits=rows,
        backup_error=_backup_error(status, rows, now, cfg),
        today=usage_today,
        week=week,
        month=month,
        usage_days=usage_days,
        now=now,
        tokens_read_at=last_ingest,
        measure=cfg.claude_measure,
        chart_days=cfg.claude_days,
    )
