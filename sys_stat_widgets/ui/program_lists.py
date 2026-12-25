"""The list of programs at the foot of the CPU and memory pop-ups."""

import math
from typing import TYPE_CHECKING

from sys_stat_widgets.ui.designs import process_list
from sys_stat_widgets.ui.designs.base import Drawing, Shape, Spot, Text, baseline
from sys_stat_widgets.ui.tables import LEFT, TOP

if TYPE_CHECKING:
    from sys_stat_widgets.processes import Programs

_LOOK = process_list.POPUP
_WIDTH = 390  # as the CPU pop-up has at least
_ABOVE = 10  # on both sides of the line that separates it from the rest
_HINT = 12
_HINT_LINE = _HINT * 1.45


def add_programs(
    drawing: Drawing,
    programs: Programs,
    room: float,
    minutes: int,
    under_pointer: Spot | None = None,
    by_memory: bool = False,
) -> Drawing:
    """``drawing`` with the list below it. ``room`` is the height there is: a list that is too long is cut."""
    top = process_list.padded(programs.largest if by_memory else programs.top, programs.count)
    pinned = [] if by_memory else list(programs.pinned)
    left = room - drawing.height - 2 * _ABOVE - 1 - _LOOK.pitch - _HINT_LINE - 4
    while (top or pinned) and (len(top) + len(pinned)) * _LOOK.pitch > left:
        (top or pinned).pop()  # the pinned ones stay longest
    if not top and not pinned:
        return drawing

    width = max(drawing.width - 2 * LEFT, _WIDTH)
    y = drawing.height - TOP + _ABOVE
    title = "Pinned processes" if not top else "Largest processes" if by_memory else "Top processes"
    shapes: list[Shape] = [
        *drawing.shapes,
        process_list.rule(LEFT, y, width),
        *process_list.headings(title, LEFT, y + 1 + _ABOVE, width, _LOOK),
    ]
    y += 1 + _ABOVE + _LOOK.pitch
    if not by_memory:
        shapes += process_list.reading_note(programs, (LEFT, y), _LOOK)
    listed = [*top, *pinned]
    drawn, spots = process_list.rows(listed, programs.can_pin, minutes, (LEFT, y), width, _LOOK, under_pointer)
    y += len(listed) * _LOOK.pitch + 4
    shapes += drawn
    shapes.append(Text(LEFT, baseline(y, _HINT_LINE, _HINT), process_list.hint(programs), "dim", _HINT))
    height = math.ceil(y + _HINT_LINE + TOP)
    return Drawing(width + 2 * LEFT, height, tuple(shapes), (*drawing.spots, *spots))
