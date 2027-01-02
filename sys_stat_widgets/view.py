"""What the gadgets show: readings turned into the numbers and words that are drawn. No Qt.

Speeds are in MB/s (1024 x 1024 bytes, as Windows counts them) for drives and in megabits per second for the network.
"""

import calendar
import math
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from sys_stat_widgets.config import GadgetId, NetworkColors
from sys_stat_widgets.events import clock
from sys_stat_widgets.model import CoreKind, Drive, History, Reading, Topology

if TYPE_CHECKING:
    from collections.abc import Callable
    from datetime import datetime

    from sys_stat_widgets.claude.view import ClaudeView
    from sys_stat_widgets.colors import Colors, Paint, Pair
    from sys_stat_widgets.events import Column
    from sys_stat_widgets.history import Trace
    from sys_stat_widgets.model import Gpu
    from sys_stat_widgets.processes import Programs
    from sys_stat_widgets.zones import ZoneTime

SECONDS = 60
MAX_DRIVES = 6
MAX_THREAD_MARKS = 64
UNKNOWN = "\N{EN DASH}"
_MB = 1024**2
_GB = 1024**3

type Series = tuple[float | None, ...]


@dataclass(frozen=True, slots=True)
class View:
    now: datetime  # local time
    topology: Topology
    history: History
    drive_letters: tuple[str, ...] = ()  # empty: the first six
    second_hand: bool = False
    trace: Trace | None = None  # goes on growing, so it is only right for the newest view
    programs: Programs | None = None  # None: the user wants no list of them
    minutes: int = 1  # how far back the graphs go, where a design can show more than one
    calendars: tuple[Column, ...] = ()  # for a design that lists the next events; empty if none is connected
    claude: ClaudeView | None = None  # while a Claude gadget is shown
    colors: Colors | None = None  # None: plain
    zones: tuple[ZoneTime, ...] = ()  # the time elsewhere, for the clock

    @property
    def reading(self) -> Reading:
        return self.history.latest or Reading(time=0)

    @property
    def drives(self) -> tuple[Drive, ...]:
        return self._drives_in(self.reading)

    def _drives_in(self, reading: Reading) -> tuple[Drive, ...]:
        if not self.drive_letters:
            return reading.drives[:MAX_DRIVES]
        found = {d.letter: d for d in reading.drives}
        return tuple(found[letter] for letter in self.drive_letters if letter in found)[:MAX_DRIVES]

    def series(self, value: Callable[[Reading], float | None]) -> Series:
        """One value per second for the last minute, ending now. ``None`` where there is none."""
        slots: list[float | None] = [None] * SECONDS
        slot = SECONDS - 1
        later: float | None = None
        for reading in reversed(self.history.readings):
            if later is not None:
                slot -= max(1, round(later - reading.time))
            if slot < 0:
                break
            slots[slot] = value(reading)
            later = reading.time
        return tuple(slots)

    def pair(self, gadget: GadgetId) -> Pair | None:
        """The colors of a gadget, or ``None`` if it is plain."""
        return self.colors.pair if self.colors and gadget in self.colors.gadgets else None

    def paint(self, gadget: GadgetId) -> Paint:
        """Of a graph from nothing to everything."""
        return self.pair(gadget) or "load"

    @property
    def directions(self) -> tuple[Paint, Paint]:
        """For graphs of what comes in and goes out."""
        pair = self.pair(GadgetId.NETWORK)
        if pair is None:
            return "in", "out"
        return (pair, pair) if self.colors.network is NetworkColors.SPEED else pair

    # These take a reading, so that they work for the latest one and for a series.

    def disk_read(self, reading: Reading) -> float | None:
        return _total(d.read for d in self._drives_in(reading))

    def disk_write(self, reading: Reading) -> float | None:
        return _total(d.write for d in self._drives_in(reading))

    def core_marks(self) -> tuple[Series, Series]:
        """Loads to draw: performance (or all) cores, then efficiency cores. Per thread, or per core on a large PC."""
        cores = self.topology.cores
        reading = self.reading
        if len(self.topology.threads) > MAX_THREAD_MARKS:
            per_core = [(load,) for load in reading.core_loads(self.topology)]
        else:
            loads = iter(reading.threads)
            per_core = [tuple(next(loads, None) for _ in core.threads) for core in cores]
        marks: tuple[list[float | None], list[float | None]] = ([], [])
        for core, core_loads in zip(cores, per_core, strict=True):
            marks[core.kind is CoreKind.EFFICIENCY].extend(core_loads)
        return tuple(marks[0]), tuple(marks[1])


def _total(speeds) -> float | None:
    known = [s for s in speeds if s is not None]
    return sum(known) / _MB if known else None


def memory_load(reading: Reading) -> float | None:
    return reading.memory.used / reading.memory.total if reading.memory else None


def gpu_load(reading: Reading) -> float | None:
    return reading.gpu.usage if reading.gpu else None


