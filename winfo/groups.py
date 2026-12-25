"""What can be done with the groups in the settings: make, name, fill and delete them. No Qt.

A group is a ``StripConfig``. Everything here takes the strips of a ``Config`` and returns new ones.
"""

from dataclasses import replace
from typing import TYPE_CHECKING

from winfo.config import MAX_STRIPS, Align, Design, Edge, GadgetId, StripConfig

if TYPE_CHECKING:
    from collections.abc import Sequence

type Strips = tuple[StripConfig, ...]

PERFORMANCE = (GadgetId.CPU, GadgetId.MEMORY, GadgetId.GPU, GadgetId.DRIVES, GadgetId.NETWORK)
TIME = (GadgetId.CLOCK, GadgetId.CALENDAR)
CLAUDE = tuple(g for g in GadgetId if g.value.startswith("claude"))
MAX_NAME = 30

GADGET_NAMES = {
    GadgetId.CLOCK: "Clock",
    GadgetId.CALENDAR: "Calendar",
    GadgetId.CPU: "CPU",
    GadgetId.MEMORY: "Memory",
    GadgetId.GPU: "GPU",
    GadgetId.DRIVES: "Drives",
    GadgetId.NETWORK: "Network",
}


def gadget_name(gadget: GadgetId) -> str:
    return GADGET_NAMES.get(gadget) or gadget.value.replace("_", " ").capitalize()


def design_name(design: Design) -> str:
    return design.value.capitalize()


def next_design(design: Design, back: bool = False) -> Design:
    designs = list(Design)
    return designs[(designs.index(design) + (-1 if back else 1)) % len(designs)]


def title(strips: Sequence[StripConfig], group: int) -> str:
    """What a group is called, on one line."""
    return " ".join(strips[group].name.split()) or f"Group {group + 1}"


def label(strips: Sequence[StripConfig], group: int) -> str:
    """The name for the toolbar: none for a strip that is alone and was never named."""
    return title(strips, group) if len(strips) > 1 or strips[group].name.strip() else ""


def owner(strips: Sequence[StripConfig], gadget: GadgetId) -> int | None:
    """The group that shows a gadget."""
    return next((i for i, s in enumerate(strips) if gadget in s.shown), None)


def listed(strips: Strips, group: int, offered: Sequence[GadgetId] = tuple(GadgetId)) -> list[tuple[GadgetId, bool]]:
    """What can be ticked for a group, and whether it is: its own gadgets in their order, then those that are off."""
    elsewhere = {g for i, s in enumerate(strips) if i != group for g in s.shown}
    own = strips[group]
    off = [g for g in offered if g not in elsewhere and g not in own.order]
    return [(g, g not in own.hidden) for g in own.order if g not in elsewhere] + [(g, False) for g in off]


def elsewhere(strips: Strips, group: int) -> list[GadgetId]:
    """Gadgets that other groups show."""
    return [g for g in GadgetId if owner(strips, g) not in (None, group)]


def change_to(strips: Strips, group: int, strip: StripConfig) -> Strips:
    return (*strips[:group], strip, *strips[group + 1 :])


def change(strips: Strips, group: int, **values: object) -> Strips:
    return change_to(strips, group, replace(strips[group], **values))


def fill(strips: Strips, group: int, gadgets: Sequence[tuple[GadgetId, bool]]) -> Strips:
    """Give a group these gadgets in this order, and whether they are on. What is on leaves every other group."""
    # One that was only listed as being off, and still is, stays where it was.
    own = strips[group].order
    order = tuple(g for g, on in gadgets if on or g in own)
    hidden = tuple(g for g, on in gadgets if not on and g in own)
    return tuple(
        replace(s, order=order, hidden=hidden) if i == group else _without(s, set(order)) for i, s in enumerate(strips)
    )


def move_here(strips: Strips, group: int, gadget: GadgetId) -> Strips:
    """Show a gadget in this group, at its end, and nowhere else."""
    own = [(g, g not in strips[group].hidden) for g in strips[group].order if g is not gadget]
    return fill(strips, group, [*own, (gadget, True)])


def _without(strip: StripConfig, gadgets: set[GadgetId]) -> StripConfig:
    if not gadgets.intersection(strip.order):
        return strip
    order, hidden = (tuple(g for g in each if g not in gadgets) for each in (strip.order, strip.hidden))
    return replace(strip, order=order, hidden=hidden)


def add(strips: Strips) -> Strips:
    """With an empty group at the end, that looks like the first one. Not more than there may be."""
    if len(strips) >= MAX_STRIPS:
        return strips
    taken = {title(strips, i) for i in range(len(strips))}
    number = next(n for n in range(len(strips) + 1, 2 * MAX_STRIPS + 2) if f"Group {n}" not in taken)
    first = strips[0]
    edge = first.edge if first.edge is not Edge.FLOAT else Edge.RIGHT
    new = replace(first, name=f"Group {number}", visible=True, edge=edge, align=Align.END, order=(), hidden=())
    return (*strips, new)


def delete(strips: Strips, group: int) -> Strips:
    """Its gadgets are off then. The last group stays."""
    return strips if len(strips) == 1 else (*strips[:group], *strips[group + 1 :])


def restore(strips: Strips, group: int, deleted: StripConfig) -> Strips:
    """Undo deleting. Gadgets that another group shows by now stay there."""
    if len(strips) >= MAX_STRIPS:
        return strips
    taken = {g for s in strips for g in s.shown}
    back = _without(deleted, taken)
    others = tuple(_without(s, set(back.order)) for s in strips)
    return (*others[:group], back, *others[group:])


def arranged(old: Sequence[StripConfig], claude: bool, spread: bool = False) -> Strips:
    """The groups Performance, Time and, with ``claude``, Claude: one below another at the right edge, or ``spread``.

    They look like the first group there was. Gadgets that were turned off stay off; those that no group knows are on.
    """
    known = {g for s in old for g in s.order}
    shown = {g for s in old for g in s.shown}
    parts = [("Performance", PERFORMANCE), ("Time", TIME)]
    if claude and CLAUDE:
        parts.append(("Claude", CLAUDE))
    places = {"Performance": (Edge.LEFT, Align.START), "Time": (Edge.RIGHT, Align.START)}
    result = []
    for name, gadgets in parts:
        # The same place for all: they are then put one after another.
        edge, align = places.get(name, (Edge.RIGHT, Align.END)) if spread else (Edge.RIGHT, Align.START)
        hidden = tuple(g for g in gadgets if g in known - shown)
        if len(hidden) < len(gadgets):
            place = {"edge": edge, "align": align, "along": 0.5, "visible": True}
            result.append(replace(old[0], name=name, order=gadgets, hidden=hidden, **place))
    return tuple(result) or tuple(old)


def first_groups(claude: bool) -> Strips:
    """For a PC where winfo has no settings yet."""
    return arranged((StripConfig(design=Design.PANELS),), claude)


def match(before: Sequence[StripConfig], after: Sequence[StripConfig]) -> list[int | None]:
    """For each group after a change, which one it was before. So that deleting one does not make the others jump."""
    left = dict(enumerate(before))
    result: list[int | None] = [None] * len(after)

    def pair(same) -> None:
        for i, strip in enumerate(after):
            if result[i] is None:
                result[i] = next((n for n, old in left.items() if same(i, strip, n, old)), None)
                left.pop(result[i], None)

    pair(lambda _i, strip, _n, old: strip == old)
    pair(lambda _i, strip, _n, old: strip.name and strip.name == old.name)
    pair(lambda i, _strip, n, _old: i == n)
    return result
