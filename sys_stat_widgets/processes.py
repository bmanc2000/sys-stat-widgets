"""Which programs use the processor and the memory most, and the ones the user pinned. No Qt.

All processes of a program count together. The names are kept in memory only, except those of pinned programs, which are
in the settings; they never go to the log.
"""

import logging
import math
import os
import time
from array import array
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

from sys_stat_widgets.config import MAX_PINNED, Config

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping

    from sys_stat_widgets.sensors.processes import Process

log = logging.getLogger(__name__)

EVERY_S = 2
_AT_LEAST_S = 1.9  # the clock that asks is not exact
_CURRENT_S = 5  # a reading older than this is not shown, and a load over a longer time is not worked out
KEPT = 300 // EVERY_S  # values of each graph: five minutes
_NEW = 0.4  # part of the newest load in the number that is shown and sorted by, so that it is that of some seconds
_UNKNOWN = math.nan


@dataclass(frozen=True, slots=True)
class Program:
    name: str = field(repr=False)
    cpu: float | None = None  # part of the whole PC
    memory: int | None = None  # ``None``: it does not run, or is not known now
    trace: array[float] | None = None  # its load, one value every two seconds, NaN where there is none
    pinned: bool = False


@dataclass(frozen=True, slots=True)
class Programs:
    """What the lists show."""

    count: int  # programs asked for; there can be fewer of them
    top: tuple[Program, ...] = ()  # by load, without the pinned ones
    pinned: tuple[Program, ...] = ()
    largest: tuple[Program, ...] = ()  # by memory

    @property
    def can_pin(self) -> bool:
        return len(self.pinned) < MAX_PINNED


def toggle_pin(config: Config, name: str) -> Config:
    """Pin a program, or unpin it. There is a limit, beyond which nothing changes."""
    others = tuple(p for p in config.pinned_processes if p.casefold() != name.casefold())
    if len(others) == len(config.pinned_processes):
        others = (*others, name)[:MAX_PINNED]
    return replace(config, pinned_processes=others)


def steady(before: Iterable[str], scores: Mapping[str, float], count: int, least: float, part: float) -> list[str]:
    """The ``count`` highest, highest first, but in the order they had ``before`` as long as they are close.

    Close is a difference of ``least``, or of ``part`` of the higher one. No name is ever above one that has more than
    that on top of it.
    """
    left = [name for name in before if name in scores]
    listed = set(left)
    left += sorted((name for name in scores if name not in listed), key=scores.__getitem__, reverse=True)[:count]
    chosen: list[str] = []
    while left and len(chosen) < count:
        best = max(scores[name] for name in left)
        enough = best - max(least, best * part)
        chosen.append(next(name for name in left if scores[name] >= enough))
        left.remove(chosen[-1])
    return chosen


class _Total:
    __slots__ = ("cpu", "memory", "name")

    def __init__(self, name: str) -> None:
        self.name, self.cpu, self.memory = name, 0, 0


class ProcessWatch:
    """Call ``sample`` as often as you like: Windows is asked every two seconds at most."""

    def __init__(
        self,
        read: Callable[[], list[Process]] | None = None,
        clock: Callable[[], float] = time.monotonic,
        threads: int | None = None,
    ) -> None:
        self._read = read
        self._clock = clock
        self._threads = threads or os.cpu_count() or 1
        self._count = 0
        self._pins: dict[str, str] = {}  # these and the keys below are names without upper case
        self._asked: float | None = None
        self._sampled: float | None = None
        self._times: dict[tuple[int, int], int] = {}  # processor time of each process, last time
        self._running: dict[str, _Total] = {}
        self._loads: dict[str, float] = {}  # smoothed; empty while they are not known
        self._traces: dict[str, array[float]] = {}
        self._top: list[str] = []
        self._largest: list[str] = []
        self._failed = False

    def choose(self, count: int, pinned: tuple[str, ...]) -> bool:
        """What to list. True if that is something else than before."""
        pins = {name.casefold(): name for name in pinned}
        if (count, pins) == (self._count, self._pins):
            return False
        self._count, self._pins = count, pins
        self._sort()
        return True

    @property
    def wanted(self) -> bool:
        return bool(self._count or self._pins)

    def sample(self) -> None:
        now = self._clock()
        if not self.wanted or (self._asked is not None and 0 <= now - self._asked < _AT_LEAST_S):
            return
        self._asked = now
        try:
            if self._read is None:
                from sys_stat_widgets.sensors.processes import ProcessReader

                self._read = ProcessReader()
            processes = self._read()
        except (OSError, AttributeError) as e:
            if not self._failed:
                log.warning("The processes can't be read (%s)", e)
            self._failed = True
            return  # what was known gets too old to be shown
        self._failed = False
        self._take(now, processes)
        self._sort()

    def _take(self, now: float, processes: list[Process]) -> None:
        passed = None if self._sampled is None else now - self._sampled
        self._sampled = now
        rated = passed is not None and 0 < passed <= _CURRENT_S
        before, self._times = self._times, {}
        running: dict[str, _Total] = {}
        for pid, started, cpu, memory, name in processes:
            key = name.casefold()
            total = running.get(key)
            if total is None:
                total = running[key] = _Total(name)
            total.memory += memory
            process = pid, started
            self._times[process] = cpu
            if rated:  # one that was not there before used all of its time since then
                total.cpu += max(cpu - before.get(process, 0), 0)
        self._running = running
        steps = 1 if passed is None else max(1, min(round(passed / EVERY_S), KEPT))
        whole = passed * 1e7 * self._threads if rated else 0
        loads = {key: min(total.cpu / whole, 1.0) for key, total in running.items()} if rated else {}
        self._extend_traces(loads, steps)
        old = self._loads
        self._loads = {key: old[key] + _NEW * (load - old[key]) if key in old else load for key, load in loads.items()}

    def _extend_traces(self, loads: dict[str, float], steps: int) -> None:
        """Those of pinned programs go on while the program does not run."""
        traces, self._traces = self._traces, {}
        for key in {*self._running, *self._pins}:
            trace = traces.get(key)
            if trace is None:
                trace = array("f", [_UNKNOWN]) * KEPT
            for _ in range(steps - 1):
                trace.append(_UNKNOWN)
            trace.append(loads.get(key, _UNKNOWN))
            del trace[:steps]
            self._traces[key] = trace

    def _sort(self) -> None:
        if self._loads:
            others = {key: load for key, load in self._loads.items() if key not in self._pins}
            self._top = steady(self._top, others, self._count, 0.001, 0.15)
        else:
            self._top = [key for key in self._top if key in self._running and key not in self._pins]
        sizes = {key: total.memory for key, total in self._running.items()}
        self._largest = steady(self._largest, sizes, self._count, 20 * 1024**2, 0.05)

    def programs(self) -> Programs | None:
        """What is known now. ``None`` if the user wants no list at all."""
        if not self.wanted:
            return None
        if self._sampled is None or not 0 <= self._clock() - self._sampled <= _CURRENT_S:
            return Programs(self._count, pinned=tuple(Program(name, pinned=True) for name in self._pins.values()))
        return Programs(
            self._count,
            tuple(self._program(key) for key in self._top[: self._count]),
            tuple(self._program(key) for key in self._pins),
            tuple(self._program(key) for key in self._largest[: self._count]),
        )

    def _program(self, key: str) -> Program:
        total, trace = self._running.get(key), self._traces.get(key)
        pinned = key in self._pins
        return Program(
            self._pins[key] if pinned else total.name,
            self._loads.get(key),
            total.memory if total else None,
            trace[:] if trace is not None else None,
            pinned,
        )
