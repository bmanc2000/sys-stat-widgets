"""What this PC has: cores and their types, graphics cards, drives and network adapters, plus memory use.

Each function asks Windows once. Failures are logged and give an empty answer, never an exception.
"""

import ctypes
import logging
import string
import struct
from ctypes import wintypes
from dataclasses import dataclass

from sys_stat_widgets.model import Core, CoreKind, GpuAdapter, Memory

log = logging.getLogger(__name__)

# --- cores ------------------------------------------------------------------------------------

_RELATION_PROCESSOR_CORE = 0
_RECORD = struct.Struct("<II")  # relationship, size
_CORE = struct.Struct("<BB20xH")  # flags, efficiency class, number of groups
_GROUP = struct.Struct("<QH6x")  # GROUP_AFFINITY: mask, group


def parse_cores(data: bytes) -> tuple[Core, ...]:
    """Decode the records of ``GetLogicalProcessorInformationEx``: performance cores first, then by number.

    A higher efficiency class means a faster core. The order of the records and the numbering of threads say nothing
    about the type, so both come from the record.
    """
    found: list[tuple[int, tuple[tuple[int, int], ...]]] = []
    offset = 0
    while offset + _RECORD.size <= len(data):
        relationship, size = _RECORD.unpack_from(data, offset)
        if size < _RECORD.size:
            break
        if relationship == _RELATION_PROCESSOR_CORE:
            _flags, efficiency, groups = _CORE.unpack_from(data, offset + _RECORD.size)
            threads = []
            for i in range(groups):
                mask, group = _GROUP.unpack_from(data, offset + _RECORD.size + _CORE.size + i * _GROUP.size)
                threads += [(group, bit) for bit in range(64) if mask >> bit & 1]
            found.append((efficiency, tuple(threads)))
        offset += size
    if not found:
        return ()
    fastest = max(efficiency for efficiency, _ in found)
    alike = all(efficiency == fastest for efficiency, _ in found)

    def kind(efficiency: int) -> CoreKind:
        if alike:
            return CoreKind.UNIFORM
        return CoreKind.PERFORMANCE if efficiency == fastest else CoreKind.EFFICIENCY

    return tuple(Core(kind(e), threads) for e, threads in sorted(found, key=lambda c: (-c[0], c[1])))


def read_cores() -> tuple[Core, ...]:
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        get = kernel32.GetLogicalProcessorInformationEx
        get.argtypes = (ctypes.c_int, ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD))
        get.restype = wintypes.BOOL
        size = wintypes.DWORD()
        get(_RELATION_PROCESSOR_CORE, None, size)  # fails, and says how much room it needs
        buffer = ctypes.create_string_buffer(size.value)
        if not get(_RELATION_PROCESSOR_CORE, buffer, size):
            raise ctypes.WinError(ctypes.get_last_error())
        return parse_cores(buffer.raw[: size.value])
    except OSError, struct.error:
        log.warning("Could not read the processor cores", exc_info=True)
        return ()


# --- graphics cards ---------------------------------------------------------------------------

_DXGI_ERROR_NOT_FOUND = 0x887A0002
_ADAPTER_FLAG_SOFTWARE = 2
_MAX_ADAPTERS = 64
_OWN_MEMORY = 1024**3  # a graphics card with less than this works mostly in main memory


class _Guid(ctypes.Structure):
    _fields_ = (
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    )


class _AdapterDesc1(ctypes.Structure):
    _fields_ = (
        ("Description", wintypes.WCHAR * 128),
        ("VendorId", wintypes.UINT),
        ("DeviceId", wintypes.UINT),
        ("SubSysId", wintypes.UINT),
        ("Revision", wintypes.UINT),
        ("DedicatedVideoMemory", ctypes.c_size_t),
        ("DedicatedSystemMemory", ctypes.c_size_t),
        ("SharedSystemMemory", ctypes.c_size_t),
        ("LuidLow", wintypes.DWORD),
        ("LuidHigh", wintypes.LONG),
        ("Flags", wintypes.UINT),
    )


_IID_FACTORY1 = _Guid(0x770AAE78, 0xF26F, 0x4DBA, (ctypes.c_ubyte * 8)(0xA8, 0x29, 0x25, 0x3C, 0x83, 0xD1, 0xB3, 0x87))


def make_luid(high: int, low: int) -> int:
    return (high & 0xFFFFFFFF) << 32 | (low & 0xFFFFFFFF)


