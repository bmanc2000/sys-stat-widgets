"""Wide: 300 px, every gadget on a pane of its own with more figures. Laid out as mockups/groups.html.

The mockup shows Wide upright. Lying flat all gadgets are as high as the calendar, and what does not fit below goes
beside: the next events, the list of processes, and more than four drives.
"""

import calendar
import math
from dataclasses import dataclass
from datetime import date, timedelta
from typing import TYPE_CHECKING

from sys_stat_widgets import history
from sys_stat_widgets.config import CLAUDE_GADGETS, Design, GadgetId
from sys_stat_widgets.events import State, clock, coming
from sys_stat_widgets.history import Trace, highest
from sys_stat_widgets.month import Month
from sys_stat_widgets.ui import theme as themes
from sys_stat_widgets.ui.designs import claude, process_list
from sys_stat_widgets.ui.designs.base import (
    GUTTER,
    Box,
    Browsing,
    Circle,
    Drawing,
    Layout,
    OpenIn,
    Shape,
    Spot,
    Text,
    arrow_colors,
    bar,
    baseline,
    clock_face,
    letters,
    load_color,
    memory_bar,
    runs,
    separate_panes,
    shortened,
)
from sys_stat_widgets.view import (
    UNKNOWN,
    View,
    adapter_name,
    bit_rate,
    core_summary,
    download,
    engine_loads,
    gigabytes,
    gives_memory,
    gpu_load,
    gpu_memory_load,
    gpu_words,
    memory_load,
    memory_words,
    most_figures,
    number,
    other_day,
    percent,
    short_gpu_name,
    size,
    upload,
    week,
    whole,
)

if TYPE_CHECKING:
    from array import array
    from collections.abc import Sequence
    from datetime import datetime

    from sys_stat_widgets.colors import Paint, Pair
    from sys_stat_widgets.events import Column
    from sys_stat_widgets.model import Gpu, Memory, MemoryModules
    from sys_stat_widgets.processes import Programs
    from sys_stat_widgets.zones import ZoneTime

_WIDTH = 284
_PADDING, _RADIUS = 8, 8
_ACROSS = 2 * _PADDING  # between two parts beside each other
_FLAT = 136  # height of every gadget when the strip lies flat
_GB = 1024**3

# Lines of text: the usual size, the small one, and the heading with its larger number.
_LINE, _SMALL, _HEAD = 14.85, 13.5, 17.84
_BAR = 5


class Wide:
    thickness = _WIDTH + 2 * _PADDING

    def draw(self, gadget: GadgetId, vertical: bool, view: View, browsing: Browsing = Browsing()) -> Drawing | None:
        if gadget in CLAUDE_GADGETS:
            return claude.draw(Design.WIDE, gadget, vertical, view)
        return _GADGETS[gadget](view, vertical, browsing)

    def arrange(self, drawings: Sequence[tuple[GadgetId, Drawing]], vertical: bool) -> Layout:
        return separate_panes(drawings, vertical, _PADDING, lambda _gadget: _RADIUS)


# --- parts ------------------------------------------------------------------------------------


def _head(label: str, value: str, detail: str = "") -> list[Shape]:
    base = baseline(0, 17.55, 13)
    shapes: list[Shape] = [Text(0, base, label, "dim"), Text(_WIDTH, base, value, size=13, weight=700, align="right")]
    if detail:
        right = _WIDTH - themes.text_width(value, 13, 700) - 6
        room = right - themes.text_width(label, 11) - 12
        shapes.append(Text(right, base, shortened(detail, room, 11), "dim", align="right"))
    return shapes


def _small(y: float, left: str, *right: str) -> list[Shape]:
    """A line of small text: one part on the left, the others from the right edge, 6 px apart."""
    base = baseline(y, _SMALL, 10)
    shapes: list[Shape] = [Text(0, base, left, "dim", 10)]
    x = _WIDTH
    for text in reversed(right):
        shapes.append(Text(x, base, text, "dim", 10, align="right"))
        x -= themes.text_width(text, 10) + 6
    return shapes


def _graph(values: array[float], y: float, tall: float, top: float, paint: Paint, left: float = 0) -> list[Shape]:
    """With 2 px to spare above and none below, as in the mockup."""
    return runs(values, left, y + tall, (_WIDTH - left) / (len(values) - 1), 2 - tall, top, paint)


