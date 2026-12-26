"""Temperature, clocks, power and fan of a graphics card, from Windows itself, so for cards of every maker.

The Task Manager gets them the same way: through ``D3DKMTQueryAdapterInfo`` in gdi32, without admin rights and without
anything of the card's maker. The structures are those of d3dkmthk.h, as documented on learn.microsoft.com.
"""

import ctypes
import logging
from ctypes import wintypes

from sys_stat_widgets.model import GpuFigures

log = logging.getLogger(__name__)

_NODE_PERFDATA, _ADAPTER_PERFDATA, _ADAPTER_PERFDATA_CAPS = 61, 62, 63  # KMTQUERYADAPTERINFOTYPE
_FIRST_ENGINE = 0  # the one that draws, whose clock is that of the card
_HOTTEST = 150  # degrees; anything above is not a temperature


class _Luid(ctypes.Structure):
    _fields_ = (("LowPart", wintypes.DWORD), ("HighPart", wintypes.LONG))


class _OpenAdapterFromLuid(ctypes.Structure):
    _fields_ = (("AdapterLuid", _Luid), ("hAdapter", wintypes.UINT))


class _CloseAdapter(ctypes.Structure):
    _fields_ = (("hAdapter", wintypes.UINT),)


class _QueryAdapterInfo(ctypes.Structure):
    _fields_ = (
        ("hAdapter", wintypes.UINT),
        ("Type", ctypes.c_int),
        ("pPrivateDriverData", ctypes.c_void_p),
        ("PrivateDriverDataSize", wintypes.UINT),
    )


# The header wants every ULONGLONG here on a multiple of 8 bytes, which on 64-bit is where it goes anyway.


class AdapterPerfData(ctypes.Structure):
    _fields_ = (
        ("PhysicalAdapterIndex", ctypes.c_uint32),
        ("MemoryFrequency", ctypes.c_ulonglong),  # Hz
        ("MaxMemoryFrequency", ctypes.c_ulonglong),
        ("MaxMemoryFrequencyOC", ctypes.c_ulonglong),
        ("MemoryBandwidth", ctypes.c_ulonglong),
        ("PCIEBandwidth", ctypes.c_ulonglong),
        ("FanRPM", wintypes.ULONG),
        ("Power", wintypes.ULONG),  # tenths of a percent
        ("Temperature", wintypes.ULONG),  # tenths of a degree Celsius
        ("PowerStateOverride", ctypes.c_ubyte),
    )


class AdapterPerfDataCaps(ctypes.Structure):
    _fields_ = (
        ("PhysicalAdapterIndex", ctypes.c_uint32),
        ("MaxMemoryBandwidth", ctypes.c_ulonglong),
        ("MaxPCIEBandwidth", ctypes.c_ulonglong),
        ("MaxFanRPM", wintypes.ULONG),
        ("TemperatureMax", wintypes.ULONG),  # tenths of a degree Celsius
        ("TemperatureWarning", wintypes.ULONG),
    )


class NodePerfData(ctypes.Structure):
    _fields_ = (
        ("NodeOrdinal", ctypes.c_uint32),
        ("PhysicalAdapterIndex", ctypes.c_uint32),
        ("Frequency", ctypes.c_ulonglong),  # Hz
        ("MaxFrequency", ctypes.c_ulonglong),
        ("MaxFrequencyOC", ctypes.c_ulonglong),
        ("Voltage", wintypes.ULONG),
        ("VoltageMax", wintypes.ULONG),
        ("VoltageMaxOC", wintypes.ULONG),
        ("MaxTransitionLatency", ctypes.c_ulonglong),
        ("Reserved", ctypes.c_ulonglong),
    )


# Windows refuses any other size than its own. The documentation has the last field, Windows 11 build 26300 does not.
_NODE_SIZES = (ctypes.sizeof(NodePerfData), NodePerfData.Reserved.offset)


def describe_figures(
    now: AdapterPerfData | None, most: AdapterPerfDataCaps | None, engine: NodePerfData | None
) -> GpuFigures:
    """What of it means something. A card that does not know a value gives zero, or refuses the whole question."""
    temperature = _degrees(now.Temperature) if now else None
    return GpuFigures(
        temperature=temperature,
        hottest=_degrees(most.TemperatureMax) if most else None,
        clock=(engine.Frequency or None) if engine else None,
        memory_clock=(now.MemoryFrequency or None) if now else None,
        power=(now.Power / 1000 or None) if now else None,
        # Zero is a fan that stands still only where there is a fan.
        fan=now.FanRPM if now and (now.FanRPM or (most and most.MaxFanRPM)) else None,
    )


def _degrees(tenths: int) -> float | None:
    return tenths / 10 if 0 < tenths <= _HOTTEST * 10 else None


class FigureReader:
    """Opens the card for each reading and closes it again, so that nothing of ours holds on to it in between."""

    def __init__(self) -> None:
        """Raises ``OSError`` or ``AttributeError`` where Windows does not have these functions."""
        gdi32 = ctypes.WinDLL("gdi32")
        self._open, self._query, self._close = (
            _function(gdi32, name, structure)
            for name, structure in (
                ("D3DKMTOpenAdapterFromLuid", _OpenAdapterFromLuid),
                ("D3DKMTQueryAdapterInfo", _QueryAdapterInfo),
                ("D3DKMTCloseAdapter", _CloseAdapter),
            )
        )
        self._node_sizes = _NODE_SIZES

    def __call__(self, luid: int) -> GpuFigures:
        """Of one card. Empty if it says nothing, as Windows' own basic driver."""
        adapter = _OpenAdapterFromLuid(_Luid(luid & 0xFFFFFFFF, ctypes.c_long(luid >> 32).value))
        if self._open(adapter):
            return GpuFigures()
        try:
            return describe_figures(
                self._ask(adapter.hAdapter, _ADAPTER_PERFDATA, AdapterPerfData()),
                self._ask(adapter.hAdapter, _ADAPTER_PERFDATA_CAPS, AdapterPerfDataCaps()),
                self._ask_engine(adapter.hAdapter),
            )
        finally:
            self._close(_CloseAdapter(adapter.hAdapter))

    def _ask[T: ctypes.Structure](self, adapter: int, kind: int, data: T, size: int = 0) -> T | None:
        question = _QueryAdapterInfo(adapter, kind, ctypes.addressof(data), size or ctypes.sizeof(data))
        return None if self._query(question) else data

    def _ask_engine(self, adapter: int) -> NodePerfData | None:
        for size in self._node_sizes:
            found = self._ask(adapter, _NODE_PERFDATA, NodePerfData(NodeOrdinal=_FIRST_ENGINE), size)
            if found:
                self._node_sizes = (size,)
                return found
        return None


def _function(library: ctypes.WinDLL, name: str, structure: type[ctypes.Structure]):
    function = getattr(library, name)
    function.argtypes, function.restype = (ctypes.POINTER(structure),), wintypes.LONG  # an NTSTATUS
    return function
