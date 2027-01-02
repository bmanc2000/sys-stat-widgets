"""Claude's gadgets in Sliver: as in claude-usage."""

from typing import TYPE_CHECKING

from sys_stat_widgets.claude.models import Usage
from sys_stat_widgets.config import ClaudeMeasure
from sys_stat_widgets.ui.designs import claude_parts as parts
from sys_stat_widgets.ui.designs.base import Drawing, Shape, Text

if TYPE_CHECKING:
    from sys_stat_widgets.claude.view import ClaudeView, LimitRow

_SIDE = 6  # what Sliver leaves beside the gadgets
_GAP, _FLAT_GAP = 13, 18  # that Sliver leaves between them
_INNER = 52
_DAYS = 14
_LIMIT_WIDTH, _TODAY_WIDTH, _DAYS_WIDTH = 72, 124, 100  # when flat
_DOT_ROOM = 8  # that the dot of a stale limit takes from the text before it: 6 px and a gap of 2


def limits(view: ClaudeView, vertical: bool) -> Drawing | None:
    one = _limit if vertical else _limit_flat
    return parts.in_a_row(
        [(r.key, one(r, view)) for r in view.limits], vertical, _GAP if vertical else _FLAT_GAP, _SIDE
    )


def usage(view: ClaudeView, vertical: bool) -> Drawing:
    return (_today if vertical else _today_flat)(view.today)


def days(view: ClaudeView, vertical: bool) -> Drawing:
    return _days(view, view.measure, vertical)


# --- limits -----------------------------------------------------------------------------------


def _limit_head(row: LimitRow, view: ClaudeView, width: float) -> list[Shape]:
    color = "dim" if row.state == "stale" else "ink"
    return [
        *parts.head_line(width, (parts.limit_name(row),), parts.limit_percent(row), value_color=color),
        *parts.limit_bar(row, view, 16, width),
    ]


def _limit(row: LimitRow, view: ClaudeView) -> Drawing:
    dated = parts.is_dated(row, view)
    reset = parts.fitting(parts.short_resets(row, view.now), _INNER - (_DOT_ROOM if dated else 0), 10)
    shapes = [*_limit_head(row, view, _INNER), Text(0, 35, reset, "dim", 10)]
    if dated:
        shapes.append(parts.stale_dot(_INNER - 3, 31.5))
    return Drawing(_INNER, 37, tuple(shapes))


def _limit_flat(row: LimitRow, view: ClaudeView) -> Drawing:
    dated = parts.is_dated(row, view)
    reset = parts.fitting(parts.short_resets(row, view.now), _LIMIT_WIDTH - (_DOT_ROOM if dated else 0), 10)
    shapes = _limit_head(row, view, _LIMIT_WIDTH)
    if row.state in ("fresh", "stale") and reset:
        when = "resets in" if reset[0].isdigit() else "resets"
        shapes += [Text(0, 37, when, "dim", 10), Text(0, 50, reset, "dim", 10)]
    else:
        shapes.append(Text(0, 37, reset, "dim", 10))
    if dated:
        shapes.append(parts.stale_dot(_LIMIT_WIDTH - 3, 46.5))
    return Drawing(_LIMIT_WIDTH, _INNER, tuple(shapes))


# --- tokens -----------------------------------------------------------------------------------


def _today(usage: Usage) -> Drawing:
    new, write, read = (parts.short_tokens(n) for n in _amounts(usage))
    shapes = [
        *parts.head_line(_INNER, ("Today", "Day"), parts.short_cost(usage)),
        *parts.split_bar(usage.cost, 0, 16, _INNER, 5),
        *parts.head_line(_INNER, ("New",), new, 34),
        *_cache_line(47, "W", parts.WRITE, write),
        *_cache_line(60, "R", parts.READ, read),
    ]
    return Drawing(_INNER, 62, tuple(shapes))


def _cache_line(y: float, letter: str, color: str, amount: str) -> list[Shape]:
    return [Text(0, y, letter, color, weight=600), Text(_INNER, y, amount, align="right")]


def _today_flat(usage: Usage) -> Drawing:
    shapes = [
        *parts.head_line(_TODAY_WIDTH, ("Today",), parts.short_cost(usage)),
        *parts.split_bar(usage.cost, 0, 16, _TODAY_WIDTH, 5),
    ]
    names = (("New", "dim", 400), ("Write", parts.WRITE, 600), ("Read", parts.READ, 600))
    for i, ((name, color, weight), amount) in enumerate(zip(names, _amounts(usage), strict=True)):
        # The first column on the left, the last on the right, the other one between them.
        x, align = _TODAY_WIDTH * i / 2, ("left", "center", "right")[i]
        shapes.append(Text(x, 37, name, color, 10, weight, align))
        shapes.append(Text(x, 50, parts.short_tokens(amount), weight=400 if i else 600, align=align))
    return Drawing(_TODAY_WIDTH, _INNER, tuple(shapes))


def _amounts(usage: Usage) -> tuple[float, float, float]:
    return usage.tokens.new, usage.tokens.cache_write, usage.tokens.cache_read


def _days(view: ClaudeView, measure: ClaudeMeasure, vertical: bool) -> Drawing:
    days = view.usage_days[-_DAYS:]
    usage = sum((d.usage for d in days), Usage())
    total = parts.short_cost(usage) if measure is ClaudeMeasure.COST else parts.short_tokens(usage.total_tokens)
    width, height, labels = (_INNER, 38, ("14 d", "14d")) if vertical else (_DAYS_WIDTH, 33, ("14 days",))
    chart, zones = parts.day_chart(days, measure, 0, 18, width, height, view.model_colors)
    return Drawing(width, 18 + height + 1, (*parts.head_line(width, labels, total), *chart), zones=zones)