def _seconds(view: View) -> tuple[Trace, int]:
    return view.trace or Trace(), view.minutes * 60


# --- gadgets ----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _ClockSizes:
    """Of the clock: its height, which its face fills, and the lines beside that, as baseline and size."""

    height: int
    gap: int  # between the face and the text
    time: tuple[float, int]
    weekday: tuple[float, int]
    day: tuple[float, int]
    week: tuple[float, int]
    # With other time zones
    small_time: tuple[float, int]
    short_day: tuple[float, int]
    rule: float
    zone: float
    pitch: float


_CLOCK = _ClockSizes(112, 12, (39, 38), (60, 15), (78, 14), (96, 11), (32, 34), (48, 12), 57, 73.5, 16.5)
_CLOCK_FLAT = _ClockSizes(_FLAT, 14, (48, 42), (73, 16), (92, 15), (112, 11), (42, 38), (62, 13), 74, 94, 18)


def _clock(view: View, vertical: bool, _browsing: Browsing) -> Drawing:
    now, s = view.now, _CLOCK if vertical else _CLOCK_FLAT
    left = s.height + s.gap
    hours, half = clock(now).split()
    weekday, day = calendar.day_name[now.weekday()], f"{calendar.month_name[now.month]} {now.day}"
    y, size_ = s.small_time if view.zones else s.time
    shapes = [
        *clock_face(now, s.height / 2, s.height / 2, s.height / 2 - 1, view.second_hand),
        Text(left, y, hours, size=size_, weight=600),
        Text(_WIDTH, y, half, "dim", 13, 600, "right"),
    ]
    if view.zones:
        shapes += [
            Text(left, s.short_day[0], f"{weekday[:3]}, {day}", size=s.short_day[1]),
            Box(left, s.rule, _WIDTH - left, 1, "edge"),
        ]
        for n, zone in enumerate(view.zones):
            shapes += _zone(zone, now, left, s.zone + n * s.pitch)
    else:
        words, size_ = week(view), s.week[1]
        if themes.text_width(words, size_) > _WIDTH - left:
            words = words.replace("PC on for", "on")  # the pop-up says it in full
        shapes += [
            Text(left, s.weekday[0], weekday, size=s.weekday[1], weight=600),
            Text(left, s.day[0], day, size=s.day[1]),
            Text(left, s.week[0], shortened(words, _WIDTH - left, size_), "dim", size_),
        ]
    return Drawing(_WIDTH, s.height, tuple(shapes))


def _zone(zone: ZoneTime, now: datetime, left: float, y: float) -> list[Shape]:
    """What a place is called and the time there, with the weekday if that is another one."""
    time, day = clock(zone.at), other_day(zone, now)
    right = _WIDTH - themes.text_width(time, 12, 600) - 6
    shapes: list[Shape] = [Text(_WIDTH, y, time, size=12, weight=600, align="right")]
    if day:
        shapes.append(Text(right, y, day, "dim", 11, align="right"))
        right -= themes.text_width(day, 11) + 6
    return [Text(left, y, shortened(zone.name, right - left, 12), "dim", 12), *shapes]


_COLUMN, _ROW, _WEEKS = _WIDTH / 7, 20, 100  # the days always take the room of five weeks
_ARROW = 24
_EVENTS, _EVENTS_FLAT = 3, 6
_EVENT = _LINE + 3
_TIME_LEFT, _TITLE_LEFT = 15, 75


