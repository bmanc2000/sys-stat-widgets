"""Drawings of a fixed view, boiled down to one short code each, to notice when plain ones change by accident.

    uv run python -m tests.plain_drawings

writes the codes to tests/fixtures/plain_drawings.json again, after a change that was meant.
"""

import dataclasses
import hashlib
import itertools
import json
import math
from datetime import datetime
from pathlib import Path

from sys_stat_widgets.config import USUAL_GADGETS, Design, GadgetId
from sys_stat_widgets.history import Trace
from sys_stat_widgets.model import (
    Core,
    CoreKind,
    Drive,
    Gpu,
    GpuAdapter,
    History,
    Memory,
    Network,
    Reading,
    Topology,
)
from sys_stat_widgets.ui.designs import get_design
from sys_stat_widgets.ui.designs.base import Box
from sys_stat_widgets.ui.graphs import draw_graphs
from sys_stat_widgets.view import View

FIXTURE = Path(__file__).parent / "fixtures" / "plain_drawings.json"
GB, MB = 1024**3, 1024**2


def fixed_view() -> View:
    """One minute in which every value changes, with a gap, and with a core, a card and a drive above 90%."""
    cores = tuple(Core(CoreKind.PERFORMANCE if i < 4 else CoreKind.EFFICIENCY, ((0, i),)) for i in range(12))
    card = GpuAdapter(1, "NVIDIA GeForce RTX 4070 Ti", 12 * GB)
    topology, trace, readings = Topology(cores, (card,)), Trace(), []

    def wave(t: int, start: float, high: float = 1) -> float:
        return round(high * (0.5 + 0.45 * math.sin(t / 5 + start)), 3)

    for t in range(60):
        gpu = Gpu(card, 0.93 if t == 59 else wave(t, 1), round(wave(t, 2, 12) * GB), (("3D", 0.4), ("Decode", 0.1)))
        reading = Reading(
            time=float(t + (t > 20) * 3),
            cpu=wave(t, 3),
            threads=tuple(wave(t, i) for i in range(12)),
            memory=Memory(round(wave(t, 4, 64) * GB), 64 * GB),
            gpu=gpu,
            gpus=(gpu,),
            drives=tuple(
                Drive(name, 1000 * GB, round(1000 * GB * (1 - used)), wave(t, i, 90) * MB, wave(t, i + 2, 40) * MB, 0.2)
                for i, (name, used) in enumerate((("C", 0.34), ("D", 0.12), ("E", 0.95)))
            ),
            network=Network(wave(t, 5, 2e7), wave(t, 6, 5e6), ("Ethernet",), 10**9, (2e7, 5e6), (GB, MB)),
            clock=4.9e9,
            processes=312,
            up_time=90_000,
        )
        readings.append(reading)
        trace.add(reading, topology)
    return View(datetime(2026, 12, 24, 15, 7, 36), topology, History(tuple(readings)), trace=trace)  # noqa: DTZ001


def code(drawing: object) -> str:
    """Without what a plain drawing does not use."""

    def used(s: object, name: str) -> bool:
        return name != "ramp" and not (isinstance(s, Box) and name == "line" and not s.line)

    shapes = [
        (type(s).__name__, *(getattr(s, f.name) for f in dataclasses.fields(s) if used(s, f.name)))
        for s in drawing.shapes
    ]
    return hashlib.sha256(repr((drawing.width, drawing.height, shapes)).encode()).hexdigest()[:16]


def codes() -> dict[str, str]:
    view, found = fixed_view(), {}
    for design, gadget, vertical in itertools.product(Design, USUAL_GADGETS, (True, False)):
        # These have new figures, or letters beside the graph, and are looked at in tests of their own.
        if gadget is GadgetId.NETWORK and design is not Design.DIALS:
            continue
        if gadget in (GadgetId.MEMORY, GadgetId.GPU) and design in (Design.WIDE, Design.PANELS):
            continue
        drawing = get_design(design).draw(gadget, vertical, view)
        found[f"{design} {gadget} {'upright' if vertical else 'flat'}"] = code(drawing)
    for gadget in (GadgetId.CPU, GadgetId.GPU):
        found[f"pop-up {gadget}"] = code(draw_graphs(gadget, view, 1, (2000, 2000)))
    return found


def widths_without_a_font(text: str, size: int, _weight: int = 400, _spacing: float = 0) -> float:
    """The same on every PC."""
    return len(text) * size * 0.52


if __name__ == "__main__":
    from sys_stat_widgets.ui import theme

    theme.text_width = widths_without_a_font
    FIXTURE.write_text(json.dumps(codes(), indent=1) + "\n", encoding="utf-8")
