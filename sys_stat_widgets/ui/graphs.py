"""The flyouts of CPU, GPU and network: graphs of the last minutes. Laid out as ``flyHTML`` and ``plot`` in the mockup.

The newest value is at the right edge. Seconds without a value are gaps in the line.
"""

import math
from typing import TYPE_CHECKING, NamedTuple

from sys_stat_widgets import history
from sys_stat_widgets.config import GRAPH_MINUTES, GadgetId
from sys_stat_widgets.history import Trace, highest
from sys_stat_widgets.ui import theme as themes
from sys_stat_widgets.ui.designs.base import (
    GUTTER,
    Box,
    Drawing,
    Line,
    Shape,
    Span,
    Spot,
    Text,
    baseline,
    letters,
    load_color,
    runs,
)
from sys_stat_widgets.ui.tables import LEFT, LINE, SIZE, TOP, draw_table
from sys_stat_widgets.view import (
    UNKNOWN,
    View,
    core_groups,
    download,
    gpu_load,
    number,
    percent,
    upload,
    video_memory,
)

if TYPE_CHECKING:
    from array import array
    from collections.abc import Callable

    from sys_stat_widgets.colors import Paint

GADGETS = (GadgetId.CPU, GadgetId.GPU, GadgetId.NETWORK)

_BUTTON_SIZE, _BUTTON_SIDE = 12, 8
_BUTTON_HEIGHT = _BUTTON_SIZE * 1.45 + 4
_HEAD = _BUTTON_HEIGHT + 6
_WIDE, _NARROW = 390, 240
_NETWORK_HEIGHT = 88

# The cores below the graph of them all.
_CORE_GAP, _ROW_GAP = 21, 3
_LABEL, _VALUE = 26, 36
_GRAPH_SIZES = ((54, 18), (30, 14), (0, 0))  # the first that fits; the last has no graphs
_ROWS = (8, 12, 16, 24, 32, 48)
_COMFORTABLE = 960  # rather more rows than wider than this


def draw_graphs(
    gadget: GadgetId, view: View, minutes: int, room: tuple[float, float], under_pointer: Spot | None = None
) -> Drawing:
    """``room`` is the largest width and height there is space for on the display."""
    return _FLYOUTS[gadget](view, minutes, room, under_pointer)


def _cpu(view: View, minutes: int, room: tuple[float, float], under_pointer: Spot | None) -> Drawing:
    trace, seconds = view.trace or Trace(), minutes * 60
    loads = view.reading.core_loads(view.topology)
    cores = _arrange_cores(view, room)
    width = max(_WIDE, cores.width)
    shapes, spots = _head(f"CPU {percent(view.reading.cpu)}", width, minutes, under_pointer)
    y = TOP + _HEAD
    shapes += plot(trace.last(history.CPU, seconds), LEFT, y, width, 44, 1, view.paint(GadgetId.CPU))
    pair = view.pair(GadgetId.CPU)
    y += 44 + 10
    for column, names in enumerate(cores.columns):
        x = LEFT + column * (cores.cell + _CORE_GAP)
        for row, (i, name) in enumerate(names):
            top = y + row * (LINE + _ROW_GAP)
            load, base = loads[i], baseline(top, LINE, SIZE)
            shapes.append(Text(x, base, name, "dim", SIZE))
            if cores.graph:
                color = "load" if load is None else load_color(load, pair)
                at = top + (LINE - cores.tall) / 2
                values = trace.last(history.core(i), seconds)
                shapes += plot(values, x + cores.label, at, cores.graph, cores.tall, 1, color)
            shapes.append(Text(x + cores.cell, base, percent(load), size=SIZE, align="right"))
    return Drawing(width + 2 * LEFT, _cpu_height(cores.rows), tuple(shapes), spots)


def _cpu_height(rows: int) -> float:
    return TOP + _HEAD + 44 + 10 + rows * (LINE + _ROW_GAP) - _ROW_GAP + TOP


class _Cores(NamedTuple):
    columns: list[list[tuple[int, str]]]  # the number of each core and its name
    label: float  # width of the names
    graph: float  # size of each graph; 0 for none
    tall: float

    @property
    def rows(self) -> int:
        return max(map(len, self.columns), default=0)

    @property
    def cell(self) -> float:
        return self.label + self.graph + _VALUE + (0 if self.graph else 10)

    @property
    def width(self) -> float:
        return len(self.columns) * (self.cell + _CORE_GAP) - _CORE_GAP


def _arrange_cores(view: View, room: tuple[float, float]) -> _Cores:
    """Columns of 8 cores with a graph each; for many cores longer columns, smaller graphs, and in the end none.

    Performance and efficiency cores never share a column.
    """
    groups = core_groups(view.topology)
    label = max([_LABEL, *(themes.text_width(name, SIZE) + 4 for group in groups for _, name in group)])
    most = room[0] - 2 * LEFT

    def cut(rows: int) -> list[list[tuple[int, str]]]:
        return [group[i : i + rows] for group in groups for i in range(0, len(group), rows)]

    if len(groups) == 1 and 1 < len(groups[0]) <= _ROWS[0]:
        few = _Cores(cut(math.ceil(len(groups[0]) / 2)), label, *_GRAPH_SIZES[0])
        return _widened(few) if few.width <= most else few
    options = [_Cores(cut(rows), label, *size) for size in _GRAPH_SIZES for rows in _ROWS]
    fitting = [o for o in options if o.width <= most and _cpu_height(o.rows) <= room[1]]
    if not fitting:  # the flyout is then made smaller as a whole
        return max(options, key=lambda o: min(most / o.width, room[1] / _cpu_height(o.rows)))
    return _widened(next((o for o in fitting if o.width <= _COMFORTABLE), fitting[0]))


