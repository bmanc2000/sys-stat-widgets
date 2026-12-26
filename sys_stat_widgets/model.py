"""What the sensors report. Plain values, no Windows and no Qt.

Loads are fractions from 0 to 1, sizes are bytes and speeds are bytes per second. ``None`` means the value is not
known right now and is shown as a dash; it is never replaced by an older value.
"""

import math
from dataclasses import dataclass, fields, replace
from enum import StrEnum

type ThreadKey = tuple[int, int]  # processor group, number within the group


class CoreKind(StrEnum):
    UNIFORM = "uniform"  # every core in this PC is alike
    PERFORMANCE = "performance"
    EFFICIENCY = "efficiency"


@dataclass(frozen=True, slots=True)
class Core:
    kind: CoreKind
    threads: tuple[ThreadKey, ...]


@dataclass(frozen=True, slots=True)
class GpuAdapter:
    luid: int  # identifies the adapter until the next restart
    name: str
    memory_total: int | None
    shares_memory: bool = False  # uses main memory, which is then part of its total and of what it uses
    software: bool = False  # Windows' own renderer, never shown


@dataclass(frozen=True, slots=True)
class MemoryModules:
    """What the memory is made of, as far as the PC's firmware says."""

    kind: str = ""  # such as "DDR5"
    speed: int | None = None  # that it runs at, in millions of transfers per second


@dataclass(frozen=True, slots=True)
class Topology:
    cores: tuple[Core, ...] = ()  # performance cores first
    gpus: tuple[GpuAdapter, ...] = ()
    modules: MemoryModules = MemoryModules()

    @property
    def threads(self) -> tuple[ThreadKey, ...]:
        """Every thread, core by core. ``Reading.threads`` has the same order."""
        return tuple(t for core in self.cores for t in core.threads)

    @property
    def hybrid(self) -> bool:
        return any(core.kind is not CoreKind.UNIFORM for core in self.cores)


@dataclass(frozen=True, slots=True)
class Memory:
    used: int
    total: int
    free: int | None = None  # holds nothing at all; the rest of what is not used is a cache
    committed: int | None = None  # promised to programs, in main memory or the page file
    commit_limit: int | None = None
    modified: int | None = None  # taken out of use, but still to be written to a drive
    paging: float | None = None  # to and from the drives, bytes per second
    kernel: int | None = None  # what Windows' own core and the drivers use


@dataclass(frozen=True, slots=True)
class GpuFigures:
    """What a card says about itself. ``None``: this card, or its driver, does not give that figure. NaN: it does, but
    its value is not known now, as while the card may be asleep.
    """

    temperature: float | None = None  # degrees Celsius
    hottest: float | None = None  # at which it would come to harm
    clock: float | None = None  # Hz
    memory_clock: float | None = None
    power: float | None = None  # part of the most it may use
    fan: float | None = None  # turns per minute; 0: it stands still

    def after(self, before: GpuFigures | None) -> GpuFigures:
        """With NaN for what was given ``before`` and is missing now, so that a figure does not come and go."""
        if before is None:
            return self
        names = [f.name for f in fields(self)]
        gone = [n for n in names if getattr(self, n) is None and getattr(before, n) is not None]
        return replace(self, **dict.fromkeys(gone, math.nan)) if gone else self


@dataclass(frozen=True, slots=True)
class Gpu:
    adapter: GpuAdapter
    usage: float | None
    memory_used: int | None
    engines: tuple[tuple[str, float], ...] = ()  # load of the busiest engine of each kind, such as "3D"
    shared: float | None = None  # bytes of main memory it uses besides its own; None and NaN as in ``GpuFigures``
    figures: GpuFigures | None = None  # ``None``: never asked, as nobody looks or it may be asleep

    def unknown(self) -> Gpu:
        """The same card without any value, but still saying which it gives."""
        return Gpu(
            self.adapter,
            usage=None,
            memory_used=None,
            shared=None if self.shared is None else math.nan,
            figures=None if self.figures is None else GpuFigures().after(self.figures),
        )


@dataclass(frozen=True, slots=True)
class Drive:
    letter: str
    total: int
    free: int
    read: float | None
    write: float | None
    busy: float | None = None  # part of the time


@dataclass(frozen=True, slots=True)
class Network:
    down: float
    up: float
    adapters: tuple[str, ...] | None = None  # the kind of each, such as "Ethernet"
    link: int | None = None  # bits per second, if there is one adapter
    peak: tuple[float, float] | None = None  # down and up, since sys-stat-widgets started
    total: tuple[int, int] | None = None  # bytes down and up, since sys-stat-widgets started


@dataclass(frozen=True, slots=True)
class Reading:
    time: float  # seconds on a clock that only moves forward
    cpu: float | None = None
    threads: tuple[float | None, ...] = ()
    memory: Memory | None = None
    gpu: Gpu | None = None  # the one to show
    gpus: tuple[Gpu, ...] = ()
    drives: tuple[Drive, ...] = ()
    network: Network | None = None
    clock: float | None = None  # of the processor, in Hz, averaged over its cores
    processes: int | None = None
    up_time: float | None = None  # seconds since Windows started
    memory_gives: frozenset[str] = frozenset()  # fields of ``Memory`` this PC has given, also if not in this sample

    def core_loads(self, topology: Topology) -> tuple[float | None, ...]:
        """Load of each core: the average of its threads."""
        loads = iter(self.threads)
        return tuple(mean(next(loads, None) for _ in core.threads) for core in topology.cores)


@dataclass(frozen=True, slots=True)
class History:
    """The readings of the last minute, oldest first."""

    readings: tuple[Reading, ...] = ()
    seconds: float = 60

    def add(self, reading: Reading) -> History:
        kept = tuple(r for r in self.readings if 0 <= reading.time - r.time < self.seconds)
        return History((*kept, reading), self.seconds)

    @property
    def latest(self) -> Reading | None:
        return self.readings[-1] if self.readings else None


def mean(values) -> float | None:
    known = [v for v in values if v is not None]
    return sum(known) / len(known) if known else None
