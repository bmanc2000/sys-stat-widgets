"""The last five minutes, one value a second, for the graphs in the pop-ups. No Qt.

The strip itself needs whole readings of the last minute, which ``model.History`` keeps. Here each graph is one array of
four-byte numbers, so 24 cores take about 35 KB.
"""

import math
from array import array
from typing import TYPE_CHECKING

from sys_stat_widgets.view import download, memory_load, upload

if TYPE_CHECKING:
    from sys_stat_widgets.model import Reading, Topology

SECONDS = 300
_UNKNOWN = math.nan

type Key = str | tuple[str, int]  # CPU, MEMORY, DOWNLOAD, UPLOAD, or one of the kinds below with its number

CPU, MEMORY, DOWNLOAD, UPLOAD = "cpu", "memory", "download", "upload"


def core(index: int) -> Key:
    return "core", index


def gpu(luid: int) -> Key:
    return "gpu", luid


def gpu_memory(luid: int) -> Key:
    return "gpu memory", luid


class Trace:
    """Grows by one reading at a time. Seconds without a reading (asleep, locked, hidden) stay unknown."""

    def __init__(self) -> None:
        self._tracks: dict[Key, array[float]] = {}
        self._last: float | None = None

    def add(self, reading: Reading, topology: Topology) -> None:
        steps = 1 if self._last is None else max(1, round(reading.time - self._last))
        self._last = reading.time
        values: dict[Key, float | None] = {
            CPU: reading.cpu,
            MEMORY: memory_load(reading),
            DOWNLOAD: download(reading),
            UPLOAD: upload(reading),
        }
        values |= {core(i): load for i, load in enumerate(reading.core_loads(topology))}
        for g in topology.gpus:  # every one of them, so that a graph never mixes two
            values |= {gpu(g.luid): None, gpu_memory(g.luid): None}
        for g in reading.gpus:
            total = g.adapter.memory_total
            values[gpu(g.adapter.luid)] = g.usage
            values[gpu_memory(g.adapter.luid)] = (
                min(g.memory_used / total, 1.0) if g.memory_used is not None and total else None
            )
        gap = min(steps, SECONDS) - 1
        for key in [k for k in self._tracks if k not in values]:  # a graphics card that is gone
            del self._tracks[key]
        for key, value in values.items():
            track = self._tracks.get(key)
            if track is None:
                track = self._tracks[key] = array("f", [_UNKNOWN]) * SECONDS
            for _ in range(gap):
                track.append(_UNKNOWN)
            track.append(_UNKNOWN if value is None else value)
            del track[: gap + 1]

    def last(self, key: Key, seconds: int) -> array[float]:
        """One value a second up to now, oldest first; NaN where there is none."""
        track = self._tracks.get(key)
        return track[-seconds:] if track is not None else array("f", [_UNKNOWN]) * seconds

    @property
    def size(self) -> int:
        """Bytes used by the numbers."""
        return sum(len(track) * track.itemsize for track in self._tracks.values())


def highest(values: array[float]) -> float | None:
    return max((v for v in values if v == v), default=None)