def _method(this: ctypes.c_void_p, index: int, *argtypes):
    """Method ``index`` of a COM object. Returns its HRESULT (or count) as an unsigned number."""
    table = ctypes.cast(this, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    function = ctypes.WINFUNCTYPE(wintypes.DWORD, ctypes.c_void_p, *argtypes)(table[index])
    return lambda *args: function(this, *args)


def describe_gpu(desc: _AdapterDesc1) -> GpuAdapter:
    shares = desc.DedicatedVideoMemory < _OWN_MEMORY
    total = desc.DedicatedVideoMemory + (desc.SharedSystemMemory if shares else 0)
    return GpuAdapter(
        make_luid(desc.LuidHigh, desc.LuidLow),
        desc.Description.strip(),
        total or None,
        shares_memory=shares,
        software=bool(desc.Flags & _ADAPTER_FLAG_SOFTWARE),
    )


def read_gpus() -> tuple[GpuAdapter, ...]:
    """Graphics cards, and Windows' software renderer."""
    try:
        dxgi = ctypes.WinDLL("dxgi")
        dxgi.CreateDXGIFactory1.argtypes = (ctypes.POINTER(_Guid), ctypes.POINTER(ctypes.c_void_p))
        dxgi.CreateDXGIFactory1.restype = wintypes.DWORD
        factory = ctypes.c_void_p()
        status = dxgi.CreateDXGIFactory1(_IID_FACTORY1, factory)
    except (OSError, AttributeError) as e:
        log.warning("DXGI is not available (%s)", e)
        return ()
    if status or not factory:
        log.warning("CreateDXGIFactory1 failed (0x%08X)", status)
        return ()
    found: dict[int, GpuAdapter] = {}
    try:
        enum_adapters1 = _method(factory, 12, wintypes.UINT, ctypes.POINTER(ctypes.c_void_p))
        for index in range(_MAX_ADAPTERS):
            adapter = ctypes.c_void_p()
            status = enum_adapters1(index, adapter)
            if status or not adapter:
                if status != _DXGI_ERROR_NOT_FOUND:
                    log.warning("Listing graphics cards failed (0x%08X)", status)
                break
            try:
                desc = _AdapterDesc1()
                if not _method(adapter, 10, ctypes.POINTER(_AdapterDesc1))(desc):
                    gpu = describe_gpu(desc)
                    found[gpu.luid] = gpu
            finally:
                _method(adapter, 2)()  # Release
    finally:
        _method(factory, 2)()
    return tuple(found.values())


# --- memory -----------------------------------------------------------------------------------


class _MemoryStatus(ctypes.Structure):
    _fields_ = (
        ("dwLength", wintypes.DWORD),
        ("dwMemoryLoad", wintypes.DWORD),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    )


_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel32.GlobalMemoryStatusEx.argtypes = (ctypes.POINTER(_MemoryStatus),)
_kernel32.GlobalMemoryStatusEx.restype = wintypes.BOOL
_kernel32.GetLogicalDrives.argtypes = ()
_kernel32.GetLogicalDrives.restype = wintypes.DWORD
_kernel32.GetDriveTypeW.argtypes = (wintypes.LPCWSTR,)
_kernel32.GetDriveTypeW.restype = wintypes.UINT
_kernel32.GetDiskFreeSpaceExW.argtypes = (
    wintypes.LPCWSTR,
    ctypes.POINTER(ctypes.c_ulonglong),
    ctypes.POINTER(ctypes.c_ulonglong),
    ctypes.POINTER(ctypes.c_ulonglong),
)
_kernel32.GetDiskFreeSpaceExW.restype = wintypes.BOOL
_kernel32.SetThreadErrorMode.argtypes = (wintypes.DWORD, ctypes.POINTER(wintypes.DWORD))
_kernel32.SetThreadErrorMode.restype = wintypes.BOOL


def read_memory() -> Memory | None:
    status = _MemoryStatus(dwLength=ctypes.sizeof(_MemoryStatus))
    if not _kernel32.GlobalMemoryStatusEx(status) or not status.ullTotalPhys:
        return None
    return Memory(status.ullTotalPhys - status.ullAvailPhys, status.ullTotalPhys)


# --- drives -----------------------------------------------------------------------------------

_DRIVE_REMOVABLE = 2
_DRIVE_FIXED = 3
_SEM_FAILCRITICALERRORS = 1


def read_drive_letters() -> tuple[str, ...]:
    """Every drive letter in use, whatever its type. Cheap enough for every sample."""
    mask = _kernel32.GetLogicalDrives()
    return tuple(letter for i, letter in enumerate(string.ascii_uppercase) if mask >> i & 1)


def is_removable(letter: str) -> bool:
    """Memory cards and USB sticks, whose space can change without the letter doing so."""
    return _kernel32.GetDriveTypeW(f"{letter}:\\") == _DRIVE_REMOVABLE


def read_drive_space(letter: str) -> tuple[int, int] | None:
    """Total and free bytes. ``None`` for network and optical drives, empty readers and locked drives."""
    root = f"{letter}:\\"
    if _kernel32.GetDriveTypeW(root) not in (_DRIVE_REMOVABLE, _DRIVE_FIXED):
        return None
    total, free = ctypes.c_ulonglong(), ctypes.c_ulonglong()
    previous = wintypes.DWORD()
    # Without this, Windows may show an "insert a disk" message for an empty reader.
    _kernel32.SetThreadErrorMode(_SEM_FAILCRITICALERRORS, previous)
    try:
        ok = _kernel32.GetDiskFreeSpaceExW(root, None, total, free)
    finally:
        _kernel32.SetThreadErrorMode(previous.value, None)
    return (total.value, free.value) if ok and total.value else None


# --- network adapters -------------------------------------------------------------------------

_HARDWARE_INTERFACE = 0x01
_FILTER_INTERFACE = 0x02
_CONNECTOR_PRESENT = 0x04
_IF_OPER_STATUS_UP = 1
_BLUETOOTH = 10  # a physical medium; such an adapter says it is Ethernet
_KINDS = {6: "Ethernet", 71: "Wi-Fi", 243: "Mobile", 244: "Mobile"}
_NO_SPEED = (0, 2**64 - 1)
_RECEIVED, _SENT = 0, 9  # places in ``Counters``


@dataclass(frozen=True, slots=True)
class NetworkAdapter:
    name: str
    connected: bool
    kind: str = "Other"  # Ethernet, Wi-Fi and so on: never the name of a network
    link: int | None = None  # bits per second
    received: int | None = None  # bytes, since the adapter started
    sent: int | None = None


class _IfRow2(ctypes.Structure):
    _fields_ = (
        ("InterfaceLuid", ctypes.c_ulonglong),
        ("InterfaceIndex", wintypes.ULONG),
        ("InterfaceGuid", _Guid),
        ("Alias", wintypes.WCHAR * 257),
        ("Description", wintypes.WCHAR * 257),
        ("PhysicalAddressLength", wintypes.ULONG),
        ("PhysicalAddress", ctypes.c_ubyte * 32),
        ("PermanentPhysicalAddress", ctypes.c_ubyte * 32),
        ("Mtu", wintypes.ULONG),
        ("Type", wintypes.ULONG),
        ("TunnelType", ctypes.c_int),
        ("MediaType", ctypes.c_int),
        ("PhysicalMediumType", ctypes.c_int),
        ("AccessType", ctypes.c_int),
        ("DirectionType", ctypes.c_int),
        ("InterfaceAndOperStatusFlags", ctypes.c_ubyte),
        ("OperStatus", ctypes.c_int),
        ("AdminStatus", ctypes.c_int),
        ("MediaConnectState", ctypes.c_int),
        ("NetworkGuid", _Guid),
        ("ConnectionType", ctypes.c_int),
        ("TransmitLinkSpeed", ctypes.c_ulonglong),
        ("ReceiveLinkSpeed", ctypes.c_ulonglong),
        ("Counters", ctypes.c_ulonglong * 18),
    )


class _IfTable2(ctypes.Structure):
    _fields_ = (("NumEntries", wintypes.ULONG), ("Table", _IfRow2 * 1))


def describe_adapter(row: _IfRow2) -> NetworkAdapter:
    kind = "Bluetooth" if row.PhysicalMediumType == _BLUETOOTH else _KINDS.get(row.Type, "Other")
    link = None if row.ReceiveLinkSpeed in _NO_SPEED else row.ReceiveLinkSpeed
    connected = row.OperStatus == _IF_OPER_STATUS_UP
    return NetworkAdapter(row.Description, connected, kind, link, row.Counters[_RECEIVED], row.Counters[_SENT])


def read_network_adapters() -> tuple[NetworkAdapter, ...]:
    """Physical adapters. VPNs, virtual switches and filter layers repeat a physical adapter's traffic."""
    try:
        iphlpapi = ctypes.WinDLL("iphlpapi")
        iphlpapi.GetIfTable2.argtypes = (ctypes.POINTER(ctypes.POINTER(_IfTable2)),)
        iphlpapi.GetIfTable2.restype = wintypes.DWORD
        iphlpapi.FreeMibTable.argtypes = (ctypes.c_void_p,)
        iphlpapi.FreeMibTable.restype = None
    except (OSError, AttributeError) as e:
        log.warning("The network adapter list is not available (%s)", e)
        return ()
    table = ctypes.POINTER(_IfTable2)()
    status = iphlpapi.GetIfTable2(table)
    if status:
        log.warning("Listing network adapters failed (%s)", status)
        return ()
    try:
        first = ctypes.addressof(table.contents) + _IfTable2.Table.offset
        rows = (_IfRow2 * table.contents.NumEntries).from_address(first)
        needed = _HARDWARE_INTERFACE | _CONNECTOR_PRESENT
        return tuple(
            describe_adapter(row)
            for row in rows
            if row.InterfaceAndOperStatusFlags & (needed | _FILTER_INTERFACE) == needed
        )
    finally:
        iphlpapi.FreeMibTable(table)
