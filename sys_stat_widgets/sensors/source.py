"""Everything the sampler asks Windows for, behind one interface so tests can replay recorded PCs."""

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from sys_stat_widgets.model import GpuFigures
from sys_stat_widgets.sensors import firmware, gpu, pdh, system, topology

if TYPE_CHECKING:
    from sys_stat_widgets.model import Core, GpuAdapter, Memory, MemoryModules
    from sys_stat_widgets.sensors.system import SystemState
    from sys_stat_widgets.sensors.topology import NetworkAdapter

log = logging.getLogger(__name__)

type Values = dict[str, float | None]

COUNTERS = {
    "cpu": r"\Processor Information(*)\% Processor Time",
    "gpu_engines": r"\GPU Engine(*)\Utilization Percentage",
    "gpu_memory": r"\GPU Adapter Memory(*)\Dedicated Usage",
    "gpu_shared": r"\GPU Adapter Memory(*)\Shared Usage",
    "disk_read": r"\LogicalDisk(*)\Disk Read Bytes/sec",
    "disk_write": r"\LogicalDisk(*)\Disk Write Bytes/sec",
    "net_received": r"\Network Interface(*)\Bytes Received/sec",
    "net_sent": r"\Network Interface(*)\Bytes Sent/sec",
    "disk_idle": r"\LogicalDisk(*)\% Idle Time",
    "cpu_mhz": r"\Processor Information(_Total)\Actual Frequency",
    "memory_free": r"\Memory\Free & Zero Page List Bytes",
    "memory_modified": r"\Memory\Modified Page List Bytes",
    "memory_pages": r"\Memory\Pages/sec",
}


@dataclass(frozen=True, slots=True)
class Counters:
    """Counter values by instance name, as ``pdh.Counter.values`` gives them. ``None``: not available in this sample."""

    cpu: Values | None = None
    gpu_engines: Values | None = None
    gpu_memory: Values | None = None
    gpu_shared: Values | None = None
    disk_read: Values | None = None
    disk_write: Values | None = None
    net_received: Values | None = None
    net_sent: Values | None = None
    disk_idle: Values | None = None
    cpu_mhz: Values | None = None
    memory_free: Values | None = None
    memory_modified: Values | None = None
    memory_pages: Values | None = None


class Source(Protocol):
    def counters(self) -> Counters | None: ...  # None: could not be collected this time
    def cores(self) -> tuple[Core, ...]: ...
    def gpus(self) -> tuple[GpuAdapter, ...]: ...
    def gpu_figures(self, luid: int) -> GpuFigures: ...
    def memory(self) -> Memory | None: ...
    def memory_modules(self) -> MemoryModules: ...
    def system(self) -> SystemState | None: ...
    def drive_letters(self) -> tuple[str, ...]: ...
    def removable(self, letter: str) -> bool: ...
    def drive_space(self, letter: str) -> tuple[int, int] | None: ...
    def network_adapters(self) -> tuple[NetworkAdapter, ...]: ...
    def close(self) -> None: ...


class WindowsSource:
    """The PC the app is running on. Without performance counters, the readings that don't need them still work."""

    def __init__(self) -> None:
        self._query: pdh.Query | None = None
        self._counters: dict[str, pdh.Counter | None] = {}
        self._gpu_figures: gpu.FigureReader | None = None
        self._no_figures = False
        try:
            self._query = pdh.Query()
        except (OSError, AttributeError) as e:
            log.warning("Performance counters are not available (%s)", e)
            return
        self._counters = {name: self._query.add(path) for name, path in COUNTERS.items()}

    def counters(self) -> Counters | None:
        if self._query is None or not self._query.collect():
            return None
        # Nearly all of the 1000 or so instances of GPU Engine are idle, and reading a name takes longer than a value.
        values = {
            name: c.values(zeros=name != "gpu_engines") if c else None
            for name, c in self._counters.items()
            if name != "cpu"
        }
        cpu = self._counters["cpu"]
        return Counters(cpu=cpu.busy_percent() if cpu else None, **values)

    def cores(self) -> tuple[Core, ...]:
        return topology.read_cores()

    def gpus(self) -> tuple[GpuAdapter, ...]:
        return topology.read_gpus()

    def gpu_figures(self, luid: int) -> GpuFigures:
        if self._gpu_figures is None and not self._no_figures:
            try:
                self._gpu_figures = gpu.FigureReader()
            except (OSError, AttributeError) as e:
                log.warning("Windows does not say how warm graphics cards are (%s)", e)
                self._no_figures = True
        return self._gpu_figures(luid) if self._gpu_figures else GpuFigures()

    def memory(self) -> Memory | None:
        return topology.read_memory()

    def memory_modules(self) -> MemoryModules:
        return firmware.read_modules()

    def system(self) -> SystemState | None:
        return system.read_system()

    def drive_letters(self) -> tuple[str, ...]:
        return topology.read_drive_letters()

    def removable(self, letter: str) -> bool:
        return topology.is_removable(letter)

    def drive_space(self, letter: str) -> tuple[int, int] | None:
        return topology.read_drive_space(letter)

    def network_adapters(self) -> tuple[NetworkAdapter, ...]:
        return topology.read_network_adapters()

    def close(self) -> None:
        if self._query is not None:
            self._query.close()
