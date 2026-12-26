"""The figures of memory and graphics card in Wide and Panels: what they say, and that a missing one leaves no hole."""

import itertools
import math
from dataclasses import replace

import pytest

from sys_stat_widgets.config import Design, GadgetId
from sys_stat_widgets.model import Gpu, GpuFigures, Memory, MemoryModules
from sys_stat_widgets.processes import Programs
from sys_stat_widgets.ui import theme as themes
from sys_stat_widgets.ui.designs import get_design
from sys_stat_widgets.ui.designs.base import Box, Browsing, Text
from sys_stat_widgets.view import UNKNOWN, details, engine_loads, gpu_words, memory_words
from tests import fake_pcs
from tests.fake_pcs import GB
from tests.test_sliver import make_view
from tests.test_wide import MB, inside, program, programs, reading

pytestmark = pytest.mark.usefixtures("qapp")  # fonts need it

NAN = math.nan
BOTH_WAYS = pytest.mark.parametrize("vertical", [True, False])
FULL = GpuFigures(temperature=44, hottest=90, clock=1.15e9, memory_clock=10.5e9, power=0.25, fan=1075)
CARD = replace(fake_pcs.DEDICATED, name="NVIDIA GeForce RTX 4070 Ti")
ENGINES = (("3D", 0.21), ("Decode", 0.04), ("Copy", 0.02))
MEMORY = Memory(
    26 * GB,
    64 * GB,
    free=16 * GB,
    committed=38 * GB,
    commit_limit=70 * GB,
    modified=round(1.2 * GB),
    paging=0.9 * MB,
    kernel=round(2.2 * GB),
)


@pytest.fixture(autouse=True)
def widths_as_on_windows(monkeypatch):
    """The font of these tests has only wide boxes."""
    monkeypatch.setattr(themes, "text_width", lambda text, size, weight=400, spacing=0: len(text) * size * 0.5)


def gpu(figures=FULL, **values):
    return Gpu(
        **{"adapter": CARD, "usage": 0.21, "memory_used": 4 * GB, "engines": ENGINES, "figures": figures, **values}
    )


def draw(design, gadget, vertical=True, listed=None, modules=MemoryModules(), **values):
    view = reading(make_view(), **values)
    view = replace(view, programs=listed, topology=replace(view.topology, modules=modules))
    return get_design(design).draw(gadget, vertical, view, Browsing())


def texts(drawing):
    return [s.lead + s.text for s in drawing.shapes if isinstance(s, Text)]


def rows(drawing):
    """How far down each text stands."""
    return sorted({s.y for s in drawing.shapes if isinstance(s, Text)})


def apart(drawing):
    """No two texts on a line touch."""
    lines = {}
    for s in drawing.shapes:
        if isinstance(s, Text):
            width = themes.text_width(s.lead + s.text, s.size, s.weight)
            left = s.x - {"left": 0, "center": width / 2, "right": width}[s.align]
            lines.setdefault(s.y, []).append((left, left + width, s.text))
    for line in lines.values():
        for a, b in itertools.pairwise(sorted(line)):
            assert a[1] <= b[0], (a, b)


# --- graphics card ----------------------------------------------------------------------------


