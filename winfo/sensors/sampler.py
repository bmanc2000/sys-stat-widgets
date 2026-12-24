"""One sample of every reading. Turns raw counter values into a ``Reading``; asks Windows only through a ``Source``."""

import logging
import re
import time
from collections import defaultdict
from typing import TYPE_CHECKING

from winfo.model import Drive, Gpu, Network, Reading, ThreadKey, Topology, mean
from winfo.sensors.topology import make_luid

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from winfo.model import GpuAdapter
    from winfo.sensors.source import Source, Values
    from winfo.sensors.topology import NetworkAdapter

log = logging.getLogger(__name__)

DRIVE_SPACE_S = 30
NETWORK_ADAPTERS_S = 5
# After a longer pause (strip hidden, PC asleep) a rate would be the average over the pause, not the current speed.
MAX_GAP_S = 5
_BUSIEST_SMOOTHING = 0.8  # so that a short burst does not switch the gadget to another graphics card

_THREAD = re.compile(r"(\d+),(\d+)")  # leaves out "_Total" and "0,_Total"
_LUID = re.compile(r"luid_0x([0-9a-f]+)_0x([0-9a-f]+)", re.IGNORECASE)


class Sampler:
    """Call ``sample`` about once a second. The first one has no rates yet: they need two."""

    def __init__(self, source: Source, clock: Callable[[], float] = time.monotonic) -> None:
        self.pinned_gpu = ""  # adapter name; empty shows the busiest
        self.pinned_network = ""  # adapter name; empty adds up all connected physical adapters
        self._source = source
        self._clock = clock
        self._last: float | None = None
        self._cores = source.cores()
        self._topology = Topology(self._cores, source.gpus())
        self._gpu_luids: frozenset[int] | None = None
        self._gpu_activity: dict[int, float] = {}
        self._letters: tuple[str, ...] = ()
        self._space: dict[str, tuple[int, int]] = {}
        self._space_due = 0.0
        self._adapters: tuple[NetworkAdapter, ...] = ()
        self._adapters_due = 0.0

    @property
    def topology(self) -> Topology:
        """Changes when a graphics card is added, removed or restarted."""
        return self._topology

    @property
    def network_adapters(self) -> tuple[NetworkAdapter, ...]:
        return self._adapters

    def sample(self) -> Reading:
        now = self._clock()
        counters = self._source.counters()
        rates = self._last is not None and 0 < now - self._last <= MAX_GAP_S
        self._last = now

        threads = _thread_loads(counters.cpu if rates else None, self._topology.threads)
        gpus = self._gpus(counters.gpu_engines if rates else None, counters.gpu_memory)
        return Reading(
            time=now,
            cpu=mean(threads),
            threads=threads,
            memory=self._source.memory(),
            gpu=self._shown_gpu(gpus),
            gpus=gpus,
            drives=self._drives(now, counters.disk_read if rates else None, counters.disk_write if rates else None),
            network=self._network(now, counters.net_received if rates else None, counters.net_sent if rates else None),
        )

    def close(self) -> None:
        self._source.close()

    def _gpus(self, engines: Values | None, memory: Values | None) -> tuple[Gpu, ...]:
        used = _by_luid(memory)
        if memory is not None and used.keys() != self._gpu_luids:
            if self._gpu_luids is not None:
                self._topology = Topology(self._cores, self._source.gpus())
            self._gpu_luids = frozenset(used)
        usage = _gpu_usage(engines)

        def gpu(adapter: GpuAdapter) -> Gpu:
            memory_used = used.get(adapter.luid)
            return Gpu(
                adapter,
                usage=None if usage is None else usage.get(adapter.luid, 0.0),
                memory_used=None if memory_used is None else int(memory_used),
            )

        return tuple(gpu(a) for a in self._topology.gpus)

    def _shown_gpu(self, gpus: tuple[Gpu, ...]) -> Gpu | None:
        self._gpu_activity = {
            g.adapter.luid: _BUSIEST_SMOOTHING * self._gpu_activity.get(g.adapter.luid, 0.0)
            + (1 - _BUSIEST_SMOOTHING) * (g.usage or 0.0)
            for g in gpus
        }
        candidates = [g for g in gpus if g.adapter.name == self.pinned_gpu] or gpus
        return max(
            candidates,
            key=lambda g: (round(self._gpu_activity[g.adapter.luid], 2), g.adapter.memory_total or 0),
            default=None,
        )

    def _drives(self, now: float, read: Values | None, write: Values | None) -> tuple[Drive, ...]:
        letters = self._source.drive_letters()
        if letters != self._letters or now >= self._space_due:
            space = {letter: self._source.drive_space(letter) for letter in letters}
            self._space = {letter: s for letter, s in space.items() if s is not None}
            self._letters = letters
            self._space_due = now + DRIVE_SPACE_S
        return tuple(
            Drive(letter, total, free, _rate(read, f"{letter}:"), _rate(write, f"{letter}:"))
            for letter, (total, free) in self._space.items()
        )

    def _network(self, now: float, received: Values | None, sent: Values | None) -> Network | None:
        if now >= self._adapters_due:
            self._adapters = self._source.network_adapters()
            self._adapters_due = now + NETWORK_ADAPTERS_S
        if self.pinned_network:
            names = [a.name for a in self._adapters if a.name == self.pinned_network]
        else:
            names = [a.name for a in self._adapters if a.connected]
        if received is None or sent is None or not self._adapters or (self.pinned_network and not names):
            return None
        down, up = _adapter_total(received, names), _adapter_total(sent, names)
        return None if down is None or up is None else Network(down, up)


