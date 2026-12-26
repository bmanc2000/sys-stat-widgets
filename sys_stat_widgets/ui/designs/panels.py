"""Panels: 136 px wide, every gadget on a pane of its own. Sizes and positions are those of ``G.panels`` in the mockup.

The mockup shows one PC. Its geometry is kept exactly for that PC; the CPU and drives gadgets adapt to others.
"""

import math
from typing import TYPE_CHECKING

from sys_stat_widgets.config import CLAUDE_GADGETS, GadgetId
from sys_stat_widgets.config import Design as DesignId
from sys_stat_widgets.ui import theme as themes
from sys_stat_widgets.ui.designs import claude
from sys_stat_widgets.ui.designs.base import (
    GUTTER,
    Box,
    Browsing,
    Drawing,
    Layout,
    Shape,
    Text,
    area,
    arrow_colors,
    bar,
    clock_face,
    flow,
    flow_top,
    head,
    letters,
    load_color,
    memory_bar,
    separate_panes,
)
from sys_stat_widgets.ui.designs.compact_month import draw_compact_month
from sys_stat_widgets.view import (
    UNKNOWN,
    View,
    download,
    gigabytes,
    gpu_load,
    gpu_memory_load,
    gpu_words,
    memory_load,
    memory_words,
    most_figures,
    number,
    percent,
    size,
    upload,
    whole,
)

if TYPE_CHECKING:
    from collections.abc import Sequence

    from sys_stat_widgets.model import Gpu

_WIDTH = 120
_FLAT = 96  # height of every gadget when the strip lies flat
_PADDING, _RADIUS = 8, 8
_GB = 1024**3


class Panels:
    thickness = _WIDTH + 2 * _PADDING

    def draw(self, gadget: GadgetId, vertical: bool, view: View, browsing: Browsing = Browsing()) -> Drawing | None:
        if gadget is GadgetId.CALENDAR:
            return draw_compact_month(view, _WIDTH, browsing)
        if gadget in CLAUDE_GADGETS:
            return claude.draw(DesignId.PANELS, gadget, vertical, view)
        return _GADGETS[gadget](view, vertical)

    def arrange(self, drawings: Sequence[tuple[GadgetId, Drawing]], vertical: bool) -> Layout:
        return separate_panes(drawings, vertical, _PADDING, lambda _gadget: _RADIUS)


def _clock(view: View, vertical: bool) -> Drawing:
    if vertical:
        return Drawing(_WIDTH, 92, tuple(clock_face(view.now, 60, 45, 45, view.second_hand)))
    return Drawing(_FLAT, _FLAT, tuple(clock_face(view.now, 48, 48, 47, view.second_hand)))


def _cpu(view: View, vertical: bool) -> Drawing:
    height = 92 if vertical else _FLAT
    groups = [marks for marks in view.core_marks() if marks]
    gap = 3.2 if len(groups) > 1 else 0
    pitch = (_WIDTH - gap) / max(sum(map(len, groups)), 1)
    width = round(pitch - min(pitch * 0.288, 3), 2)
    top, tall, pair = 17, 38, view.pair(GadgetId.CPU)
    shapes: list[Shape] = []
    x = 0.0
    for marks in groups:
        for load in marks:
            left = round(x, 2)
            shapes.append(Box(left, top, width, tall, "track", 1, 1))
            if load is not None:
                filled = round(tall * load, 1)
                shapes.append(Box(left, top + tall - filled, width, filled, load_color(load, pair), 1, 1))
            x += pitch
        x += gap
    graph = area(view.series(lambda r: r.cpu), 0, height, _WIDTH, 30, 1, view.paint(GadgetId.CPU))
    return Drawing(_WIDTH, height, (*head(_WIDTH, "CPU", percent(view.reading.cpu)), *shapes, *graph))


def _memory(view: View, vertical: bool) -> Drawing:
    m, pair = view.reading.memory, view.pair(GadgetId.MEMORY)
    # Windows counts slightly less than what is installed, so the total is rounded up.
    of = f"of {math.ceil(m.total / _GB)} GB" if m else ""
    amounts = (f"{gigabytes(m.used)} {of}", f"{whole(m.used / _GB)} {of}") if m else ()
    room = _WIDTH - 4 - themes.text_width("Memory", 11)
    share = percent(memory_load(view.reading))
    amount = next((a for a in amounts if themes.text_width(a, 11, 600) <= room), share)
    words = memory_words(view.reading)
    figures = [(name, words[name]) for name in ("Cached", "Committed", "Paging") if name in words]
    height, more = _height(56 + 12 * len(figures), vertical)
    base = 46 + more
    shapes = [
        *head(_WIDTH, "Memory", amount),
        *area(view.series(memory_load), 0, base, _WIDTH, 29 + more, 1, view.paint(GadgetId.MEMORY)),
        *memory_bar(0, base + 5, _WIDTH, 4, m, pair),
    ]
    for i, (name, value) in enumerate(figures):
        y = base + 22 + 12 * i
        shapes += [Text(0, y, name, "dim", 10), Text(_WIDTH, y, value, size=10, align="right")]
    return Drawing(_WIDTH, height, tuple(shapes))