def _widened(cores: _Cores) -> _Cores:
    """With few columns the graphs are as wide as the one above them."""
    count = len(cores.columns)
    if not cores.graph or not count or cores.width >= _WIDE:
        return cores
    return cores._replace(graph=(_WIDE - (count - 1) * _CORE_GAP) / count - cores.label - _VALUE)


def _gpu(view: View, minutes: int, _room: tuple[float, float], under_pointer: Spot | None) -> Drawing:
    trace, seconds = view.trace or Trace(), minutes * 60
    luid = view.reading.gpu.adapter.luid if view.reading.gpu else -1
    label, amount = video_memory(view.reading)
    width = max(_NARROW, math.ceil(themes.text_width(label + amount, SIZE)) + 16)
    shapes, spots = _head(f"GPU {percent(gpu_load(view.reading))}", width, minutes, under_pointer)
    y = TOP + _HEAD
    shapes += plot(trace.last(history.gpu(luid), seconds), LEFT, y, width, 56, 1, view.paint(GadgetId.GPU))
    y += 56 + 8
    base = baseline(y, LINE, SIZE)
    shapes += [Text(LEFT, base, label, "dim", SIZE), Text(LEFT + width, base, amount, size=SIZE, align="right")]
    y += LINE + 2
    shapes += plot(trace.last(history.gpu_memory(luid), seconds), LEFT, y, width, 28, 1, view.paint(GadgetId.GPU))
    return Drawing(width + 2 * LEFT, y + 28 + TOP, tuple(shapes), spots)


def _network(view: View, minutes: int, _room: tuple[float, float], under_pointer: Spot | None) -> Drawing:
    """Download above the line and upload below it, on one scale. Each gets the room its peak needs."""
    trace, seconds = view.trace or Trace(), minutes * 60
    down, up = trace.last(history.DOWNLOAD, seconds), trace.last(history.UPLOAD, seconds)
    peaks = highest(down), highest(up)
    most_down, most_up = (max(10, peak or 0) for peak in peaks)
    height = round(_NETWORK_HEIGHT * min(max(most_down / (most_down + most_up), 0.2), 0.8))
    below = _NETWORK_HEIGHT - height
    unit = max(most_down / height, most_up / below)
    rows = [("Mbps", "Now", "Peak")]
    rows += [
        (label, number(speed(view.reading)), UNKNOWN if peak is None else number(peak))
        for label, speed, peak in (("Download", download, peaks[0]), ("Upload", upload, peaks[1]))
    ]
    y = TOP + _HEAD
    table, table_width, table_height = draw_table(rows, LEFT, y + _NETWORK_HEIGHT + 8)
    width = max(_NARROW, table_width)
    shapes, spots = _head("Network", width, minutes, under_pointer)
    left, wide, most, paints = LEFT + GUTTER, width - GUTTER, unit * height, view.directions
    shapes += letters(LEFT, y + height, height, below)
    shapes += plot(down, left, y, wide, height, most, paints[0])
    shapes += plot(up, left, y + height, wide, below, unit * below, paints[1], hanging=True, full=most)
    return Drawing(width + 2 * LEFT, y + _NETWORK_HEIGHT + 8 + table_height + TOP, (*shapes, *table), spots)


_FLYOUTS: dict[GadgetId, Callable[..., Drawing]] = {
    GadgetId.CPU: _cpu,
    GadgetId.GPU: _gpu,
    GadgetId.NETWORK: _network,
}


def _head(title: str, width: float, minutes: int, under_pointer: Spot | None) -> tuple[list[Shape], tuple[Spot, ...]]:
    """The title, and the switch between 1 and 5 minutes."""
    shapes: list[Shape] = [
        Text(LEFT, baseline(TOP + (_BUTTON_HEIGHT - LINE) / 2, LINE, SIZE), title, size=SIZE, weight=600)
    ]
    spots = []
    x = LEFT + width
    for choice in reversed(GRAPH_MINUTES):
        text = f"{choice} min"
        wide = themes.text_width(text, _BUTTON_SIZE) + 2 * _BUTTON_SIDE
        x -= wide
        spot = Spot(x, TOP, wide, _BUTTON_HEIGHT, Span(choice))
        spots.append(spot)
        chosen = choice == minutes
        if chosen:
            shapes.append(Box(x, TOP, wide, _BUTTON_HEIGHT, "track", 1, 5))
        color = "ink" if chosen or spot == under_pointer else "dim"
        base = baseline(TOP + 2, _BUTTON_SIZE * 1.45, _BUTTON_SIZE)
        shapes.append(Text(x + _BUTTON_SIDE, base, text, color, _BUTTON_SIZE))
    return shapes, tuple(spots)


def plot(
    values: array[float],
    x: float,
    y: float,
    width: float,
    height: float,
    top: float,
    paint: Paint,
    hanging: bool = False,
    full: float = 0,
) -> list[Shape]:
    """A graph in a box with its corner at ``x``, ``y``, standing on its lower edge or hanging from its upper one.
    ``full``: see ``runs``.
    """
    base = y + 1 if hanging else y + height - 1
    tall = (height - 2) * (1 if hanging else -1)
    line = Line(x, base, x + width, base, "track", 1)
    return [line, *runs(values, x, base, width / (len(values) - 1), tall, top, paint, full)]