def _calendar(view: View, vertical: bool, browsing: Browsing) -> Drawing:
    today = view.now.date()
    month = browsing.month or Month.of(today)
    shapes: list[Shape] = []
    spots: list[Spot] = []

    def spot(x: float, y: float, width: float, height: float, action: int | date | OpenIn, marked: bool = True) -> None:
        spots.append(Spot(x, y, width, height, action))
        if marked and spots[-1] == browsing.under_pointer:
            shapes.append(Box(x, y, width, height, "track", 1, 4))

    base = baseline(0, _LINE, 11)
    title_width = themes.text_width(month.title, 11, 700) + 12
    spot(-4, -2, _ARROW, 18, -1)
    spot((_WIDTH - title_width) / 2, -2, title_width, 18, 0)
    spot(_WIDTH + 4 - _ARROW, -2, _ARROW, 18, 1)
    shapes += [
        Text(0, base, "\N{SINGLE LEFT-POINTING ANGLE QUOTATION MARK}"),
        Text(_WIDTH / 2, base, month.title, weight=700, align="center"),
        Text(_WIDTH, base, "\N{SINGLE RIGHT-POINTING ANGLE QUOTATION MARK}", align="right"),
    ]
    letters = baseline(_LINE, _ROW, 11)
    shapes += [Text((i + 0.5) * _COLUMN, letters, letter, "dim", align="center") for i, letter in enumerate("SMTWTFS")]
    top = _LINE + _ROW
    weeks = math.ceil((month.first_column + month.days) / 7)
    pitch = min(_ROW, _WEEKS / weeks)  # a month with six weeks is a little closer, so that nothing below it moves
    for number_ in range(1, month.days + 1):
        row, column = divmod(number_ + month.first_column - 1, 7)
        day = date(month.year, month.month, number_)
        x, y = column * _COLUMN, top + row * pitch
        spot(x, y, _COLUMN, pitch, day, marked=day != today)
        if day == today:
            shapes.append(Box(x, y, _COLUMN, pitch, "mark", 1, 4))
        color, weight = ("on_mark", 700) if day == today else ("ink", 400)
        shapes.append(Text(x + _COLUMN / 2, baseline(y, pitch, 11), str(number_), color, 11, weight, "center"))
    height = top + _WEEKS
    if not view.calendars:
        return Drawing(_WIDTH, round(height) if vertical else _FLAT, tuple(shapes), tuple(spots))

    if vertical:
        shapes.append(process_list.rule(0, height + 6, _WIDTH))
        left, y, limit = 0, height + 11, _EVENTS
    else:
        left, y, limit = _WIDTH + _ACROSS, 0, _EVENTS_FLAT
    shapes.append(Text(left, baseline(y, _LINE, 11), "Next", "dim"))
    if problem := _problem(view.calendars):
        text = shortened(problem, _WIDTH - 40, 10)
        shapes.append(Text(left + _WIDTH, baseline(y, _LINE, 10), text, "late", 10, align="right"))
    y += _LINE
    events = coming(view.calendars, view.now, limit)
    for at in events:
        y += 3
        spot(left - 4, y - 1.5, _WIDTH + 8, _EVENT, OpenIn(at.kind, at.day))
        middle, base = y + 3.92 + 3.5, baseline(y, _LINE, 11)
        if at.kind == "google":
            shapes.append(Circle(left + 3.5, middle, 3.5, at.kind))
        else:
            shapes.append(Box(left, middle - 3.5, 7, 7, at.kind, 1, 1))
        room = _WIDTH - _TITLE_LEFT
        if at.day != today:
            when = _day_name(at.day, today)
            shapes.append(Text(left + _WIDTH, base, when, "dim", align="right"))
            room -= themes.text_width(when, 11) + 8
        shapes += [
            Text(left + _TIME_LEFT, base, at.event.label(at.day), "dim"),
            Text(left + _TITLE_LEFT, base, shortened(at.event.title, room, 11)),
        ]
        y += _LINE
    if not events:
        y += 3
        reading = any(c.events is None and c.state is State.READING for c in view.calendars)
        known = any(c.events is not None for c in view.calendars)
        note = "Reading events\N{HORIZONTAL ELLIPSIS}" if reading else "No events soon" if known else UNKNOWN
        shapes.append(Text(left, baseline(y, _LINE, 11), note, "dim"))
        y += _LINE
    size_ = (_WIDTH, round(y)) if vertical else (left + _WIDTH, _FLAT)
    return Drawing(*size_, tuple(shapes), tuple(spots))


def _problem(columns: tuple[Column, ...]) -> str:
    """Of the first calendar whose events are old or can't be read."""
    from sys_stat_widgets.ui.months import NOTES  # not above, as that module needs this package

    for column in columns:
        if column.late:
            return column.late
        if column.state not in (State.READY, State.READING):
            return NOTES[column.state]
    return ""