def _height(needed: int, vertical: bool) -> tuple[int, int]:
    """Of a gadget that needs this much, and how much its graph gets on top of that when the strip lies flat."""
    return (needed, 0) if vertical else (_FLAT, _FLAT - needed)


_GPU_COLUMN, _GPU_LINE = 66, 15


def _gpu(view: View, vertical: bool) -> Drawing | None:
    if not view.topology.gpus:
        return None
    reading, pair = view.reading, view.pair(GadgetId.GPU)
    figures = _gpu_figures(reading.gpu)
    lines = math.ceil(most_figures(reading, lambda g: len(_gpu_figures(g))) / 2)
    height, more = _height(62 + _GPU_LINE * lines, vertical)
    base = 46 + more
    memory = size(reading.gpu.memory_used if reading.gpu else None)
    shapes = [
        *head(_WIDTH, "GPU", percent(gpu_load(reading))),
        *area(view.series(gpu_load), 0, base, _WIDTH, 29 + more, 1, view.paint(GadgetId.GPU)),
        Text(0, base + 14, "VRAM", "dim", size=10),
        *bar(34, base + 9, 42, 4, gpu_memory_load(reading), pair),
        Text(_WIDTH, base + 14, memory, size=10, align="right"),
    ]
    for i, (name, value) in enumerate(figures):
        row, column = divmod(i, 2)
        # The unit says what the others are.
        named = name == "Power" or (name == "Fan" and not value.endswith("rpm")) or value == UNKNOWN
        lead = f"{_SHORT.get(name, name)} " if named else ""
        x, y = column * _GPU_COLUMN, base + 30 + row * _GPU_LINE
        shapes.append(Text(x, y, value, size=10, lead=lead, lead_color="dim" if lead else ""))
    return Drawing(_WIDTH, height, tuple(shapes))


def _gpu_figures(gpu: Gpu | None) -> list[tuple[str, str]]:
    words = gpu_words(gpu)
    return [(name, words[name]) for name in ("Temperature", "Clock", "Power", "Fan") if name in words]


_SHORT = {"Temperature": "Temp"}
_DRIVE_PITCH, _DRIVE_HEIGHT = 25, 21
_DRIVE_ROWS, _DRIVE_COLUMN = 4, _WIDTH + 16  # more drives than that go in a second column when flat


def _drives(view: View, vertical: bool) -> Drawing | None:
    drives = view.drives
    if not drives:
        return None
    columns = 1 if vertical or len(drives) <= _DRIVE_ROWS else 2
    rows = math.ceil(len(drives) / columns)
    used_height = (rows - 1) * _DRIVE_PITCH + _DRIVE_HEIGHT
    top = 0 if vertical else (_FLAT - used_height) // 2
    pair = view.pair(GadgetId.DRIVES)
    incoming, outgoing = ("dim", "dim") if pair else ("in", "out")
    shapes: list[Shape] = []
    for i, d in enumerate(drives):
        column, row = divmod(i, rows)
        x, y = column * _DRIVE_COLUMN, top + row * _DRIVE_PITCH
        free = whole(d.free / _GB)
        room = f"{number(d.free / 1024**4)} TB" if free > 999 else f"{free} GB"
        shapes += [
            Text(x, y + 10, d.letter, weight=600),
            *bar(x + 14, y + 4, 64, 5, 1 - d.free / d.total, pair),
            Text(x + _WIDTH, y + 10, room, "dim", size=10, align="right"),
            Text(x + 14, y + 21, f" {_megabytes(d.read)}", size=10, lead="R", lead_color=incoming),
            Text(x + 64, y + 21, f" {_megabytes(d.write)}", size=10, lead="W", lead_color=outgoing),
        ]
    return Drawing((columns - 1) * _DRIVE_COLUMN + _WIDTH, used_height if vertical else _FLAT, tuple(shapes))


def _megabytes(speed: float | None) -> str:
    return number(None if speed is None else speed / 1024**2)


def _network(view: View, vertical: bool) -> Drawing:
    height = 64 if vertical else _FLAT
    down, up = number(download(view.reading)), number(upload(view.reading))
    downs, ups = view.series(download), view.series(upload)
    top, middle, half = flow_top(downs, ups), 16 + (height - 16) / 2, (height - 18) / 2
    colors = arrow_colors(view, (downs[-1] or 0) / top, (ups[-1] or 0) / top)
    shapes = [
        Text(0, 10, f" {down}", weight=600, lead="↓", lead_color=colors[0]),
        Text(48, 10, f" {up}", weight=600, lead="↑", lead_color=colors[1]),
        Text(_WIDTH, 10, "Mbps", "dim", align="right"),
        *letters(0, middle, half, half),
        *flow(downs, ups, GUTTER, middle, _WIDTH - GUTTER, half, view.directions),
    ]
    return Drawing(_WIDTH, height, tuple(shapes))


_GADGETS = {
    GadgetId.CLOCK: _clock,
    GadgetId.CPU: _cpu,
    GadgetId.MEMORY: _memory,
    GadgetId.GPU: _gpu,
    GadgetId.DRIVES: _drives,
    GadgetId.NETWORK: _network,
}