def gpu_memory_load(reading: Reading) -> float | None:
    gpu = reading.gpu
    if gpu is None or gpu.memory_used is None or not gpu.adapter.memory_total:
        return None
    return min(gpu.memory_used / gpu.adapter.memory_total, 1.0)


def download(reading: Reading) -> float | None:
    return reading.network.down * 8 / 1e6 if reading.network else None


def upload(reading: Reading) -> float | None:
    return reading.network.up * 8 / 1e6 if reading.network else None


# --- words ------------------------------------------------------------------------------------


def whole(value: float) -> int:
    """Rounded with halves going up, as people expect and the mockup does."""
    return math.floor(value + 0.5)


def percent(value: float | None) -> str:
    return UNKNOWN if value is None else f"{whole(value * 100)}%"


def number(value: float | None) -> str:
    """One decimal below 10, none above."""
    if value is None:
        return UNKNOWN
    return f"{whole(value * 10) / 10:.1f}" if 0.05 <= value < 9.95 else str(whole(value))


def gigabytes(value: float) -> str:
    return f"{value / _GB:.1f}"


def size(value: float | None) -> str:
    """Of a file, a program or a transfer."""
    if value is None:
        return UNKNOWN
    for unit, name in ((1024**4, "TB"), (_GB, "GB")):
        if value >= 999.5 * unit / 1024:
            amount = value / unit
            return f"{amount:.1f} {name}" if amount < 99.95 else f"{whole(amount)} {name}"
    return f"{whole(value / _MB)} MB"


def bit_rate(value: float) -> str:
    """The speed of a connection, as it is written on the box."""
    amount, unit = (value / 1e9, "Gbps") if value >= 999.5e6 else (value / 1e6, "Mbps")
    return f"{number(amount).removesuffix('.0')} {unit}"


def frequency(hertz: float) -> str:
    if hertz < 999.5e6:
        return f"{whole(hertz / 1e6)} MHz"
    amount = hertz / 1e9
    return f"{amount:.2f} GHz" if amount < 9.995 else f"{amount:.1f} GHz"