def _day_name(day: date, today: date) -> str:
    if day == today + timedelta(days=1):
        return "Tomorrow"
    if day < today + timedelta(days=7):
        return calendar.day_name[day.weekday()]
    return f"{calendar.month_abbr[day.month]} {day.day}"


_CORES = 30
_FLAT_ROWS = 7


def _cpu(view: View, vertical: bool, browsing: Browsing) -> Drawing:
    reading, (trace, seconds) = view.reading, _seconds(view)
    speed = f"{reading.clock / 1e9:.1f} GHz" if reading.clock else ""
    tall = 40 if vertical else 56
    y = _HEAD + 5
    shapes = [
        *_head("CPU", percent(reading.cpu), speed),
        *_graph(trace.last(history.CPU, seconds), y, tall, 1, view.paint(GadgetId.CPU)),
    ]
    y += tall + 6
    if view.topology.cores:
        shapes += _cores(view, y)
        y += _CORES + 6
    count = f"{reading.processes} processes" if reading.processes is not None else ""
    shapes += _small(y, core_summary(view.topology), *([count] if count else []))
    y += _SMALL
    programs = view.programs
    if programs is None:
        return Drawing(_WIDTH, round(y) if vertical else _FLAT, tuple(shapes))

    spots: list[Spot] = []
    look = process_list.STRIP

    def add(rows: list, x: float, y: float) -> None:
        drawn, more = process_list.rows(
            rows, programs.can_pin, view.minutes, (x, y), _WIDTH, look, browsing.under_pointer
        )
        shapes.extend(drawn)
        spots.extend(more)

    top = process_list.padded(programs.top, programs.count)
    title = "Top processes" if top else "Pinned processes"
    if vertical:
        y += 4
        shapes += process_list.headings(title, 0, y, _WIDTH, look)
        y += look.pitch
        shapes += process_list.reading_note(programs, (0, y), look)
        add(top, 0, y)
        y += len(top) * look.pitch
        if top and programs.pinned:
            shapes.append(process_list.rule(0, y + 3, _WIDTH))
            y += 9
        add(list(programs.pinned), 0, y)
        y += len(programs.pinned) * look.pitch + 1
        shapes += _small(y, process_list.hint(programs))
        return Drawing(_WIDTH, round(y + _SMALL), tuple(shapes), tuple(spots))

    x = 0.0
    everything = [*top, *programs.pinned]
    for first in range(0, len(everything), _FLAT_ROWS):
        x += _WIDTH + _ACROSS
        shapes += process_list.headings(title if first == 0 else "", x, 0, _WIDTH, look)
        if first == 0:
            shapes += process_list.reading_note(programs, (x, look.pitch), look)
        add(everything[first : first + _FLAT_ROWS], x, look.pitch)
    return Drawing(x + _WIDTH, _FLAT, tuple(shapes), tuple(spots))


def _cores(view: View, y: float) -> list[Shape]:
    """A bar for each core, with a little more room between the two kinds."""
    cores = view.topology.cores
    count = len(cores)
    split = 3 if len({core.kind for core in cores}) > 1 else 0
    pair = view.pair(GadgetId.CPU)
    gap = 2 if count <= 48 else 1 if count <= 96 else 0.5
    width = (_WIDTH - split - gap * (count - 1)) / count
    shapes: list[Shape] = []
    x = 0.0
    for i, (core, load) in enumerate(zip(cores, view.reading.core_loads(view.topology), strict=True)):
        if i and core.kind is not cores[i - 1].kind:
            x += split
        shapes.append(Box(round(x, 2), y, round(width, 2), _CORES, "track", 1, 1))
        if load is not None:
            tall = round(_CORES * load, 1)
            shapes.append(Box(round(x, 2), y + _CORES - tall, round(width, 2), tall, load_color(load, pair), 1, 1))
        x += width + gap
    return shapes


_COLUMN_PITCH, _COLUMN_WIDTH, _ROW_PITCH = 150, 134, 15  # of small figures, two beside each other
_LISTED, _LISTED_PITCH = 3, 16


