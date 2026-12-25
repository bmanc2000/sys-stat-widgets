"""Claude's gadgets in Wide: the limits, a table of tokens and costs, and the daily chart, as in claude-usage."""

from typing import TYPE_CHECKING

from sys_stat_widgets.claude.details import format_day
from sys_stat_widgets.claude.models import Usage
from sys_stat_widgets.claude.view import format_tokens
from sys_stat_widgets.config import CLAUDE_DAYS, ClaudeMeasure
from sys_stat_widgets.ui.designs import claude_parts as parts
from sys_stat_widgets.ui.designs.base import Box, Drawing, Shape, Text, Zone
from sys_stat_widgets.ui.theme import text_width

if TYPE_CHECKING:
    from collections.abc import Iterable

    from sys_stat_widgets.claude.view import ClaudeView, LimitRow

_INNER = 284
_COLUMN_GAP = 16  # between columns of limits when flat
_FLAT_HEIGHT = 134  # of every gadget when flat

_HEADING = 18  # above the first limit
_LIMIT_GAP = 12
_FLAT_LIMIT_GAP = 24  # at most
_IN_COLUMN = 3  # limits above each other when flat

_COLUMNS = (("today", "Today", 160), ("week", "7 days", 222), ("month", "30 days", _INNER))  # key, name, right side
_BLEED = 4  # that the marks behind texts reach beyond them
_TODAY_LEFT = 114

_SWITCH_TOP, _SWITCH_HEIGHT = 18, 18
_CHART_TOP = 44


# --- limits -----------------------------------------------------------------------------------


