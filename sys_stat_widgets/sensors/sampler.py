"""One sample of every reading. Turns raw counter values into a ``Reading``; asks Windows only through a ``Source``."""

import logging
import math
import re
import time
from collections import defaultdict
from dataclasses import replace
from typing import TYPE_CHECKING

from sys_stat_widgets.model import Drive, Gpu, GpuFigures, Network, Reading, ThreadKey, Topology, mean
from sys_stat_widgets.sensors.source import Counters
from sys_stat_widgets.sensors.topology import make_luid

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from sys_stat_widgets.model import GpuAdapter, Memory
    from sys_stat_widgets.sensors.source import Source, Values
    from sys_stat_widgets.sensors.topology import NetworkAdapter

log = logging.getLogger(__name__)

DRIVE_SPACE_S = 30
REMOVABLE_SPACE_S = 5  # a card can be changed without its drive letter changing
GPU_RETRY_S = (5, 300)  # first and longest wait before listing the graphics cards again for one that is not listed
NETWORK_ADAPTERS_S = 5
# After a longer pause (strip hidden, PC asleep) a rate would be the average over the pause, not the current speed.
MAX_GAP_S = 5
GPU_FIGURES_S = 1.9  # every other sample: they change slowly, and Windows wants no more than one question a second
IN_USE_S = 10  # how long after its last work a graphics card that can sleep is still asked
_PAGING_TRIES = 2  # samples with speeds after which it is clear that Windows does not count paging
_MEMORY_FIGURES = ("free", "committed", "modified", "paging", "kernel")
_BUSIEST_SMOOTHING = 0.8  # so that a short burst does not switch the gadget to another graphics card

_ENGINES = (("Decode", "Decode"), ("Encode", "Encode"), ("Codec", "Video"), ("3D", "3D"), ("Copy", "Copy"))
# (part of the name, shown as)

_THREAD = re.compile(r"(\d+),(\d+)")  # leaves out "_Total" and "0,_Total"
_LUID = re.compile(r"luid_0x([0-9a-f]+)_0x([0-9a-f]+)", re.IGNORECASE)


