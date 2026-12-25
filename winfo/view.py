"""What the gadgets show: readings turned into the numbers and words that are drawn. No Qt.

Speeds are in MB/s (1024 x 1024 bytes, as Windows counts them) for drives and in megabits per second for the network.
"""

import calendar
import math
from dataclasses import dataclass
from typing import TYPE_CHECKING

from winfo.config import GadgetId
from winfo.model import CoreKind, Drive, History, Reading, Topology

if TYPE_CHECKING:
    from collections.abc import Callable
    from datetime import datetime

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


@dataclass(frozen=True, slots=True)
class Details:
    """What the flyout says about a gadget."""

    title: str
    text: str = ""
    table: tuple[tuple[str, ...], ...] = ()  # the first row holds the headings
    columns: tuple[tuple[tuple[str, str], ...], ...] = ()  # columns of (label, value)


def details(gadget: GadgetId, view: View) -> Details:
    """For every gadget but the calendar, whose flyout is a month."""
    reading = view.reading
    match gadget:
        case GadgetId.CLOCK:
            now = view.now
            time = f"{now.hour % 12 or 12}:{now.minute:02} {'AM' if now.hour < 12 else 'PM'}"
            day = f"{calendar.day_name[now.weekday()]}, {calendar.month_name[now.month]} {now.day}"
            return Details(time, day)
        case GadgetId.CPU:
            return Details(f"CPU {percent(reading.cpu)}", columns=_core_columns(view))
        case GadgetId.MEMORY:
            m = reading.memory
            text = f"{gigabytes(m.used)} GB used, {gigabytes(m.total - m.used)} GB free" if m else UNKNOWN
            return Details(f"Memory {percent(memory_load(reading))}", text)
        case GadgetId.GPU:
            return Details(f"GPU {percent(gpu_load(reading))}", _video_memory(reading))
        case GadgetId.DRIVES:
            rows = tuple(
                (
                    d.letter,
                    f"{whole(d.free / _GB)} GB",
                    percent(1 - d.free / d.total),
                    number(None if d.read is None else d.read / _MB),
                    number(None if d.write is None else d.write / _MB),
                )
                for d in view.drives
            )
            return Details("Drives", table=(("", "Free", "Used", "Read MB/s", "Write MB/s"), *rows))
        case GadgetId.NETWORK:
            rows = tuple(
                (
                    label,
                    number(speed(reading)),
                    number(max((v for v in view.series(speed) if v is not None), default=None)),
                )
                for label, speed in (("Download", download), ("Upload", upload))
            )
            return Details("Network, last minute", table=(("Mbps", "Now", "Peak"), *rows))
    raise ValueError(gadget)


def _video_memory(reading: Reading) -> str:
    gpu = reading.gpu
    if gpu is None or gpu.memory_used is None:
        return UNKNOWN
    kind = "video and shared memory" if gpu.adapter.shares_memory else "video memory"
    if not gpu.adapter.memory_total:
        return f"{gigabytes(gpu.memory_used)} GB {kind}"
    return f"{gigabytes(gpu.memory_used)} of {gigabytes(gpu.adapter.memory_total).removesuffix('.0')} GB {kind}"


def _core_columns(view: View) -> tuple[tuple[tuple[str, str], ...], ...]:
    """Cores in columns of 8, or more on a large PC. Performance and efficiency cores never share a column."""
    groups: dict[str, list[tuple[str, str]]] = {}
    labels = {CoreKind.PERFORMANCE: "P", CoreKind.EFFICIENCY: "E", CoreKind.UNIFORM: "Core "}
    for core, load in zip(view.topology.cores, view.reading.core_loads(view.topology), strict=True):
        group = groups.setdefault(labels[core.kind], [])
        group.append((f"{labels[core.kind]}{len(group) + 1}", percent(load)))
    count = len(view.topology.cores)
    rows = 8 if count <= 40 else 16 if count <= 96 else 32
    return tuple(tuple(group[i : i + rows]) for group in groups.values() for i in range(0, len(group), rows))