def _pairs(figures: list[tuple[str, str]], x: float, base: float) -> list[Shape]:
    """Names and values, two on a line; the first line of text stands on ``base``."""
    shapes: list[Shape] = []
    for i, (name, value) in enumerate(figures):
        row, column = divmod(i, 2)
        left, y = x + column * _COLUMN_PITCH, base + row * _ROW_PITCH
        shapes += [Text(left, y, name, "dim", 10), Text(left + _COLUMN_WIDTH, y, value, size=10, align="right")]
    return shapes


def _committed(memory: Memory | None) -> str:
    """Of how much that can be promised, as exactly as there is room for."""
    if memory is None or memory.committed is None:
        return UNKNOWN
    now, most = memory.committed, memory.commit_limit
    if most is None:
        return size(now)
    texts = (f"{gigabytes(now)} of {gigabytes(most)} GB", f"{whole(now / _GB)} of {whole(most / _GB)} GB")
    room = _COLUMN_WIDTH - themes.text_width("Committed", 10) - 4
    return next((t for t in texts if themes.text_width(t, 10) <= room), size(now))


def _memory(view: View, vertical: bool, _browsing: Browsing) -> Drawing:
    m, load = view.reading.memory, memory_load(view.reading)
    pair, (trace, seconds) = view.pair(GadgetId.MEMORY), _seconds(view)
    # Windows counts slightly less than what is installed, so the total is rounded up.
    amount = f"{gigabytes(m.used)} of {math.ceil(m.total / _GB)} GB" if m else UNKNOWN
    words = memory_words(view.reading)
    names = ("Committed", "Paging", "Waiting to be saved", "Windows kernel")
    figures = [(name, _committed(m) if name == "Committed" else words[name]) for name in names if name in words]
    needed = 84 + _ROW_PITCH * math.ceil(len(figures) / 2)
    more = 0 if vertical else _FLAT - needed
    y, tall = _HEAD + 5, 30 + more
    shares = [f"In use {percent(load)}"]
    if gives_memory(view.reading, "free"):
        free = m.free / m.total if m and m.free is not None else None
        shares += [f"Cached {percent(None if free is None else max(1 - load - free, 0))}", f"Free {percent(free)}"]
    shapes = [
        *_head("Memory", amount, _modules(view.topology.modules)),
        *_graph(trace.last(history.MEMORY, seconds), y, tall, 1, view.paint(GadgetId.MEMORY)),
        *memory_bar(0, y + tall + 5, _WIDTH, _BAR, m, pair),
        *_small(y + tall + 13, *shares),
        *_pairs(figures, 0, 97 + more),
    ]
    programs = view.programs
    if programs is None or not programs.count:
        return Drawing(_WIDTH, needed if vertical else _FLAT, tuple(shapes))
    left, base = (0, needed + 18) if vertical else (_WIDTH + _ACROSS, 13)
    shapes += _largest(programs, m, pair, left, base)
    end = base + 17 + (_LISTED - 1) * _LISTED_PITCH + 3
    return Drawing(left + _WIDTH, end if vertical else _FLAT, tuple(shapes))


def _modules(modules: MemoryModules) -> str:
    return ", ".join([*([modules.kind] if modules.kind else []), *([f"{modules.speed} MT/s"] if modules.speed else [])])


def _largest(programs: Programs, memory: Memory | None, pair: Pair | None, x: float, base: float) -> list[Shape]:
    """The programs that use most memory. The room for them is always the same."""
    shapes: list[Shape] = [Text(x, base, "Largest programs", "dim")]
    listed = [p for p in programs.largest if p.memory is not None][:_LISTED]
    if not listed:
        return [*shapes, Text(x, base + 17, process_list.READING, "dim")]
    total = memory.total if memory else 0
    # A tenth of the memory fills the bar, or the largest one if that has more. A quarter has the high color.
    full = max(total / 10, *(p.memory for p in listed), 1)
    for i, program in enumerate(listed):
        y = base + 17 + i * _LISTED_PITCH
        color = pair.at(4 * program.memory / total if total else 0) if pair else "load"
        filled = round(max(_BAR, 110 * program.memory / full), 1)
        shapes += [
            Text(x, y, shortened(program.name, 102, 11)),
            *bar(x + 110, y - 6, 110, _BAR, None),
            Box(x + 110, y - 6, filled, _BAR, color, 1, _BAR / 2),
            Text(x + _WIDTH, y, size(program.memory), "dim", align="right"),
        ]
    return shapes


