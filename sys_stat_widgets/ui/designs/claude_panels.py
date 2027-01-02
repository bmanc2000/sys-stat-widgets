"""Claude's gadgets in Panels: as in claude-usage, and as high as the other gadgets when flat."""

from typing import TYPE_CHECKING

from sys_stat_widgets.claude.models import Usage
from sys_stat_widgets.claude.view import format_cost, format_old, format_reset
from sys_stat_widgets.config import ClaudeMeasure
from sys_stat_widgets.ui.designs import claude_parts as parts
from sys_stat_widgets.ui.designs.base import PANE_GAP, Box, Drawing, Shape, Text
from sys_stat_widgets.view import UNKNOWN

if TYPE_CHECKING:
    from sys_stat_widgets.claude.view import ClaudeView, LimitRow

_WIDTH = 120
_HEIGHT, _FLAT = 86, 96  # of the chart when upright, and of every gadget when the strip lies flat
_PADDING, _RADIUS = 8, 8
_DOT_ROOM = 10  # that the dot of a stale limit takes from the text before it
_TOKENS_RIGHT = 76  # right side of the token counts
_MOST_COST = 9_999.5  # from here on a cost needs fewer digits to fit


def limits(view: ClaudeView, vertical: bool) -> Drawing | None:
    one = _limit if vertical else _limit_flat
    drawings = [(r.key, one(r, view)) for r in view.limits]
    return parts.in_a_row(drawings, vertical, 2 * _PADDING + PANE_GAP, _PADDING, _RADIUS)


def usage(view: ClaudeView, vertical: bool) -> Drawing:
    return _today(view.today, vertical)


def days(view: ClaudeView, vertical: bool) -> Drawing:
    return _days(view, _HEIGHT if vertical else _FLAT)


# --- limits -----------------------------------------------------------------------------------


def _limit(row: LimitRow, view: ClaudeView) -> Drawing:
    labels = (row.short_label, parts.limit_name(row))
    shapes = [
        *parts.head_line(_WIDTH, labels, parts.limit_percent(row), value_color=_percent_color(row)),
        *parts.limit_bar(row, view, 17, _WIDTH),
        *_note(row, view, 36),
    ]
    return Drawing(_WIDTH, 38, tuple(shapes))


def _limit_flat(row: LimitRow, view: ClaudeView) -> Drawing:
    """There is more height, so the percentage is large."""
    shapes = [
        *parts.head_line(_WIDTH, (row.short_label, parts.limit_name(row)), ""),
        Text(0, 49, parts.limit_percent(row) or UNKNOWN, _percent_color(row), 28, 600),
        *parts.limit_bar(row, view, 64, _WIDTH),
        *_note(row, view, 90),
    ]
    return Drawing(_WIDTH, _FLAT, tuple(shapes))


def _percent_color(row: LimitRow) -> str:
    return "ink" if row.state == "fresh" else "dim"


def _note(row: LimitRow, view: ClaudeView, y: float) -> list[Shape]:
    """When the limit resets, or how old its number is, with a dot if that needs attention."""
    dated = parts.is_dated(row, view)
    text = parts.shortened(_note_text(row, view), _WIDTH - (_DOT_ROOM if dated else 0), 10)
    shapes: list[Shape] = [Text(0, y, text, "dim", 10)] if text else []
    if dated:
        shapes.append(parts.stale_dot(_WIDTH - 4, y - 3.5))
    return shapes


def _note_text(row: LimitRow, view: ClaudeView) -> str:
    if row.state == "empty":
        return "No data yet"
    if row.state == "stale" and row.captured_at is not None:
        return format_old((view.now - row.captured_at).total_seconds())
    if row.resets_at is None:
        return ""
    if row.state == "reset" or row.resets_at <= view.now:
        return "Waiting for new data"
    return format_reset(row.resets_at, view.now, None).partition(" · ")[0]


# --- tokens -----------------------------------------------------------------------------------


def _today(usage: Usage, vertical: bool) -> Drawing:
    height, first, pitch = (76, 39, 17) if vertical else (_FLAT, 44, 23)
    shapes = [
        *parts.head_line(_WIDTH, ("Today",), parts.short_cost(usage)),
        *parts.split_bar(usage.cost, 0, 17, _WIDTH, 5),
    ]
    tokens, cost = usage.tokens, usage.cost
    rows = (
        ("New", parts.NEW, tokens.new, cost.new),
        ("Write", parts.WRITE, tokens.cache_write, cost.cache_write),
        ("Read", parts.READ, tokens.cache_read, cost.cache_read),
    )
    for i, (name, color, amount, dollars) in enumerate(rows):
        y = first + i * pitch
        shapes += [
            Box(0, y - 8, 3, 9, color, 1, 1),
            Text(8, y, name),
            Text(_TOKENS_RIGHT, y, parts.short_tokens(amount), align="right"),
            Text(_WIDTH, y, _type_cost(amount, dollars), weight=600, align="right"),
        ]
    return Drawing(_WIDTH, height, tuple(shapes))


def _type_cost(tokens: float, dollars: float) -> str:
    """The cost of one token type; a dash if there are tokens and none of them has a known price."""
    if tokens and not dollars:
        return UNKNOWN
    return format_cost(dollars) if dollars < _MOST_COST else f"${parts.short_tokens(dollars)}"


def _days(view: ClaudeView, height: float) -> Drawing:
    days = view.usage_days[-view.chart_days :]
    usage = sum((d.usage for d in days), Usage())
    total = parts.short_cost(usage) if view.measure is ClaudeMeasure.COST else parts.short_tokens(usage.total_tokens)
    chart, zones = parts.narrow_day_chart(days, view.measure, 0, 18, _WIDTH, height - 20, view.model_colors)
    head = parts.head_line(_WIDTH, (f"{view.chart_days} days",), total)
    return Drawing(_WIDTH, height, (*head, *chart), zones=zones)