def test_graphics_card_in_wide():
    d = draw(Design.WIDE, GadgetId.GPU, gpu=gpu(shared=GB // 2))
    said = texts(d)
    assert said[:3] == ["GPU", "21%", "RTX 4070 Ti"]
    assert {"Video memory 4.0 of 12 GB", "33%"} <= set(said)
    assert said[5:13] == ["3D", "21%", "Copy", "2%", "Decode", "4%", "Encode", "0%"]
    assert said[13:] == [
        *("Temperature", "44 of 90 °C", "Fan", "1075 rpm", "Clock", "1.15 GHz", "Memory clock", "10.5 GHz"),
        *("Power", "25% of limit", "Shared memory", "512 MB"),
    ]
    assert d.height == 154


def test_graphics_card_in_panels():
    d = draw(Design.PANELS, GadgetId.GPU, gpu=gpu())
    assert texts(d) == ["GPU", "21%", "VRAM", "4.0 GB", "44 °C", "1.15 GHz", "Power 25%", "1075 rpm"]
    assert d.height == 92


def test_fan_that_stands_still():
    still = gpu(replace(FULL, fan=0))
    assert "Fan Off" in texts(draw(Design.PANELS, GadgetId.GPU, gpu=still))
    assert "Off" in texts(draw(Design.WIDE, GadgetId.GPU, gpu=still))


@pytest.mark.parametrize(
    "missing",
    [
        n
        for r in range(6)
        for n in itertools.combinations(("temperature", "clock", "memory_clock", "power", "fan"), r + 1)
    ][::3],
)
def test_missing_figures_close_up(missing):
    figures = replace(FULL, **dict.fromkeys(missing))
    for design, vertical in itertools.product((Design.WIDE, Design.PANELS), (True, False)):
        whole, d = (draw(design, GadgetId.GPU, vertical, gpu=gpu(f)) for f in (FULL, figures))
        inside(d)
        apart(d)
        assert "None" not in " ".join(texts(d))
        assert UNKNOWN not in " ".join(texts(d))
        assert len(texts(d)) < len(texts(whole)) or missing == ("memory_clock",)
        assert d.height <= whole.height
        if vertical:
            assert all(b - a <= 26 for a, b in itertools.pairwise(rows(d)[1:]))  # below the graph
            assert d.height - rows(d)[-1] <= 12  # nothing empty at the end


def test_a_card_that_says_nothing():
    for figures in (None, GpuFigures()):
        assert draw(Design.PANELS, GadgetId.GPU, gpu=gpu(figures)).height == 62
        wide = draw(Design.WIDE, GadgetId.GPU, gpu=gpu(figures))
        assert wide.height == 107
        assert "Temperature" not in texts(wide)
        assert draw(Design.WIDE, GadgetId.GPU, False, gpu=gpu(figures)).width == 284


@BOTH_WAYS
def test_figures_unknown_for_now_are_dashes_and_keep_their_place(vertical):
    asleep = GpuFigures(NAN, 90, NAN, NAN, NAN, NAN)
    for design in (Design.WIDE, Design.PANELS):
        known, d = (draw(design, GadgetId.GPU, vertical, gpu=gpu(f)) for f in (FULL, asleep))
        assert (d.width, d.height, rows(d)) == (known.width, known.height, rows(known))
        assert "nan" not in " ".join(texts(d))
        assert sum(UNKNOWN in t for t in texts(d)) >= 4
    assert f"Temp {UNKNOWN}" in texts(draw(Design.PANELS, GadgetId.GPU, vertical, gpu=gpu(asleep)))


@BOTH_WAYS
def test_long_names_fit(vertical):
    long = replace(CARD, name="NVIDIA RTX 6000 Ada Generation Laptop GPU with Max-Q Design and more")
    busy = GpuFigures(104, 105, 12.75e9, 21.25e9, 1.08, 10_800)
    d = draw(Design.WIDE, GadgetId.GPU, vertical, gpu=gpu(busy, adapter=long, usage=1.0, shared=1000 * MB))
    inside(d)
    apart(d)
    d = draw(Design.PANELS, GadgetId.GPU, vertical, gpu=gpu(busy, adapter=long, usage=1.0, memory_used=100 * GB))
    inside(d)
    apart(d)


@BOTH_WAYS
def test_card_that_shares_the_main_memory(vertical):
    d = draw(Design.WIDE, GadgetId.GPU, vertical, gpu=gpu(adapter=fake_pcs.INTEGRATED, figures=GpuFigures(clock=1e9)))
    assert any(t.startswith("Memory 4.0 of") for t in texts(d))
    assert "Shared memory" not in texts(d)
    inside(d)


WEAK = replace(CARD, luid=99, name="Intel UHD Graphics", shares_memory=True)


@BOTH_WAYS
@pytest.mark.parametrize("design", [Design.WIDE, Design.PANELS])
def test_size_does_not_depend_on_which_card_is_shown(design, vertical):
    strong = gpu(shared=GB)
    weak = gpu(GpuFigures(clock=1e9), adapter=WEAK)
    unknown = replace(strong, figures=GpuFigures().after(FULL)), replace(weak, figures=None)
    first = draw(design, GadgetId.GPU, vertical, gpu=strong, gpus=(strong, unknown[1]))
    second = draw(design, GadgetId.GPU, vertical, gpu=weak, gpus=(unknown[0], weak))
    third = draw(design, GadgetId.GPU, vertical, gpu=unknown[1], gpus=(unknown[0], unknown[1]))
    assert (first.width, first.height) == (second.width, second.height) == (third.width, third.height)
    assert "1.00 GHz" in texts(second)
    assert "44 °C" not in " ".join(texts(second))  # nothing of the other card
    for d in (first, second, third):
        inside(d)
        apart(d)
    alone = draw(design, GadgetId.GPU, vertical, gpu=weak, gpus=(weak,))
    assert alone.height < first.height or not vertical  # a PC with one card needs no spare room


def test_main_memory_unknown_for_now_keeps_its_row():
    known, now = (draw(Design.WIDE, GadgetId.GPU, gpu=gpu(shared=s)) for s in (GB, NAN))
    assert (known.height, rows(known)) == (now.height, rows(now))
    assert texts(now)[-2:] == ["Shared memory", UNKNOWN]


def test_engines():
    names = [name for name, _ in engine_loads(gpu())]
    assert names == ["3D", "Copy", "Decode", "Encode"]
    assert engine_loads(gpu(engines=(("Video", 0.5),))) == [("3D", 0.0), ("Copy", 0.0), ("Video", 0.5)]
    assert {load for _, load in engine_loads(gpu(usage=None))} == {load for _, load in engine_loads(None)} == {None}
    assert gpu_words(None) == {}


# --- memory -----------------------------------------------------------------------------------


def test_memory_in_wide():
    d = draw(Design.WIDE, GadgetId.MEMORY, listed=programs(5), modules=MemoryModules("DDR5", 4800), memory=MEMORY)
    said = texts(d)
    assert said[:3] == ["Memory", "26.0 of 64 GB", "DDR5, 4800 MT/s"]
    assert set(said[3:6]) == {"In use 41%", "Cached 34%", "Free 25%"}
    assert said[6:14] == [
        *("Committed", "38.0 of 70.0 GB", "Paging", "0.9 MB/s"),
        *("Waiting to be saved", "1.2 GB", "Windows kernel", "2.2 GB"),
    ]
    assert said[14:] == ["Largest programs", "large0", "9.0 GB", "large1", "8.0 GB", "large2", "7.0 GB"]


def test_memory_in_panels():
    d = draw(Design.PANELS, GadgetId.MEMORY, memory=MEMORY)
    assert texts(d)[2:] == ["Cached", "22.0 GB", "Committed", "38.0 GB", "Paging", "0.9 MB/s"]
    assert d.height == 92
    few = draw(Design.PANELS, GadgetId.MEMORY, memory=replace(MEMORY, committed=None, paging=None))
    assert texts(few)[2:] == ["Cached", "22.0 GB"]
    assert few.height == 68


@pytest.mark.parametrize(
    ("modules", "shown"),
    [(MemoryModules("LPDDR5"), "LPDDR5"), (MemoryModules("", 3200), "3200 MT/s"), (MemoryModules(), None)],
)
def test_modules(modules, shown):
    said = texts(draw(Design.WIDE, GadgetId.MEMORY, modules=modules, memory=MEMORY))
    assert said[2] == shown if shown else "MT/s" not in " ".join(said)


def test_largest_programs_follow_the_setting_for_processes():
    heights = {n: draw(Design.WIDE, GadgetId.MEMORY, listed=programs(n), memory=MEMORY).height for n in range(6)}
    assert len(set(heights.values())) == 1  # also while they are being read
    assert "Reading processes…" in texts(draw(Design.WIDE, GadgetId.MEMORY, listed=programs(0), memory=MEMORY))
    for listed in (None, programs(0, 2, 0)):
        d = draw(Design.WIDE, GadgetId.MEMORY, listed=listed, memory=MEMORY)
        assert "Largest programs" not in texts(d)
        assert d.height < heights[0]
        assert draw(Design.WIDE, GadgetId.MEMORY, False, listed=listed, memory=MEMORY).width == 284


@BOTH_WAYS
def test_long_names_and_large_amounts_of_memory_fit(vertical):
    names = tuple(program("w" * 90, memory=(900 - i) * GB) for i in range(5))
    huge = Memory(
        *(1000 * GB, 2000 * GB),
        free=500 * GB,
        committed=1100 * GB,
        commit_limit=2300 * GB,
        modified=900 * GB,
        paging=12345.0 * MB,
        kernel=99 * GB,
    )
    listed = Programs(5, names, (), names)
    for design in (Design.WIDE, Design.PANELS):
        d = draw(design, GadgetId.MEMORY, vertical, listed=listed, modules=MemoryModules("LPDDR5", 10667), memory=huge)
        inside(d)
        apart(d)


def test_bars_of_programs_never_leave_their_track():
    one = Programs(5, (), (), (program("huge", memory=40 * GB), program("tiny", memory=1)))
    d = draw(Design.WIDE, GadgetId.MEMORY, listed=one, memory=MEMORY)
    bars = [s for s in d.shapes if isinstance(s, Box) and s.x == 110]
    assert [b.width for b in bars] == [110, 110, 110, 5]


@BOTH_WAYS
def test_memory_that_can_not_be_read(vertical):
    known, gone = (draw(Design.WIDE, GadgetId.MEMORY, vertical, memory=m) for m in (MEMORY, None))
    assert (gone.width, gone.height) == (known.width, known.height)
    assert texts(gone).count(UNKNOWN) == 5
    assert set(memory_words(make_view(known=False).reading).values()) == {UNKNOWN}


GIVEN = frozenset({"free", "committed", "modified", "paging", "kernel"})


@BOTH_WAYS
def test_figure_of_the_memory_missing_in_one_sample_keeps_its_place(vertical):
    missing = replace(MEMORY, free=None, committed=None, commit_limit=None, modified=None, paging=None, kernel=None)
    for design, now in itertools.product((Design.WIDE, Design.PANELS), (missing, None)):
        known, d = (draw(design, GadgetId.MEMORY, vertical, memory=m, memory_gives=GIVEN) for m in (MEMORY, now))
        assert (d.width, d.height, rows(d)) == (known.width, known.height, rows(known))
        assert sum(UNKNOWN in t for t in texts(d)) >= 3
        inside(d)
        apart(d)


def test_only_figures_the_pc_gives_are_dashes():
    gives = GIVEN - {"paging"}
    for memory in (replace(MEMORY, paging=None, kernel=None), None):
        words = memory_words(reading(make_view(), memory=memory, memory_gives=gives).reading)
        assert words["Windows kernel"] == UNKNOWN
        assert "Paging" not in words


def test_pop_up_of_the_memory_keeps_its_rows_too():
    missing = replace(MEMORY, free=None, committed=None)
    known, now = (
        details(GadgetId.MEMORY, reading(make_view(), memory=m, memory_gives=GIVEN)).table for m in (MEMORY, missing)
    )
    assert [row[0] for row in now] == [row[0] for row in known]
    assert [row[1] for row in now[1:]] == [UNKNOWN] * 3
