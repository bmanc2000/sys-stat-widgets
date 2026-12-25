"""Claude's gadgets in every design, and what a click on one of their switches means."""

from typing import TYPE_CHECKING

from winfo.config import ClaudeMeasure, GadgetId
from winfo.config import Design as DesignId
from winfo.ui.designs import claude_dials, claude_panels, claude_sliver, claude_wide

if TYPE_CHECKING:
    from winfo.ui.designs.base import Drawing
    from winfo.view import View

_DESIGNS = {
    DesignId.SLIVER: claude_sliver,
    DesignId.PANELS: claude_panels,
    DesignId.DIALS: claude_dials,
    DesignId.WIDE: claude_wide,
}
_SLIVER_DAYS = 14  # it has no room for more


def draw(design: DesignId, gadget: GadgetId, vertical: bool, view: View) -> Drawing | None:
    """``None`` until something has been read."""
    if view.claude is None:
        return None
    look = _DESIGNS[design]
    if gadget is GadgetId.CLAUDE_LIMITS:
        return look.limits(view.claude, vertical)
    return (look.usage if gadget is GadgetId.CLAUDE_USAGE else look.days)(view.claude, vertical)


def chart_days(design: DesignId, chosen: int) -> int:
    """How many days the chart shows."""
    return _SLIVER_DAYS if design is DesignId.SLIVER else chosen


def default_zone(design: DesignId, gadget: GadgetId) -> str:
    """What the pop-up is about while the pointer is on the gadget but on none of its zones."""
    return "month" if design is DesignId.WIDE and gadget is GadgetId.CLAUDE_USAGE else ""


def switched(key: str) -> dict[str, ClaudeMeasure | int]:
    """The settings that a click on the switch with this key changes."""
    name, _, value = key.partition(":")
    return {"claude_measure": ClaudeMeasure(value)} if name == "measure" else {"claude_days": int(value)}