def duration(seconds: float) -> str:
    minutes = int(seconds // 60)
    days, hours = minutes // 1440, minutes // 60 % 24
    if days:
        return f"{days} d {hours} h"
    return f"{hours} h {minutes % 60} min" if hours else f"{minutes} min"


def week(view: View) -> str:
    """Which week it is, and how long the PC is on."""
    text = f"Week {view.now.isocalendar().week}"
    return text if view.reading.up_time is None else f"{text}, PC on for {duration(view.reading.up_time)}"


def other_day(zone: ZoneTime, now: datetime) -> str:
    """The weekday in another time zone, if it is not the same day there as here."""
    return "" if zone.at.date() == now.date() else calendar.day_abbr[zone.at.weekday()]


def short_gpu_name(name: str) -> str:
    """``RTX 4070 Ti`` for ``NVIDIA GeForce RTX 4070 Ti``."""
    name = " ".join(re.sub(r"\((R|TM|C)\)", "", name, flags=re.IGNORECASE).split())
    return re.sub(r"^(NVIDIA GeForce|NVIDIA|AMD|Intel) (?=\S)", "", name)


def adapter_name(reading: Reading) -> str:
    """What the PC is connected with. Never the name of a network."""
    adapters = reading.network.adapters if reading.network else None
    if adapters is None:
        return ""
    if len(adapters) == 1:
        return adapters[0] if adapters[0] != "Other" else "1 adapter"
    return f"{len(adapters)} adapters" if adapters else "Not connected"


def core_summary(topology: Topology) -> str:
    counts = [(len(group), group[0][1][0]) for group in core_groups(topology)]
    if len(counts) == 1:
        return f"{counts[0][0]} core{'s' if counts[0][0] > 1 else ''}"
    words = {"P": "performance", "E": "efficiency"}
    return f"{', '.join(f'{n} {words[kind]}' for n, kind in counts)} cores" if counts else ""


@dataclass(frozen=True, slots=True)
class Details:
    """What the flyout says about a gadget that has no graphs."""

    title: str
    text: str = ""  # one or more lines
    table: tuple[tuple[str, ...], ...] = ()  # the first row holds the headings


def details(gadget: GadgetId, view: View) -> Details:
    """For the gadgets without graphs or months in their flyout."""
    reading = view.reading
    match gadget:
        case GadgetId.CLOCK:
            now = view.now
            day = f"{calendar.day_name[now.weekday()]}, {calendar.month_name[now.month]} {now.day}"
            rows = tuple((z.name, f"{other_day(z, now)} {clock(z.at)}".lstrip()) for z in view.zones)
            return Details(clock(now), f"{day}\n{week(view)}", (("Time zone", "Time"), *rows) if rows else ())
        case GadgetId.MEMORY:
            m = reading.memory
            text = f"{gigabytes(m.used)} GB used, {gigabytes(m.total - m.used)} GB free" if m else UNKNOWN
            rows = ()
            if m and gives_memory(reading, "free"):
                cached = None if m.free is None else m.total - m.used - m.free
                rows += (("Free, used as a cache", size(cached)), ("Free and empty", size(m.free)))
            if m and gives_memory(reading, "committed"):
                known = m.committed is not None and m.commit_limit is not None
                rows += (("Committed", f"{size(m.committed)} of {size(m.commit_limit)}" if known else UNKNOWN),)
            return Details(f"Memory {percent(memory_load(reading))}", text, (("", "Size"), *rows) if rows else ())
        case GadgetId.DRIVES:
            busy = any(d.busy is not None for d in view.drives)
            rows = tuple(
                (
                    d.letter,
                    f"{whole(d.free / _GB)} GB",
                    percent(1 - d.free / d.total),
                    number(None if d.read is None else d.read / _MB),
                    number(None if d.write is None else d.write / _MB),
                    *((percent(d.busy),) if busy else ()),
                )
                for d in view.drives
            )
            headings = ("", "Free", "Used", "Read MB/s", "Write MB/s", *(("Busy",) if busy else ()))
            return Details("Drives", table=(headings, *rows))
    raise ValueError(gadget)


def video_memory(reading: Reading) -> tuple[str, str]:
    """What the graph of a GPU's memory is called, and how much is used."""
    gpu = reading.gpu
    label = "Video and shared memory" if gpu is not None and gpu.adapter.shares_memory else "Video memory"
    if gpu is None or gpu.memory_used is None:
        return label, UNKNOWN
    if not gpu.adapter.memory_total:
        return label, f"{gigabytes(gpu.memory_used)} GB"
    return label, f"{gigabytes(gpu.memory_used)} of {gigabytes(gpu.adapter.memory_total).removesuffix('.0')} GB"


def gives_memory(reading: Reading, figure: str) -> bool:
    """Whether this PC gives a figure of the memory, by its name in ``Memory``, though it can be unknown now."""
    m = reading.memory
    return figure in reading.memory_gives or (m is not None and getattr(m, figure) is not None)


def memory_words(reading: Reading) -> dict[str, str]:
    """Figures of the memory, by name: only those this PC gives, with a dash for what is not known now. All of them are
    dashes while nothing was ever known.
    """
    m = reading.memory
    named = (
        ("Cached", "free", lambda free: size(max(m.total - m.used - free, 0))),
        ("Committed", "committed", size),
        ("Paging", "paging", lambda speed: f"{number(speed / _MB)} MB/s"),
        ("Waiting to be saved", "modified", size),
        ("Windows kernel", "kernel", size),
    )
    if m is None and not reading.memory_gives:
        return {name: UNKNOWN for name, _, _ in named}
    values = {figure: None if m is None else getattr(m, figure) for _, figure, _ in named}
    return {
        name: UNKNOWN if values[figure] is None else words(values[figure])
        for name, figure, words in named
        if gives_memory(reading, figure)
    }


def gpu_words(gpu: Gpu | None) -> dict[str, str]:
    """What a card says about itself, by name: only what it gives, and a dash for what is not known now."""
    figures = gpu.figures if gpu else None
    if figures is None:
        return {}

    def fan(turns: float) -> str:
        return f"{whole(turns)} rpm" if turns else "Off"

    named = (
        ("Temperature", figures.temperature, lambda v: f"{whole(v)} \N{DEGREE SIGN}C"),
        ("Fan", figures.fan, fan),
        ("Clock", figures.clock, frequency),
        ("Memory clock", figures.memory_clock, frequency),
        ("Power", figures.power, percent),
    )
    return {name: UNKNOWN if math.isnan(v) else words(v) for name, v, words in named if v is not None}


def most_figures(reading: Reading, count: Callable[[Gpu], int]) -> int:
    """The most figures that any card of this PC has given: room for those keeps a gadget's size when another card is
    shown.
    """
    return max((count(g) for g in (reading.gpu, *reading.gpus) if g is not None), default=0)


def engine_loads(gpu: Gpu | None) -> list[tuple[str, float | None]]:
    """The four kinds of work to show. Some cards have one engine for both directions of video."""
    loads = dict(gpu.engines) if gpu is not None and gpu.usage is not None else None
    video = ("Video",) if loads and "Video" in loads else ("Decode", "Encode")
    return [(name, None if loads is None else loads.get(name, 0.0)) for name in ("3D", "Copy", *video)]


def core_groups(topology: Topology) -> list[list[tuple[int, str]]]:
    """Cores of one kind together, each with its place in the topology and its name."""
    groups: dict[str, list[tuple[int, str]]] = {}
    labels = {CoreKind.PERFORMANCE: "P", CoreKind.EFFICIENCY: "E", CoreKind.UNIFORM: "Core "}
    for i, core in enumerate(topology.cores):
        group = groups.setdefault(labels[core.kind], [])
        group.append((i, f"{labels[core.kind]}{len(group) + 1}"))
    return list(groups.values())