def _gpu(view: View, vertical: bool, _browsing: Browsing) -> Drawing | None:
    if not view.topology.gpus:
        return None
    reading, (trace, seconds) = view.reading, _seconds(view)
    gpu, pair = reading.gpu, view.pair(GadgetId.GPU)
    figures = _gpu_figures(gpu)
    rows = math.ceil(most_figures(reading, lambda g: len(_gpu_figures(g))) / 2)
    more = 0 if vertical else _FLAT - 107
    y, tall = _HEAD + 5, 30 + more
    memory = UNKNOWN
    if gpu is not None and gpu.memory_used is not None:
        memory = f"{gigabytes(gpu.memory_used)} GB"
        if gpu.adapter.memory_total:
            total = gigabytes(gpu.adapter.memory_total).removesuffix(".0")
            memory = f"{gigabytes(gpu.memory_used)} of {total} GB"
    shares = gpu is not None and gpu.adapter.shares_memory
    full = gpu_memory_load(reading)
    shapes = [
        *_head("GPU", percent(gpu_load(reading)), short_gpu_name(gpu.adapter.name) if gpu else ""),
        *_graph(
            trace.last(history.gpu(gpu.adapter.luid if gpu else -1), seconds),
            y,
            tall,
            1,
            view.paint(GadgetId.GPU),
        ),
        *bar(0, y + tall + 5, _WIDTH, _BAR, full, pair),
        *_small(
            y + tall + 13,
            f"{'Memory' if shares else 'Video memory'} {memory}",
            *([percent(full)] if full is not None else []),
        ),
        *_engines(engine_loads(gpu), 96 + more, pair),
    ]
    left, base = (0, 122) if vertical else (_WIDTH + _ACROSS, 32)
    shapes += _pairs(figures, left, base)
    if not vertical:
        return Drawing(left + _WIDTH if rows else _WIDTH, _FLAT, tuple(shapes))
    return Drawing(_WIDTH, 109 + _ROW_PITCH * rows if rows else 107, tuple(shapes))


def _gpu_figures(gpu: Gpu | None) -> list[tuple[str, str]]:
    words = gpu_words(gpu)
    hottest = gpu.figures.hottest if gpu and gpu.figures else None
    if words.get("Temperature", UNKNOWN) != UNKNOWN and hottest and hottest == hottest:  # not NaN
        words["Temperature"] = words["Temperature"].replace(" ", f" of {whole(hottest)} ")
    if words.get("Power", UNKNOWN) != UNKNOWN:
        words["Power"] += " of limit"
    if gpu is not None and gpu.shared is not None:
        words["Shared memory"] = UNKNOWN if math.isnan(gpu.shared) else size(gpu.shared)
    return list(words.items())


_ENGINE_GAP, _ENGINE_BAR = 6.8, 4


def _engines(loads: list[tuple[str, float | None]], base: float, pair: Pair | None) -> list[Shape]:
    """A small meter for each kind of work, beside each other."""
    width = (_WIDTH - _ENGINE_GAP * (len(loads) - 1)) / len(loads)
    shapes: list[Shape] = []
    for i, (name, load) in enumerate(loads):
        x = round(i * (width + _ENGINE_GAP), 1)
        shapes += [
            Text(x, base, name, "dim", 10),
            Text(x + width, base, percent(load), size=10, align="right"),
            *bar(x, base + 5, width, _ENGINE_BAR, load or None, pair),  # nothing at all for no work
        ]
    return shapes


_DRIVE = _LINE + _BAR + 5
_FLAT_DRIVES = 4


