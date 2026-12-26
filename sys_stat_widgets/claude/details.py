"""What the flyout beside a Claude gadget says. No Qt here."""

from dataclasses import dataclass
from typing import TYPE_CHECKING

from sys_stat_widgets.claude.models import Caveats, Usage, ranked
from sys_stat_widgets.claude.view import (
    OTHER_MODELS,
    SOURCE_NAMES,
    WEEKDAYS,
    format_age,
    format_cost,
    format_known_cost,
    format_reset,
    format_tokens,
    share,
)
from sys_stat_widgets.config import GadgetId
from sys_stat_widgets.view import UNKNOWN

if TYPE_CHECKING:
    from datetime import date, tzinfo

    from sys_stat_widgets.claude.models import ByModel
    from sys_stat_widgets.claude.view import ClaudeView, LimitRow

_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
# Name, field of a ``Split``, and color.
_TYPES = (
    ("Input", "input", "load"),
    ("Output", "output", "load"),
    ("Cache write", "cache_write", "out"),
    ("Cache read", "cache_read", "in"),
)
_COST_NOTE = (
    "Estimated at API list prices. Not what your plan charges; how plan limits count cached tokens isn't published."
)
_WINDOW_NOTE = (
    "Models: only Claude Code on this PC, since this limit's window began. The cost is estimated at API list prices."
)
_WINDOW_EMPTY = "No tokens of Claude Code on this PC since this limit's window began."
_MOST_MODELS = 8  # rows; with more models the last one is for the rest together
_LONGEST_NAME = 28  # characters


@dataclass(frozen=True, slots=True)
class Row:
    cells: tuple[str, ...]  # the first is on the left; the others line up on the right
    swatch: str = ""  # name of a color in the theme, shown as a small square before the first cell
    total: bool = False  # semibold, with a rule above it


@dataclass(frozen=True, slots=True)
class Table:
    rows: tuple[Row, ...]
    header: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Details:
    title: str
    table: Table | None = None
    second: Table | None = None  # below the first, with columns of its own
    footnote: str = ""  # wrapped; a line break starts a new line


def gadget_details(
    gadget: GadgetId, zone: str, view: ClaudeView, chart_days: int, tz: tzinfo | None = None
) -> Details | None:
    """What to say about a gadget, or about a part of it. None if it isn't there (any more).

    ``zone`` is the key of a limit, the ISO date of a day, or a period in a table: today, week or month. There is
    nothing to say about other parts, such as a switch. ``chart_days`` is how many days the design's chart shows.
    """
    if gadget is GadgetId.CLAUDE_LIMITS:
        row = next((r for r in view.limits if r.key == zone), None)
        return None if row is None else limit_details(row, view, tz)
    colors = view.model_colors
    if gadget is GadgetId.CLAUDE_USAGE:
        title, usage = {"week": ("Last 7 days", view.week), "month": ("Last 30 days", view.month)}.get(
            zone, ("Today", view.today)
        )
        return usage_details(title, usage, _read(view), colors)
    # Where the bars have the colors of models, those of the types would stand for nothing.
    by_type = not colors
    if zone:
        day = next((d for d in view.usage_days if d.day.isoformat() == zone), None)
        return None if day is None else usage_details(format_day(day.day), day.usage, _read(view), colors, by_type)
    usage = sum((d.usage for d in view.usage_days[-chart_days:]), Usage())
    return usage_details(f"Last {chart_days} days", usage, _read(view), colors, by_type)


def format_day(day: date) -> str:
    """``Thu, Dec 24``. By hand, because names must not follow the locale."""
    return f"{WEEKDAYS[day.weekday()]}, {_MONTHS[day.month - 1]} {day.day}"


