"""Claude's gadgets in every design, and what a click on one of their switches means."""

from typing import TYPE_CHECKING

from sys_stat_widgets.config import ClaudeMeasure, ClaudeSplit, GadgetId
from sys_stat_widgets.config import Design as DesignId
from sys_stat_widgets.ui.designs import claude_dials, claude_panels, claude_sliver, claude_wide

if TYPE_CHECKING:
    from sys_stat_widgets.claude.view import ClaudeView
    from sys_stat_widgets.ui.designs.base import Drawing
    from sys_stat_widgets.view import View

_DESIGNS = {
    DesignId.SLIVER: claude_sliver,
    DesignId.PANELS: claude_panels,
    DesignId.DIALS: claude_dials,
    DesignId.WIDE: claude_wide,
}
_SLIVER_DAYS = 14  # it has no room for more
# The last drawings, as a view stays for half a minute and the strip asks every second.
_drawn: dict[tuple[DesignId, GadgetId, bool], tuple[ClaudeView, Drawing | None]] = {}


def draw(design: DesignId, gadget: GadgetId, vertical: bool, view: View) -> Drawing | None:
    """``None`` until something has been read."""
    if view.claude is None:
        return None
    key = design, gadget, vertical
    before = _drawn.get(key)
    if before is None or before[0] is not view.claude:
        look = _DESIGNS[design]
        draws = {
            GadgetId.CLAUDE_LIMITS: look.limits,
            GadgetId.CLAUDE_USAGE: look.usage,
            GadgetId.CLAUDE_DAYS: look.days,
        }
        before = _drawn[key] = view.claude, draws[gadget](view.claude, vertical)
    return before[1]


def chart_days(design: DesignId, chosen: int) -> int:
    """How many days the chart shows."""
    return _SLIVER_DAYS if design is DesignId.SLIVER else chosen


def default_zone(design: DesignId, gadget: GadgetId) -> str:
    """What the pop-up is about while the pointer is on the gadget but on none of its zones."""
    return "month" if design is DesignId.WIDE and gadget is GadgetId.CLAUDE_USAGE else ""


def switched(key: str) -> dict[str, ClaudeMeasure | ClaudeSplit | int]:
    """The settings that a click on the switch with this key changes."""
    name, _, value = key.partition(":")
    if name == "measure":
        return {"claude_measure": ClaudeMeasure(value)}
    return {"claude_split": ClaudeSplit(value)} if name == "split" else {"claude_days": int(value)}