def _thread_loads(cpu: Values | None, threads: tuple[ThreadKey, ...]) -> tuple[float | None, ...]:
    found: dict[ThreadKey, float | None] = {}
    for name, value in (cpu or {}).items():
        if match := _THREAD.fullmatch(name):
            found[int(match[1]), int(match[2])] = value
    if all(value is None for value in found.values()):
        return (None,) * len(threads)
    if found.keys() != set(threads) and len(found) == len(threads):
        # The first number may be a memory node rather than a processor group on some PCs. Both count upwards.
        found = dict(zip(sorted(threads), (found[key] for key in sorted(found)), strict=True))

    def load(key: ThreadKey) -> float | None:
        if key not in found:
            return None
        # Windows books idle time late, which can make an idle thread's load negative. PDH calls that invalid.
        return _fraction((found[key] or 0.0) / 100)

    return tuple(load(key) for key in threads)


def _gpu_usage(engines: Values | None) -> dict[int, float] | None:
    """The busiest engine of each adapter. An engine's use is the sum over all processes using it."""
    if engines is None:
        return None
    totals: defaultdict[str, float] = defaultdict(float)
    for name, value in engines.items():
        if value:
            totals[name[name.find("luid_") : name.rfind("_engtype")]] += value
    usage: dict[int, float] = {}
    for engine, value in totals.items():
        if (luid := _luid(engine)) is not None:
            usage[luid] = max(usage.get(luid, 0.0), _fraction(value / 100))
    return usage


def _by_luid(values: Values | None) -> dict[int, float]:
    result: dict[int, float] = {}
    for name, value in (values or {}).items():
        if (luid := _luid(name)) is not None:
            result[luid] = result.get(luid, 0.0) + (value or 0.0)
    return result


def _luid(name: str) -> int | None:
    match = _LUID.search(name)
    return make_luid(int(match[1], 16), int(match[2], 16)) if match else None


def _adapter_total(values: Values, names: Iterable[str]) -> float | None:
    """Sum over the named adapters, or ``None`` if there are some but none has a value."""
    names = list(names)
    known = {_plain(name): value for name, value in values.items()}
    rates = [v for name in names if (v := known.get(_plain(name))) is not None]
    return None if names and not rates else sum(rates, 0.0)


def _plain(name: str) -> str:
    """Counters show an adapter's name with some characters replaced, such as ``Intel[R]`` for ``Intel(R)``."""
    return re.sub(r"\W", "_", name).casefold()


def _rate(values: Values | None, name: str) -> float | None:
    value = (values or {}).get(name)
    return None if value is None else max(0.0, value)


def _fraction(value: float) -> float:
    return min(max(value, 0.0), 1.0)
