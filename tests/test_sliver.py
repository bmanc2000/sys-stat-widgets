"""Sliver's shapes: the mockup's numbers on the mockup's PC, and sensible ones on others."""

import itertools
from datetime import datetime

import pytest

from tests import fake_pcs
from tests.fake_pcs import GB
from winfo.config import CLAUDE_GADGETS, Design, GadgetId
from winfo.model import Core, CoreKind, Drive, Gpu, History, Memory, Network, Reading, Topology
from winfo.ui.designs.base import Box, Circle, Line, Path, Text
from winfo.ui.designs.sliver import Sliver
from winfo.view import UNKNOWN, View

NOW = datetime(2026, 12, 24, 15, 7, 36)  # noqa: DTZ001
SLIVER = Sliver()
MB = 1024**2
GADGETS = tuple(g for g in GadgetId if g not in CLAUDE_GADGETS)
DESIGNS = tuple(d for d in Design if d is not Design.WIDE)  # which has only the gadgets of Claude so far


def make_view(pc=None, now=NOW, drives=4, loads=None, second_hand=False, known=True):
    pc = pc or fake_pcs.hybrid_32_threads()
    gpus = tuple(g for g in pc.gpu_list if not g.software)
    topology = Topology(pc.cores(), gpus)
    if not known:
        return View(now, topology, History((Reading(time=1, threads=(None,) * len(topology.threads)),)))
    reading = Reading(
        time=1,
        cpu=0.26,
        threads=loads or (0.5,) * len(topology.threads),
        memory=Memory(41 * GB, 100 * GB),
        gpu=Gpu(gpus[0], 0.27, (gpus[0].memory_total or 0) // 4) if gpus else None,
        drives=tuple(Drive(c, 100 * GB, 50 * GB, MB, MB) for c in "CDEFGH"[:drives]),
        network=Network(1e6, 1e6),
    )
    return View(now, topology, History((Reading(time=0), reading)), second_hand=second_hand)


def draw(gadget, vertical=True, **kwargs):
    return SLIVER.draw(gadget, vertical, make_view(**kwargs))


def texts(drawing):
    return [s.lead + s.text for s in drawing.shapes if isinstance(s, Text)]


@pytest.mark.parametrize(
    ("vertical", "sizes", "total"),
    [
        (True, [(52, 52), (52, 76), (52, 111), (52, 22), (52, 31), (52, 86), (52, 70)], (64, 542)),
        (False, [(52, 52), (92, 52), (94, 52), (64, 52), (64, 52), (118, 52), (118, 52)], (730, 64)),
    ],
)
def test_sizes_are_those_of_the_mockup(vertical, sizes, total):
    drawings = [(g, draw(g, vertical)) for g in GADGETS]
    assert [(d.width, d.height) for _, d in drawings] == sizes
    layout = SLIVER.arrange(drawings, vertical)
    assert (layout.width, layout.height) == total
    assert layout.panes == ((0, 0, *total, 10),)
    assert (layout.places[0].x, layout.places[0].y) == ((6, 8) if vertical else (10, 6))


def test_cpu_marks_are_where_the_mockup_has_them():
    boxes = [s for s in draw(GadgetId.CPU).shapes if isinstance(s, Box)][::2]
    assert len(boxes) == 32
    assert [(b.x, b.y, b.width, b.height) for b in (boxes[0], boxes[3], boxes[4], boxes[16], boxes[31])] == [
        (0, 17, 11.4, 12),
        (40.8, 17, 11.4, 12),
        (0, 31, 11.4, 12),
        (0, 76, 11.4, 7),
        (40.8, 103, 11.4, 7),
    ]
    boxes = [s for s in draw(GadgetId.CPU, vertical=False).shapes if isinstance(s, Box)][::2]
    assert [(b.x, b.y, b.width, b.height) for b in (boxes[0], boxes[7], boxes[16], boxes[31])] == [
        (0, 16, 11.6, 7.4),
        (40.8, 25.2, 11.6, 7.4),
        (58, 16, 7.4, 7.4),
        (85.6, 43.6, 7.4, 7.4),
    ]


def test_high_load_turns_red_and_unknown_load_is_only_a_track():
    loads = (0.91, 0.9, None, *(0.1,) * 29)
    shapes = [s for s in draw(GadgetId.CPU, loads=loads).shapes if isinstance(s, Box)]
    assert [(s.color, s.opacity) for s in shapes[:6]] == [
        ("track", 1),
        ("hot", 1),
        ("track", 1),
        ("load", 0.86),
        ("track", 1),
        ("track", 1),
    ]


def uniform(cores, threads=2):
    pc = fake_pcs.FakePc()
    made = tuple(
        Core(CoreKind.UNIFORM, tuple((c // 32, c * threads + t) for t in range(threads))) for c in range(cores)
    )
    pc.cores = lambda: made
    return pc


@pytest.mark.parametrize("vertical", [True, False])
@pytest.mark.parametrize(
    ("cores", "threads", "marks"),
    [(2, 1, 2), (2, 2, 4), (4, 2, 8), (6, 2, 12), (8, 2, 16), (16, 2, 32), (32, 2, 64), (64, 2, 64), (128, 1, 128)],
)
def test_cpu_fits_any_number_of_cores(vertical, cores, threads, marks):
    d = draw(GadgetId.CPU, vertical, pc=uniform(cores, threads))
    boxes = [s for s in d.shapes if isinstance(s, Box)][::2]
    assert len(boxes) == marks
    assert d.height <= 112
    assert d.width <= 95
    assert all(b.x >= 0 and b.x + b.width <= d.width + 0.5 and b.y + b.height <= d.height for b in boxes)
    assert all(b.width >= 2 and b.height >= 2 for b in boxes)
    places = sorted((b.y, b.x, b.width) for b in boxes)
    for (y1, x1, width), (y2, x2, _) in itertools.pairwise(places):
        assert y2 > y1 or x2 >= x1 + width


def test_cpu_without_core_information_shows_the_total():
    d = draw(GadgetId.CPU, pc=fake_pcs.FakePc())
    assert texts(d) == ["CPU", "26%"]
    assert d.height == 12


@pytest.mark.parametrize("vertical", [True, False])
@pytest.mark.parametrize("count", range(1, 7))
def test_drives_fit(vertical, count):
    d = draw(GadgetId.DRIVES, vertical, drives=count)
    tracks = [s for s in d.shapes if isinstance(s, Box) and s.color == "track"]
    assert len(tracks) == count
    assert all(b.x >= a.x + a.width + 1 for a, b in itertools.pairwise(tracks))
    graph = [x for s in d.shapes if isinstance(s, Path) for x, _ in s.points]
    assert tracks[-1].x + tracks[-1].width <= (52 if vertical else min(graph, default=99))
    assert d.width >= 52


def test_gadgets_without_anything_to_show_are_left_out():
    pc = fake_pcs.four_threads_no_gpu()
    assert draw(GadgetId.GPU, pc=pc) is None
    assert draw(GadgetId.DRIVES, drives=0) is None


def test_unknown_readings_are_dashes():
    view = make_view(known=False)
    for vertical in (True, False):
        for gadget in (GadgetId.CPU, GadgetId.MEMORY, GadgetId.GPU):
            assert UNKNOWN in texts(SLIVER.draw(gadget, vertical, view))
        assert f"↓ {UNKNOWN}" in texts(SLIVER.draw(GadgetId.NETWORK, vertical, view))


def test_clock_changes_once_a_minute_unless_it_has_a_second_hand():
    later, next_minute = NOW.replace(second=37), NOW.replace(minute=8)
    assert draw(GadgetId.CLOCK) == draw(GadgetId.CLOCK, now=later)
    assert draw(GadgetId.CLOCK) != draw(GadgetId.CLOCK, now=next_minute)
    assert draw(GadgetId.CLOCK, second_hand=True) != draw(GadgetId.CLOCK, now=later, second_hand=True)


def test_clock_hands_point_the_right_way():
    lines = [s for s in draw(GadgetId.CLOCK, now=NOW.replace(hour=3, minute=0)).shapes if isinstance(s, Line)]
    hour, minute = lines[-2:]
    assert (hour.x2, hour.y2) == (38.5, 26)
    assert (minute.x2, minute.y2) == (26, 6.5)


def test_month_dots_follow_the_date():
    def today(now):
        dots = [s for s in draw(GadgetId.CALENDAR, now=now).shapes if isinstance(s, Box)]
        (mark,) = (s for s in dots if s.color == "mark")
        return len(dots), dots.index(mark) + 1

    assert today(NOW) == (31, 24)
    assert today(datetime(2027, 1, 1, 0, 0, 1)) == (31, 1)  # noqa: DTZ001
    assert today(datetime(2028, 2, 29)) == (29, 29)  # noqa: DTZ001
    # Six rows, the most a month can have, stay inside the gadget.
    d = draw(GadgetId.CALENDAR, now=datetime(2027, 5, 31))  # noqa: DTZ001
    assert max(s.y + s.height for s in d.shapes if isinstance(s, Box)) <= 76


def test_small_changes_that_are_not_visible_do_not_change_the_drawing():
    assert draw(GadgetId.CPU, loads=(0.5,) * 32) == draw(GadgetId.CPU, loads=(0.5001,) * 32)
    assert any(isinstance(s, Circle) for s in draw(GadgetId.CLOCK).shapes)