def _drives(view: View, vertical: bool, _browsing: Browsing) -> Drawing | None:
    drives = view.drives
    if not drives:
        return None
    columns = 1 if vertical or len(drives) <= _FLAT_DRIVES else 2
    count = math.ceil(len(drives) / columns)
    pair = view.pair(GadgetId.DRIVES)
    incoming, outgoing = ("dim", "dim") if pair else ("in", "out")
    shapes: list[Shape] = [Text(0, baseline(0, _LINE, 11), "Drives", "dim")]
    for i, d in enumerate(drives):
        column, row = divmod(i, count)
        x, y = column * (_WIDTH + _ACROSS), _LINE + 5 + row * _DRIVE
        base = baseline(y, _LINE, 11)
        letter = f"{d.letter} "
        free = whole(d.free / _GB)
        room = f"{number(d.free / 1024**4)} TB" if free > 999 else f"{free} GB"
        busy = f", {percent(d.busy)} busy" if d.busy is not None else ""
        shapes += [
            Text(x, base, letter, weight=700),
            Text(x + themes.text_width(letter, 11, 700), base, f"{room} free{busy}", "dim"),
            *bar(x, y + _LINE, _WIDTH, _BAR, 1 - d.free / d.total, pair),
        ]
        right = x + _WIDTH
        for text, color in (
            ("MB/s", "dim"),
            (_megabytes(d.write), "ink"),
            ("W", outgoing),
            (_megabytes(d.read), "ink"),
            ("R", incoming),
        ):
            shapes.append(Text(right, base, text, color, align="right"))
            right -= themes.text_width(text, 11) + 6
    height = round(_LINE + count * _DRIVE) if vertical else _FLAT
    return Drawing((columns - 1) * (_WIDTH + _ACROSS) + _WIDTH, height, tuple(shapes))


def _megabytes(speed: float | None) -> str:
    return number(None if speed is None else speed / 1024**2)


_NOW, _PEAK = 148, 206  # right edges of the columns


def _network(view: View, vertical: bool, _browsing: Browsing) -> Drawing:
    """Both directions on one scale, so that they can be compared."""
    reading, (trace, seconds) = view.reading, _seconds(view)
    network = reading.network
    link = bit_rate(network.link) if network and network.link else ""
    down, up = trace.last(history.DOWNLOAD, seconds), trace.last(history.UPLOAD, seconds)
    more = 0 if vertical else _FLAT - 120
    tall, below = 28 + more * 2 / 3, 16 + more / 3
    unit = max((highest(down) or 0) / (tall - 2), (highest(up) or 0) / (below - 2), 10 / (tall - 2))
    y, most = _HEAD + 5, unit * (tall - 2)
    paints = view.directions
    shapes = [
        *_head("Network", adapter_name(reading), link),
        *letters(0, y + tall, tall, below),
        *_graph(down, y - 0.5, tall, most, paints[0], GUTTER),
        *runs(
            up,
            GUTTER,
            y + tall + 0.5,
            (_WIDTH - GUTTER) / (len(up) - 1),
            below - 2,
            unit * (below - 2),
            paints[1],
            most,
        ),
    ]
    now_down, now_up = download(reading), upload(reading)
    colors = arrow_colors(view, (now_down or 0) / most, (now_up or 0) / most)
    colored = view.pair(GadgetId.NETWORK) is not None
    y += tall + below + 5
    peak = network.peak if network and network.peak else (None, None)
    total = network.total if network and network.total else (None, None)
    base = baseline(y, _LINE, 11)
    shapes += [
        Text(0, base, "Mbps", "dim"),
        Text(_NOW, base, "Now", "dim", align="right"),
        Text(_PEAK, base, "Peak", "dim", align="right"),
        Text(_WIDTH, base, "Since start", "dim", align="right"),
    ]
    for arrow, name, color, now, highest_, amount in (
        ("↓", " Download", colors[0], now_down, peak[0], total[0]),
        ("↑", " Upload", colors[1], now_up, peak[1], total[1]),
    ):
        y += _LINE + 2
        base = baseline(y, _LINE, 11)
        shapes += [
            Text(0, base, name, lead=arrow, lead_color=color) if colored else Text(0, base, arrow + name),
            Text(_NOW, base, number(now), weight=700, align="right"),
            Text(_PEAK, base, number(None if highest_ is None else highest_ * 8 / 1e6), align="right"),
            Text(_WIDTH, base, size(amount), align="right"),
        ]
    return Drawing(_WIDTH, 120 if vertical else _FLAT, tuple(shapes))


_GADGETS = {
    GadgetId.CLOCK: _clock,
    GadgetId.CALENDAR: _calendar,
    GadgetId.CPU: _cpu,
    GadgetId.MEMORY: _memory,
    GadgetId.GPU: _gpu,
    GadgetId.DRIVES: _drives,
    GadgetId.NETWORK: _network,
}
