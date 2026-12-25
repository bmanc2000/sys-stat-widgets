"""The lists of programs: in the strip of Wide, and at the foot of the CPU and memory pop-ups. Rows can be clicked."""

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING

from sys_stat_widgets.processes import EVERY_S, Programs
from sys_stat_widgets.ui.designs.base import Box, Line, Path, Pin, Shape, Spot, Text, baseline, runs, shortened
from sys_stat_widgets.view import number, size

if TYPE_CHECKING:
    from collections.abc import Sequence

    from sys_stat_widgets.processes import Program

READING = "Reading processes\N{HORIZONTAL ELLIPSIS}"
_LEAST_PEAK = 0.02  # of the PC: a graph fills its height at the program's own peak, but idling is not drawn as work
_SPARK_FILLED = 0.9
_OVER = 4  # how far the mark of a row under the pointer goes beyond it


@dataclass(frozen=True, slots=True)
class Look:
    """Sizes: of the text, its line, from one row to the next, and of the columns, which are ``gap`` apart."""

    text: int
    line: float
    pitch: float
    spark: tuple[float, float]
    cpu: float
    memory: float
    gap: float = 8


STRIP = Look(11, 14.85, 16.85, (60, 12), 38, 52)
POPUP = Look(13, 18.85, 20.85, (110, 14), 46, 66)


def cpu_text(load: float | None) -> str:
    return number(None if load is None else load * 100) + ("" if load is None else "%")


def headings(title: str, x: float, y: float, width: float, look: Look) -> list[Shape]:
    base, right = baseline(y, look.line, look.text), x + width
    return [
        Text(x, base, title, "dim", look.text),
        Text(right - look.memory - look.gap, base, "CPU", "dim", look.text, align="right"),
        Text(right, base, "Memory", "dim", look.text, align="right"),
    ]


def rows(
    programs: Sequence[Program | None],
    can_pin: bool,
    minutes: int,
    at: tuple[float, float],
    width: float,
    look: Look,
    under_pointer: Spot | None,
) -> tuple[list[Shape], list[Spot]]:
    """One below the other, from ``at``. ``None`` leaves a row empty, so that a list keeps its height."""
    x, y = at
    shapes: list[Shape] = []
    spots: list[Spot] = []
    right = x + width
    memory_left = right - look.memory - look.gap
    wide, tall = look.spark
    spark_left = memory_left - look.cpu - look.gap - wide
    for program in programs:
        if program is not None:
            base = baseline(y, look.line, look.text)
            if program.pinned or can_pin:
                top = y - (look.pitch - look.line) / 2
                spots.append(Spot(x - _OVER, top, width + 2 * _OVER, look.pitch, Pin(program.name)))
                if spots[-1] == under_pointer:
                    shapes.append(Box(x - _OVER, top, width + 2 * _OVER, look.pitch, "track", 1, 4))
            name_left = x
            if program.pinned:
                radius = look.text * 0.45
                shapes.append(star(x + radius, y + look.line / 2, radius))
                name_left += look.text * 1.2
            name = shortened(program.name, spark_left - look.gap - name_left, look.text)
            shapes.append(Text(name_left, base, name, size=look.text))
            shapes += _spark(program, minutes, spark_left, y + (look.line + tall) / 2 - 0.5, wide, tall)
            shapes += [
                Text(memory_left, base, cpu_text(program.cpu), size=look.text, align="right"),
                Text(right, base, size(program.memory), "dim", look.text, align="right"),
            ]
        y += look.pitch
    return shapes, spots


def padded(programs: Sequence[Program], count: int) -> list[Program | None]:
    return [*programs, *[None] * (count - len(programs))]


def reading_note(programs: Programs, at: tuple[float, float], look: Look) -> list[Shape]:
    """In the first row while the first loads are being worked out, which takes two seconds."""
    if programs.top or not programs.count:
        return []
    return [Text(at[0], baseline(at[1], look.line, look.text), READING, "dim", look.text)]


def rule(x: float, y: float, width: float) -> Shape:
    return Line(x, y + 0.5, x + width, y + 0.5, "track", 1)


def hint(programs: Programs) -> str:
    if programs.can_pin:
        return "Click a process to pin it"
    return f"{len(programs.pinned)} are pinned, the most there can be"


def _spark(program: Program, minutes: int, x: float, base: float, wide: float, tall: float) -> list[Shape]:
    if program.trace is None:
        return []
    values = program.trace[-minutes * 60 // EVERY_S :]
    peak = max((v for v in values if v == v), default=0)
    shapes: list[Shape] = []
    for graph in runs(values, x, base, wide / (len(values) - 1), -tall * _SPARK_FILLED, max(peak, _LEAST_PEAK), "load"):
        # Thinner than the large graphs, or it would be all line.
        points = graph.points
        filling = ((points[0][0], base), *points, (points[-1][0], base))
        shapes += [Path(filling, "load", 0.25), Path(points, "load", 0.7, 0.8)]
    return shapes


def star(x: float, y: float, radius: float) -> Path:
    """Drawn, because the font has none: looking for one makes Qt open every font on the PC."""

    def point(i: int) -> tuple[float, float]:
        angle, distance = math.radians(i * 36 - 90), radius if i % 2 == 0 else radius * 0.42
        return round(x + distance * math.cos(angle), 2), round(y + distance * math.sin(angle), 2)

    return Path(tuple(point(i) for i in range(10)), "ink")