def limit_details(row: LimitRow, view: ClaudeView, tz: tzinfo | None = None) -> Details:
    """A plan limit: when it resets, and where its number comes from and how old it is."""
    title = row.label if row.used_pct is None else f"{row.label} {row.used_pct:.0f}%"
    rows = []
    notes = []
    if row.state == "empty":
        notes.append(row.reset_text)
    elif row.state == "reset":
        rows.append(("Resets", "has reset, waiting for new data"))
    elif row.resets_at is not None:
        rows.append(("Resets", format_reset(row.resets_at, view.now, tz).removeprefix("Resets ")))
    if row.source is not None:
        rows.append(("Source", SOURCE_NAMES.get(row.source, row.source)))
    if row.captured_at is not None:
        age = format_age((view.now - row.captured_at).total_seconds())
        rows.append(("Read", f"{age} (stale)" if row.state == "stale" else age))
    if view.plan:
        rows.append(("Plan", view.plan.removesuffix(" plan")))
    if view.backup_error:
        notes.append(f"Backup unavailable: {view.backup_error}")
    if view.refresh_error:
        notes.append(view.refresh_error)
    models = None
    if row.by_model is not None:
        models = _models(row.by_model, view.model_colors)
        notes[:0] = [_WINDOW_NOTE, *_token_notes(row.caveats)] if models else [_WINDOW_EMPTY]
    table = Table(tuple(Row(cells) for cells in rows)) if rows else None
    return Details(title, table, models, "\n".join(notes))


def usage_details(
    title: str, usage: Usage, read: str = "", colors: dict[str, str] | None = None, type_colors: bool = True
) -> Details:
    """Tokens and their estimated cost by type and by model. ``colors`` are those of the models, if they have any."""
    if not usage.total_tokens:
        return Details(title, footnote="\n".join(filter(None, ("No tokens", read))))
    priced = usage.cost.total > 0

    def line(name: str, tokens: float, dollars: float | None, color: str) -> Row:
        cost = (format_cost(dollars), share(dollars, usage.cost.total)) if priced and dollars is not None else None
        cells = (name, format_tokens(int(tokens)), share(tokens, usage.total_tokens), *(cost or (UNKNOWN, "")))
        return Row(cells, color if type_colors else "")

    rows = [line(name, getattr(usage.tokens, f), getattr(usage.cost, f), color) for name, f, color in _TYPES]
    if usage.untyped_tokens:
        rows.append(line("Type unknown", usage.untyped_tokens, None, "dim"))
    rows.append(Row(("Total", format_tokens(int(usage.total_tokens)), "", format_known_cost(usage), ""), total=True))

    notes = [_COST_NOTE, *_token_notes(Caveats(usage.guessed_tokens, usage.unpriced_tokens, usage.untyped_tokens))]
    if read:
        notes.append(read)
    table = Table(tuple(rows), ("", "Tokens", "of tokens", "Estimated cost", "of cost"))
    return Details(title, table, _models(usage.by_model, colors), "\n".join(notes))


def _token_notes(caveats: Caveats) -> list[str]:
    """What the cost of some tokens leaves out or only guesses."""
    notes = []
    if caveats.guessed_tokens:
        notes.append(f"{format_tokens(caveats.guessed_tokens)} tokens are priced like a similar model.")
    if caveats.unpriced_tokens:
        notes.append(f"{format_tokens(caveats.unpriced_tokens)} tokens have no known price and are not in the cost.")
    if caveats.untyped_tokens:
        notes.append(f"{format_tokens(caveats.untyped_tokens)} older tokens have no known type, so no cost.")
    return notes


def _models(by_model: ByModel, colors: dict[str, str] | None) -> Table | None:
    """A row for each model, the most expensive first. Without a known price it has a dash for its cost."""
    models = ranked(by_model)
    if not models:
        return None
    all_tokens, all_dollars = (sum(m[i] for m in models) for i in (1, 2))
    if len(models) > _MOST_MODELS:
        rest = models[_MOST_MODELS - 1 :]
        models = [*models[: _MOST_MODELS - 1], ("Other", sum(m[1] for m in rest), sum(m[2] for m in rest))]
    rows = []
    for name, tokens, dollars in models:
        cost = (format_cost(dollars), share(dollars, all_dollars)) if dollars else (UNKNOWN, "")
        cells = (short_name(name), format_tokens(tokens), share(tokens, all_tokens), *cost)
        rows.append(Row(cells, colors.get(name, OTHER_MODELS) if colors else ""))
    return Table(tuple(rows), ("Model", "Tokens", "of tokens", "Estimated cost", "of cost"))


def short_name(model: str) -> str:
    """An id that is not known can be long. Its middle is left out, as versions are at the end."""
    model = " ".join(model.split())
    if len(model) <= _LONGEST_NAME:
        return model
    end = _LONGEST_NAME // 3
    return f"{model[: _LONGEST_NAME - end - 1]}…{model[-end:]}"


def _read(view: ClaudeView) -> str:
    if view.tokens_read_at is None:
        return "Logs not read yet."
    return f"Logs read {format_age((view.now - view.tokens_read_at).total_seconds())}."