class Sampler:
    """Call ``sample`` about once a second. The first one has no rates yet: they need two."""

    def __init__(self, source: Source, clock: Callable[[], float] = time.monotonic) -> None:
        self.pinned_gpu = ""  # adapter name; empty shows the busiest
        self.pinned_network = ""  # adapter name; empty adds up all connected physical adapters
        self.gpu_figures = False  # whether somebody looks at the temperature and so on
        self._source = source
        self._clock = clock
        self._last: float | None = None
        self._failing: set[str] = set()  # readings whose failure is in the log already
        self._cores = source.cores()
        self._modules = source.memory_modules()
        self._figures: dict[int, GpuFigures] = {}  # of each graphics card, as last told
        self._figures_due: dict[int, float] = {}
        self._gpu_used: dict[int, float] = {}  # when it last did something
        self._shares: set[int] = set()  # cards for which Windows counts the main memory they use
        self._memory_gives: frozenset[str] = frozenset()  # figures of the memory that were known at least once
        self._paging_tries = 0
        self._codecs: set[int] = set()  # cards with one engine for both directions of video
        self._gpu_luids: frozenset[int] | None = None  # those with counters
        self._gpu_retry_s = GPU_RETRY_S[0]
        self._gpus_due = 0.0
        self._list_gpus()
        self._gpu_activity: dict[int, float] = {}
        self._letters: tuple[str, ...] = ()
        self._space: dict[str, tuple[int, int]] = {}
        self._space_due = 0.0
        self._removable_due = 0.0
        self._adapters: tuple[NetworkAdapter, ...] = ()
        self._adapters_due = 0.0
        self._traffic = _Traffic()

    @property
    def topology(self) -> Topology:
        """Changes when a graphics card is added, removed or restarted."""
        return self._topology

    @property
    def network_adapters(self) -> tuple[NetworkAdapter, ...]:
        return self._adapters

    def sample(self) -> Reading:
        now = self._clock()
        collected = self._try("counters", self._source.counters, None)
        counters = collected or Counters()
        rates = self._last is not None and 0 < now - self._last <= MAX_GAP_S
        if collected is not None:
            self._last = now

        # One reading that fails must not take the others with it, nor its gadget: see the last parameter of each.
        known = self._topology.threads
        threads = self._try(
            "processors", lambda: _thread_loads(counters.cpu if rates else None, known), (None,) * len(known)
        )
        gpus = self._try(
            "graphics cards",
            lambda: self._gpus(now, counters.gpu_engines if rates else None, counters),
            tuple(Gpu(a, None, None, shared=self._shared(a, None)) for a in self._topology.gpus),
        )
        read, write = (counters.disk_read, counters.disk_write) if rates else (None, None)
        received, sent = (counters.net_received, counters.net_sent) if rates else (None, None)
        system = self._try("system", self._source.system, None)
        memory = self._try("memory", self._source.memory, None)
        if memory is not None:
            free, modified = _single(counters.memory_free), _single(counters.memory_modified)
            pages = _single(counters.memory_pages) if rates else None
            memory = replace(
                memory,
                # The two are read one after the other, so that one can be slightly ahead.
                free=None if free is None else min(int(free), memory.total - memory.used),
                committed=system.committed if system else None,
                commit_limit=system.commit_limit if system else None,
                modified=None if modified is None else int(modified),
                paging=max(pages, 0.0) * system.page_size if system and pages is not None else None,
                kernel=system.kernel if system else None,
            )
        mhz = _single(counters.cpu_mhz) if rates else None
        reading = Reading(
            time=now,
            cpu=mean(threads),
            threads=threads,
            memory=memory,
            gpu=self._shown_gpu(gpus),
            gpus=gpus,
            drives=self._try(
                "drives",
                lambda: self._drives(now, read, write, counters.disk_idle if rates else None),
                tuple(Drive(letter, *space, None, None) for letter, space in self._space.items()),
            ),
            network=self._try("network", lambda: self._network(now, received, sent), None),
            clock=mhz * 1e6 if mhz else None,
            processes=system.processes if system else None,
            up_time=system.up_time if system else None,
            memory_gives=self._given(memory, rates and collected is not None),
        )
        return self.with_gpu_figures(reading) if self.gpu_figures else reading

    def with_gpu_figures(self, reading: Reading) -> Reading:
        """With what the shown graphics card says about itself, and which figures the others have given."""
        if reading.gpu is None:
            return reading
        shown = replace(reading.gpu, figures=self._figures_of(reading.time, reading.gpu))

        def known(gpu: Gpu) -> Gpu:
            if gpu.adapter.luid == shown.adapter.luid:
                return shown
            before = self._figures.get(gpu.adapter.luid)
            return gpu if before is None else replace(gpu, figures=GpuFigures().after(before))

        return replace(reading, gpu=shown, gpus=tuple(known(g) for g in reading.gpus))

    def _given(self, memory: Memory | None, speeds: bool) -> frozenset[str]:
        """Which figures of the memory there are on this PC, whether or not they are known in this sample."""
        if memory is not None:
            self._memory_gives |= {name for name in _MEMORY_FIGURES if getattr(memory, name) is not None}
        self._paging_tries += speeds
        # A speed takes two samples. Until then it is expected if Windows counts its like.
        expected = self._paging_tries < _PAGING_TRIES and "modified" in self._memory_gives
        return self._memory_gives | {"paging"} if expected else self._memory_gives

    def _try[T](self, name: str, read: Callable[[], T], otherwise: T) -> T:
        try:
            result = read()
        except Exception:
            if name not in self._failing:
                log.exception("Reading the %s failed", name)
            self._failing.add(name)
            return otherwise
        self._failing.discard(name)
        return result

    def close(self) -> None:
        self._source.close()

    def _list_gpus(self) -> None:
        listed = self._source.gpus()
        self._listed_gpus = {g.luid for g in listed}
        self._topology = Topology(self._cores, tuple(g for g in listed if not g.software), self._modules)
        self._shares &= self._listed_gpus
        for kept in (self._figures, self._figures_due, self._gpu_used):
            for luid in kept.keys() - self._listed_gpus:
                del kept[luid]

    def _check_gpu_list(self, now: float, luids: frozenset[int]) -> None:
        """List the graphics cards again after a change, and for as long as a counter belongs to an unlisted one.

        Windows can list a card later than it counts it, such as during a driver update or at login.
        """
        changed = luids != (self._listed_gpus if self._gpu_luids is None else self._gpu_luids)
        self._gpu_luids = luids
        if changed:
            self._gpu_retry_s = GPU_RETRY_S[0]
        elif luids <= self._listed_gpus or now < self._gpus_due:
            return
        else:
            self._gpu_retry_s = min(self._gpu_retry_s * 2, GPU_RETRY_S[1])
        self._gpus_due = now + self._gpu_retry_s
        self._list_gpus()

    def _gpus(self, now: float, engines: Values | None, counters: Counters) -> tuple[Gpu, ...]:
        dedicated, shared = _by_luid(counters.gpu_memory), _by_luid(counters.gpu_shared)
        if counters.gpu_memory is not None:
            self._check_gpu_list(now, frozenset(dedicated))
        usage, kinds = _gpu_usage(engines), _engine_loads(engines)

        for luid, loads in (kinds or {}).items():
            if "Video" in loads:
                self._codecs.add(luid)
        for luid, load in (usage or {}).items():
            if load > 0:
                self._gpu_used[luid] = now

        def gpu(adapter: GpuAdapter) -> Gpu:
            memory_used = dedicated.get(adapter.luid)
            in_main_memory = shared.get(adapter.luid)
            if adapter.shares_memory and memory_used is not None:
                memory_used = None if in_main_memory is None else memory_used + in_main_memory
            # Only engines at work have a counter. This one is kept, as it decides which engines are shown.
            codec = {"Video": 0.0} if adapter.luid in self._codecs else {}
            return Gpu(
                adapter,
                usage=None if usage is None else usage.get(adapter.luid, 0.0),
                memory_used=None if memory_used is None else int(memory_used),
                engines=() if kinds is None else tuple((codec | kinds.get(adapter.luid, {})).items()),
                shared=self._shared(adapter, in_main_memory),
            )

        return tuple(gpu(a) for a in self._topology.gpus)

    def _shared(self, adapter: GpuAdapter, in_main_memory: float | None) -> float | None:
        """What a card with memory of its own uses of the main memory. NaN if only this sample lacks it."""
        if adapter.shares_memory:
            return None
        if in_main_memory is None:
            return math.nan if adapter.luid in self._shares else None
        self._shares.add(adapter.luid)
        return int(in_main_memory)

    def _shown_gpu(self, gpus: tuple[Gpu, ...]) -> Gpu | None:
        self._gpu_activity = {
            g.adapter.luid: _BUSIEST_SMOOTHING * self._gpu_activity.get(g.adapter.luid, 0.0)
            + (1 - _BUSIEST_SMOOTHING) * (g.usage or 0.0)
            for g in gpus
        }
        candidates = [g for g in gpus if g.adapter.name == self.pinned_gpu] or gpus
        return max(
            candidates,
            key=lambda g: (
                round(self._gpu_activity[g.adapter.luid], 2),
                not g.adapter.shares_memory,
                g.adapter.memory_total or 0,
            ),
            default=None,
        )

    def _figures_of(self, now: float, gpu: Gpu) -> GpuFigures | None:
        """What the shown card says about itself. ``None`` if it could not be asked yet.

        In a laptop with two graphics cards, Windows turns the faster one off while nothing uses it. Asking it for its
        temperature could wake it or keep it awake, and it is not documented that it does not. So such a card is only
        asked while it works and shortly after. The counters, which say whether it does, are kept by Windows itself.
        Which card is the faster one is not always known, so this goes for any with memory of its own beside another.
        """
        luid = gpu.adapter.luid
        before = self._figures.get(luid)
        can_sleep = not gpu.adapter.shares_memory and len(self._topology.gpus) > 1
        if can_sleep and not 0 <= now - self._gpu_used.get(luid, -math.inf) <= IN_USE_S:
            self._figures_due.pop(luid, None)
            if before is None:
                return None
            figures = GpuFigures()
        elif before is not None and now < self._figures_due.get(luid, now):
            return before
        else:
            self._figures_due[luid] = now + GPU_FIGURES_S
            figures = self._try("graphics card's figures", lambda: self._source.gpu_figures(luid), GpuFigures())
        self._figures[luid] = figures.after(before)
        return self._figures[luid]

    def _drives(self, now: float, read: Values | None, write: Values | None, idle: Values | None) -> tuple[Drive, ...]:
        letters = self._source.drive_letters()
        everything = letters != self._letters or now >= self._space_due
        if everything or now >= self._removable_due:
            space = {
                letter: self._source.drive_space(letter)
                if everything or self._source.removable(letter)
                else self._space.get(letter)
                for letter in letters
            }
            self._space = {letter: s for letter, s in space.items() if s is not None}
            self._letters = letters
            self._removable_due = now + REMOVABLE_SPACE_S
            if everything:
                self._space_due = now + DRIVE_SPACE_S
        return tuple(
            Drive(letter, total, free, _rate(read, f"{letter}:"), _rate(write, f"{letter}:"), _busy(idle, f"{letter}:"))
            for letter, (total, free) in self._space.items()
        )

    def _network(self, now: float, received: Values | None, sent: Values | None) -> Network | None:
        if now >= self._adapters_due:
            self._adapters = self._source.network_adapters()
            self._adapters_due = now + NETWORK_ADAPTERS_S
            self._traffic.add(self._adapters)
        if self.pinned_network:
            names = [a.name for a in self._adapters if a.name == self.pinned_network]
        else:
            names = [a.name for a in self._adapters if a.connected]
        if received is None or sent is None or not self._adapters or (self.pinned_network and not names):
            return None
        down, up = _adapter_total(received, names), _adapter_total(sent, names)
        if down is None or up is None:
            return None
        shown = [a for a in self._adapters if a.name in names]
        return Network(
            down,
            up,
            adapters=tuple(a.kind for a in shown),
            link=shown[0].link if len(shown) == 1 and shown[0].connected else None,
            peak=self._traffic.peak(self.pinned_network, down, up),
            total=self._traffic.total(self.pinned_network),
        )


