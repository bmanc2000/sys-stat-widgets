"""What the sensors report. Plain values, no Windows and no Qt.

Loads are fractions from 0 to 1, sizes are bytes and speeds are bytes per second. ``None`` means the value is not
known right now and is shown as a dash; it is never replaced by an older value.
"""

from dataclasses import dataclass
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
class Topology:
    cores: tuple[Core, ...] = ()  # performance cores first
    gpus: tuple[GpuAdapter, ...] = ()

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


@dataclass(frozen=True, slots=True)
class Gpu:
    adapter: GpuAdapter
    usage: float | None
    memory_used: int | None
    engines: tuple[tuple[str, float], ...] = ()  # load of the busiest engine of each kind, such as "3D"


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
