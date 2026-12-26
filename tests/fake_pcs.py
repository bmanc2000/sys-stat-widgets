"""PCs to test against: one recorded, the others made up in the same format as Windows' own counters."""

import json
import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from sys_stat_widgets.model import GpuAdapter, GpuFigures, Memory, MemoryModules
from sys_stat_widgets.sensors.source import COUNTERS, Counters
from sys_stat_widgets.sensors.topology import NetworkAdapter, parse_cores

if TYPE_CHECKING:
    from sys_stat_widgets.sensors.system import SystemState

FIXTURES = Path(__file__).parent / "fixtures"
GB = 1024**3


def core_records(*cores: tuple[int, dict[int, int]]) -> bytes:
    """What Windows returns for cores given as (efficiency class, {group: thread mask})."""
    data = b""
    for efficiency, groups in cores:
        body = struct.pack("<BB20xH", 0, efficiency, len(groups))
        body += b"".join(struct.pack("<QH6x", mask, group) for group, mask in groups.items())
        data += struct.pack("<II", 0, 8 + len(body)) + body
    return data


def engine(pid: int, luid: int, number: int, kind: str = "3D") -> str:
    return f"pid_{pid}_luid_0x{luid >> 32:08X}_0x{luid & 0xFFFFFFFF:08X}_phys_0_eng_{number}_engtype_{kind}"


def adapter_memory(luid: int) -> str:
    return f"luid_0x{luid >> 32:08X}_0x{luid & 0xFFFFFFFF:08X}_phys_0"


@dataclass
class FakePc:
    """A ``Source``. Replays ``samples``, then repeats the last one. Change any field between samples."""

    core_data: bytes = b""
    gpu_list: list[GpuAdapter] = field(default_factory=list)
    memory_now: Memory | None = field(default_factory=lambda: Memory(6 * GB, 16 * GB))
    space: dict[str, tuple[int, int] | None] = field(default_factory=lambda: {"C": (500 * GB, 200 * GB)})
    removable_letters: str = ""
    network: list[NetworkAdapter] = field(default_factory=lambda: [NetworkAdapter("Ethernet", True)])
    samples: list[Counters | None] = field(default_factory=list)
    system_now: SystemState | None = None
    modules: MemoryModules = field(default_factory=MemoryModules)
    figures: dict[int, GpuFigures] = field(default_factory=dict)
    figure_reads: list[int] = field(default_factory=list)
    gpu_reads: int = 0
    space_reads: int = 0
    network_reads: int = 0
    closed: bool = False

    def counters(self) -> Counters | None:
        return self.samples.pop(0) if len(self.samples) > 1 else self.samples[0]

    def cores(self):
        return parse_cores(self.core_data)

    def gpus(self):
        self.gpu_reads += 1
        return tuple(self.gpu_list)

    def gpu_figures(self, luid):
        self.figure_reads.append(luid)
        return self.figures.get(luid, GpuFigures())

    def memory(self):
        return self.memory_now

    def memory_modules(self):
        return self.modules

    def system(self):
        return self.system_now

    def drive_letters(self):
        return tuple(self.space)

    def removable(self, letter):
        return letter in self.removable_letters

    def drive_space(self, letter):
        self.space_reads += 1
        return self.space[letter]

    def network_adapters(self):
        self.network_reads += 1
        return tuple(self.network)

    def close(self):
        self.closed = True


def counters(threads: dict[str, float | None], **others) -> Counters:
    """Counters with sensible values for whatever is not given."""
    values = {
        "cpu": {**threads, "0,_Total": 99.0, "_Total": 99.0},
        "gpu_engines": None,
        "gpu_memory": None,
        "gpu_shared": None,
        "disk_read": {"C:": 1000.0, "HarddiskVolume4": 5.0, "_Total": 1005.0},
        "disk_write": {"C:": 2000.0, "HarddiskVolume4": 5.0, "_Total": 2005.0},
        "net_received": {"Ethernet": 300.0},
        "net_sent": {"Ethernet": 40.0},
    }
    return Counters(**(values | others))


def hybrid_32_threads() -> FakePc:
    """The recorded PC: 8 performance cores with two threads each, 16 efficiency cores with one."""
    raw = json.loads((FIXTURES / "hybrid_32_threads.json").read_text(encoding="utf-8"))
    return FakePc(
        core_data=bytes.fromhex(raw["cores"]),
        gpu_list=[GpuAdapter(*g) for g in raw["gpus"]],
        memory_now=Memory(*raw["memory"]),
        space={letter: tuple(s) if s else None for letter, s in raw["space"].items()},
        network=[NetworkAdapter(*n) for n in raw["network"]],
        samples=[Counters(**{name: c.get(name) for name in COUNTERS}) for c in raw["counters"]],
    )


def four_threads_no_gpu() -> FakePc:
    return FakePc(
        core_data=core_records((0, {0: 0b0011}), (0, {0: 0b1100})),
        samples=[counters({"0,0": 10.0, "0,1": 30.0, "0,2": 50.0, "0,3": 70.0})],
    )


def hybrid_efficiency_first() -> FakePc:
    """Two efficiency cores numbered before one performance core, which some PCs do."""
    return FakePc(
        core_data=core_records((0, {0: 0b0001}), (0, {0: 0b0010}), (1, {0: 0b1100})),
        samples=[counters({"0,0": 1.0, "0,1": 2.0, "0,2": 80.0, "0,3": 90.0})],
    )


def workstation_128_threads(first_number: tuple[int, ...] = (0, 1)) -> FakePc:
    """64 cores in two processor groups of 64 threads."""
    return FakePc(
        core_data=core_records(*((0, {group: 0b11 << i * 2}) for group in (0, 1) for i in range(32))),
        samples=[
            counters({f"{n},{i}": group * 50.0 + i % 2 for group, n in enumerate(first_number) for i in range(64)})
        ],
    )


INTEGRATED = GpuAdapter(0x1_0000_ABCD, "Integrated", 16 * GB + 128 * 1024**2, shares_memory=True)
DEDICATED = GpuAdapter(0xBEEF, "Dedicated", 12 * GB)
SOFTWARE_LUID = 0x5555
SOFTWARE = GpuAdapter(SOFTWARE_LUID, "Microsoft Basic Render Driver", None, software=True)


def two_gpus(integrated: float = 5.0, dedicated: float = 60.0) -> FakePc:
    pc = four_threads_no_gpu()
    pc.gpu_list = [INTEGRATED, DEDICATED, SOFTWARE]
    threads = dict.fromkeys(("0,0", "0,1", "0,2", "0,3"), 10.0)
    pc.samples = [
        counters(
            threads,
            gpu_engines={
                engine(10, INTEGRATED.luid, 0): integrated,
                engine(10, DEDICATED.luid, 0): dedicated / 2,
                engine(11, DEDICATED.luid, 0): dedicated / 2,
                engine(11, DEDICATED.luid, 5, "VideoDecode"): 20.0,
                engine(12, DEDICATED.luid, 6, "Copy"): None,
                engine(12, SOFTWARE_LUID, 0): 99.0,
            },
            gpu_memory={
                adapter_memory(INTEGRATED.luid): 1000.0,
                adapter_memory(DEDICATED.luid): 5.0 * GB,
                adapter_memory(SOFTWARE_LUID): 0.0,
            },
            gpu_shared={
                adapter_memory(INTEGRATED.luid): 2.0 * GB,
                adapter_memory(DEDICATED.luid): 1.0 * GB,
                adapter_memory(SOFTWARE_LUID): 0.0,
            },
        )
    ]
    return pc
