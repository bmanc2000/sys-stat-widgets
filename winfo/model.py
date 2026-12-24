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


@dataclass(frozen=True, slots=True)
class Gpu:
    adapter: GpuAdapter
    usage: float | None
    memory_used: int | None


@dataclass(frozen=True, slots=True)
class Drive:
    letter: str
    total: int
    free: int
    read: float | None
    write: float | None


@dataclass(frozen=True, slots=True)
class Network:
    down: float
    up: float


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
