"""Dials: 104 px wide, every gadget on round glass of its own. Sizes and positions as in ``G.dials`` in the mockup.

The mockup shows one PC. Its geometry is kept exactly for that PC; the CPU and drives gadgets adapt to others.
"""

import math
from typing import TYPE_CHECKING

from sys_stat_widgets.config import CLAUDE_GADGETS, GadgetId
from sys_stat_widgets.config import Design as DesignId
from sys_stat_widgets.ui.designs import claude
from sys_stat_widgets.ui.designs.base import (
    Arc,
    Browsing,
    Drawing,
    Layout,
    Line,
    Shape,
    Text,
    arrow_colors,
    clock_face,
    load_color,
    separate_panes,
)
from sys_stat_widgets.ui.designs.compact_month import draw_compact_month
from sys_stat_widgets.view import (
    View,
    download,
    gpu_load,
    gpu_memory_load,
    memory_load,
    number,
    percent,
    upload,
)

if TYPE_CHECKING:
    from collections.abc import Sequence

    from sys_stat_widgets.colors import Pair

_SIZE, _CENTER = 96, 48
_PADDING = 4
_SQUARE_RADIUS = 14  # corners of the glass that is not round
_RING = 43  # radius of the outer ring


class Dials:
    thickness = _SIZE + 2 * _PADDING

    def draw(self, gadget: GadgetId, vertical: bool, view: View, browsing: Browsing = Browsing()) -> Drawing | None:
        """The same upright and flat."""
        if gadget is GadgetId.CALENDAR:
            return draw_compact_month(view, _SIZE, browsing)
        if gadget in CLAUDE_GADGETS:
            return claude.draw(DesignId.DIALS, gadget, vertical, view)
        shapes = _GADGETS[gadget](view)
        return None if shapes is None else Drawing(_SIZE, _SIZE, tuple(shapes))

    def arrange(self, drawings: Sequence[tuple[GadgetId, Drawing]], vertical: bool) -> Layout:
        def radius(gadget: GadgetId) -> float:
            square = gadget in (GadgetId.CALENDAR, GadgetId.CLAUDE_DAYS)
            return _SQUARE_RADIUS if square else self.thickness / 2

        return separate_panes(drawings, vertical, _PADDING, radius)


def _arc(radius: float, start: float, end: float, color: str, width: float) -> list[Shape]:
    end = min(end, start + 359.9)
    return [Arc(_CENTER, _CENTER, radius, round(start, 1), round(end, 1), color, width)] if end - start >= 0.5 else []


def _ring(radius: float, load: float | None, width: float, pair: Pair | None) -> list[Shape]:
    track = _arc(radius, 0, 359.9, "track", width)
    return track if load is None else [*track, *_arc(radius, 0, 360 * load, load_color(load, pair), width)]


def _middle(value: str, label: str) -> list[Shape]:
    return [
        Text(_CENTER, 51, value, size=19, weight=600, align="center"),
        Text(_CENTER, 65, label, "dim", align="center"),
    ]


def _speeds(
    first: tuple[float, str, str], second: tuple[float, str, str], colors: tuple[str, str] = ("in", "out")
) -> list[Shape]:
    return [
        Text(_CENTER, y, f" {speed}", weight=600, align="center", lead=lead, lead_color=color)
        for (y, lead, speed), color in zip((first, second), colors, strict=True)
    ]


def _clock(view: View) -> list[Shape]:
    return clock_face(view.now, _CENTER, _CENTER, 46, view.second_hand)


def _cpu(view: View) -> list[Shape]:
    fast, efficient = view.core_marks()
    loads = [*((load, 46) for load in fast), *((load, 41) for load in efficient)]
    inner = 31
    step = 360 / max(len(loads), 1)
    # As wide as the mockup's 4 px for 32 threads, in proportion to the room each mark has.
    width = round(min(4 * 32 / max(len(loads), 1), 16), 2)

    def point(radius: float, degrees: float) -> tuple[float, float]:
        angle = math.radians(degrees - 90)
        return round(_CENTER + radius * math.cos(angle), 2), round(_CENTER + radius * math.sin(angle), 2)

    pair = view.pair(GadgetId.CPU)
    shapes: list[Shape] = []
    for i, (load, outer) in enumerate(loads):
        at = (i + 0.5) * step
        start = point(inner, at)
        shapes.append(Line(*start, *point(outer, at), "track", width))
        if load is not None:
            end = inner + max(1, round((outer - inner) * load, 1))
            shapes.append(Line(*start, *point(end, at), load_color(load, pair), width))
    return [*shapes, *_middle(percent(view.reading.cpu), "CPU")]


def _memory(view: View) -> list[Shape]:
    load = memory_load(view.reading)
    return [*_ring(_RING, load, 6, view.pair(GadgetId.MEMORY)), *_middle(percent(load), "Memory")]


def _gpu(view: View) -> list[Shape] | None:
    if not view.topology.gpus:
        return None
    load, pair = gpu_load(view.reading), view.pair(GadgetId.GPU)
    return [
        *_ring(_RING, load, 6, pair),
        *_ring(35, gpu_memory_load(view.reading), 3, pair),
        *_middle(percent(load), "GPU"),
    ]


def _drives(view: View) -> list[Shape] | None:
    drives = view.drives
    if not drives:
        return None
    step, pair = 360 / len(drives), view.pair(GadgetId.DRIVES)
    shapes: list[Shape] = []
    for i, d in enumerate(drives):
        start, sweep = i * step + 9, step - 18
        used = 1 - d.free / d.total
        shapes += _arc(_RING, start, start + sweep, "track", 6)
        shapes += _arc(_RING, start, start + sweep * used, load_color(used, pair), 6)
        angle = math.radians((i + 0.5) * step - 90)
        x, y = round(_CENTER + 32 * math.cos(angle), 2), round(_CENTER + 32 * math.sin(angle), 2)
        shapes.append(Text(x, y + 4, d.letter, "dim", align="center"))
    read, write = view.disk_read(view.reading), view.disk_write(view.reading)
    letters = ("dim", "dim") if pair else ("in", "out")
    return [*shapes, *_speeds((46, "R", number(read)), (60, "W", number(write)), letters)]


def _network(view: View) -> list[Shape]:
    def part(speed: float | None) -> float:
        """Of the arc, on a scale where 10 times the speed is a third more. Full at 1 Gbps."""
        return min(max(math.log10((speed or 0) + 1) / 3, 0), 1)

    down, up = download(view.reading), upload(view.reading)
    colors = arrow_colors(view, part(down), part(up))
    return [
        *_arc(_RING, 186, 354, "track", 6),
        *_arc(_RING, 186, 186 + 168 * part(down), colors[0], 6),
        *_arc(_RING, 6, 174, "track", 6),
        *_arc(_RING, 174 - 168 * part(up), 174, colors[1], 6),
        *_speeds((39, "↓", number(down)), (54, "↑", number(up)), colors),
        Text(_CENTER, 68, "Mbps", "dim", align="center"),
    ]


_GADGETS = {
    GadgetId.CLOCK: _clock,
    GadgetId.CPU: _cpu,
    GadgetId.MEMORY: _memory,
    GadgetId.GPU: _gpu,
    GadgetId.DRIVES: _drives,
    GadgetId.NETWORK: _network,
}