class _Traffic:
    """What came in and went out since sys-stat-widgets started, also while nothing was sampled."""

    def __init__(self) -> None:
        self._last: dict[str, tuple[int, int]] = {}
        self._totals: dict[str, tuple[int, int]] = {}
        self._peaks: dict[str, tuple[float, float]] = {}

    def add(self, adapters: tuple[NetworkAdapter, ...]) -> None:
        for a in adapters:
            if a.received is None or a.sent is None:
                continue
            now = a.received, a.sent
            before, total = self._last.get(a.name, now), self._totals.get(a.name, (0, 0))
            # An adapter that was restarted counts from zero again.
            grown = (n - b if n >= b else n for n, b in zip(now, before, strict=True))
            self._totals[a.name] = tuple(t + g for t, g in zip(total, grown, strict=True))
            self._last[a.name] = now

    def total(self, adapter: str) -> tuple[int, int] | None:
        """Of one adapter, or of all of them, also those that are not connected any more."""
        found = [t for name, t in self._totals.items() if not adapter or name == adapter]
        return (sum(t[0] for t in found), sum(t[1] for t in found)) if found else None

    def peak(self, adapter: str, down: float, up: float) -> tuple[float, float]:
        before = self._peaks.get(adapter, (0.0, 0.0))
        self._peaks[adapter] = max(before[0], down), max(before[1], up)
        return self._peaks[adapter]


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
        # An idle thread's load can be below 0, see pdh.Counter.busy_percent.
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


def _engine_loads(engines: Values | None) -> dict[int, dict[str, float]] | None:
    """The busiest engine of each kind that people know, by adapter. Copying and the like are left out."""
    if engines is None:
        return None
    totals: defaultdict[tuple[str, str], float] = defaultdict(float)
    for name, value in engines.items():
        if value:
            engine, _, kind = name[name.find("luid_") :].partition("_engtype_")
            shown = next((words for part, words in _ENGINES if part in kind), None)
            if shown:
                totals[engine, shown] += value
    loads: defaultdict[int, dict[str, float]] = defaultdict(dict)
    for (engine, kind), value in totals.items():
        if (luid := _luid(engine)) is not None:
            loads[luid][kind] = max(loads[luid].get(kind, 0.0), _fraction(value / 100))
    return loads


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


def _busy(idle: Values | None, name: str) -> float | None:
    value = (idle or {}).get(name)
    return None if value is None else _fraction(1 - value / 100)


def _single(values: Values | None) -> float | None:
    """Of a counter that has only one value."""
    return next(iter(values.values()), None) if values else None


def _fraction(value: float) -> float:
    return min(max(value, 0.0), 1.0)