def limits(view: ClaudeView, vertical: bool) -> Drawing | None:
    """All of them on one pane: below each other, or in columns when flat."""
    rows = view.limits
    if not rows:
        return None
    plan = parts.shortened(view.plan or "", _INNER / 2, weight=600)
    shapes = parts.head_line(_INNER, ("Claude plan limits",), plan, value_color="dim")
    zones = []
    each = _limit(rows[0], view).height
    in_column = len(rows) if vertical else _IN_COLUMN
    gap = _LIMIT_GAP
    if not vertical:
        deepest = min(len(rows), in_column)
        gap = min(_FLAT_LIMIT_GAP, (_FLAT_HEIGHT - _HEADING - deepest * each) / max(deepest - 1, 1))
    for i, row in enumerate(rows):
        column, below = divmod(i, in_column)
        x, y = column * (_INNER + _COLUMN_GAP), _HEADING + below * (each + gap)
        shapes += parts.moved(_limit(row, view), x, y)
        zones.append(Zone(x, y - gap / 2, _INNER, each + gap, row.key, apart=True))
    columns = -(-len(rows) // in_column)
    height = _HEADING + len(rows) * (each + gap) - gap if vertical else _FLAT_HEIGHT
    return Drawing(columns * (_INNER + _COLUMN_GAP) - _COLUMN_GAP, height, tuple(shapes), zones=tuple(zones))


def _limit(row: LimitRow, view: ClaudeView) -> Drawing:
    shapes: list[Shape] = []
    percent = parts.limit_percent(row)
    room = _INNER - (text_width(percent, 11, 600) + 6 if percent else 0)
    shapes.append(Text(0, 10, parts.shortened(row.label, room)))
    if percent:
        color = "dim" if row.state == "stale" else "ink"
        shapes.append(Text(_INNER, 10, percent, color, weight=600, align="right"))
    shapes += parts.limit_bar(row, 16, _INNER)
    shapes.append(Text(0, 34, parts.shortened(row.reset_text, _INNER - 12, 10), "dim", 10))
    if parts.is_dated(row, view):
        shapes.append(parts.stale_dot(_INNER - 4, 30.5))
    return Drawing(_INNER, 36, tuple(shapes))


# --- table ------------------------------------------------------------------------------------


def usage(view: ClaudeView, vertical: bool) -> Drawing:
    """Tokens by type and the estimated cost, in a column for each period, and how the last 30 days divide."""
    periods = (view.today, view.week, view.month)
    rows = [
        ("New (input + output)", parts.NEW, [u.tokens.new for u in periods]),
        ("Cache write", parts.WRITE, [u.tokens.cache_write for u in periods]),
        ("Cache read", parts.READ, [u.tokens.cache_read for u in periods]),
    ]
    if view.month.untyped_tokens:  # or the rows would not add up to the total
        rows.append(("Type unknown", parts.UNTYPED, [u.untyped_tokens for u in periods]))
    pitch = 17 if vertical else 15 if len(rows) == 3 else 13

    shapes: list[Shape] = [Text(0, 10, "Tokens", "dim")]
    shapes += [Text(right, 10, name, "dim", align="right") for _, name, right in _COLUMNS]
    y = 12 + pitch
    for name, color, amounts in rows:
        shapes += [Box(0, y - 8, 3, 9, color, 1, 1), Text(8, y, name), *_cells(y, map(_tokens, amounts))]
        y += pitch
    y += 2
    shapes += [Box(0, y - 12, _INNER, 1, "track"), Text(0, y, "Total", weight=600)]
    shapes += _cells(y, (_tokens(u.total_tokens) for u in periods), weight=600)

    cost_top, cost_height = (y + 8, 22) if vertical else (y + 5, 20)
    cost_y = cost_top + cost_height / 2 + 4.5
    shapes.append(Box(-_BLEED, cost_top, _INNER + 2 * _BLEED, cost_height, "track", 1, 4))
    shapes.append(Text(0, cost_y, "Estimated cost", weight=600))
    shapes += _cells(cost_y, map(parts.short_cost, periods), 13, 600)

    height = cost_top + cost_height + 34 if vertical else _FLAT_HEIGHT
    month = view.month
    first, second = height - (18 if vertical else 17), height - (3 if vertical else 4)
    shapes += [
        Text(0, first, "Share of tokens", "dim", 10),
        *parts.split_bar(month.tokens, 84, first - 6, _INNER - 84, 5, month.untyped_tokens),
        Text(0, second, "Share of cost", "dim", 10),
        *parts.split_bar(month.cost, 84, second - 6, _INNER - 84, 5),
    ]

    zones = []
    left = _TODAY_LEFT
    for key, _, right in _COLUMNS:
        zones.append(Zone(left, -_BLEED, right + _BLEED - left, cost_top + cost_height + _BLEED, key))
        left = right + _BLEED
    return Drawing(_INNER, height, tuple(shapes), zones=tuple(zones))


def _tokens(n: float) -> str:
    return format_tokens(int(n))


def _cells(y: float, texts: Iterable[str], size: int = 11, weight: int = 400) -> list[Shape]:
    pairs = zip(_COLUMNS, texts, strict=True)
    return [Text(right, y, text, size=size, weight=weight, align="right") for (_, _, right), text in pairs]


# --- chart ------------------------------------------------------------------------------------


def days(view: ClaudeView, vertical: bool) -> Drawing:
    shown = view.usage_days[-view.chart_days :]
    whole = sum((d.usage for d in shown), Usage())
    by_cost = view.measure is ClaudeMeasure.COST
    name, total = ("Estimated cost", parts.short_cost(whole)) if by_cost else ("Tokens", _tokens(whole.total_tokens))
    height = 146 if vertical else _FLAT_HEIGHT
    axis = height - 18
    chart, zones = parts.day_chart(shown, view.measure, 0, _CHART_TOP, _INNER, axis - _CHART_TOP)
    switches, switch_zones = _switches(view)
    shapes = [
        Text(0, 10, f"Last {view.chart_days} days", "dim"),
        Text(_INNER - text_width(total, 13, 600) - 6, 10, name, "dim", align="right"),
        Text(_INNER, 10, total, size=13, weight=600, align="right"),
        *switches,
        *chart,
    ]
    if shown:
        shapes.append(Text(0, height - 4, format_day(shown[0].day), "dim", 10))
        shapes.append(Text(_INNER, height - 4, "Today", "dim", 10, align="right"))
    return Drawing(_INNER, height, tuple(shapes), zones=(*switch_zones, *zones))


def _switches(view: ClaudeView) -> tuple[list[Shape], list[Zone]]:
    """What the chart shows, on the left, and for how many days, on the right. ``claude.switched`` knows their keys."""
    unit = "days"
    end = _INNER - text_width(unit, 11) - 5
    options = [(0, 34, "Cost", "measure:cost", view.measure is ClaudeMeasure.COST)]
    options.append((38, 50, "Tokens", "measure:tokens", view.measure is ClaudeMeasure.TOKENS))
    for i, days in enumerate(CLAUDE_DAYS):
        left = end - 28 - 32 * (len(CLAUDE_DAYS) - 1 - i)
        options.append((left, 28, str(days), f"days:{days}", view.chart_days == days))
    baseline = _SWITCH_TOP + 13
    shapes: list[Shape] = [Text(_INNER, baseline, unit, "dim", align="right")]
    zones = []
    for x, width, text, key, chosen in options:
        if chosen:
            shapes.append(Box(x, _SWITCH_TOP, width, _SWITCH_HEIGHT, "track", 1, 4))
        shapes.append(Text(x + width / 2, baseline, text, "ink" if chosen else "dim", align="center"))
        zones.append(Zone(x, _SWITCH_TOP, width, _SWITCH_HEIGHT, key, switch=True))
    return shapes, zones
