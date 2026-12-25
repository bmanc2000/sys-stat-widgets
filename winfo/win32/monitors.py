"""Which output of the PC a display is connected to. No Qt here."""

import ctypes
import logging
from ctypes import wintypes

log = logging.getLogger(__name__)

_DEVICE_INTERFACE_NAME = 1  # EDD_GET_DEVICE_INTERFACE_NAME


class _MonitorInfo(ctypes.Structure):
    _fields_ = (
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
        ("szDevice", wintypes.WCHAR * 32),
    )


class _DisplayDevice(ctypes.Structure):
    _fields_ = (
        ("cb", wintypes.DWORD),
        ("DeviceName", wintypes.WCHAR * 32),
        ("DeviceString", wintypes.WCHAR * 128),
        ("StateFlags", wintypes.DWORD),
        ("DeviceID", wintypes.WCHAR * 128),
        ("DeviceKey", wintypes.WCHAR * 128),
    )


def output_of(monitor: int) -> str:
    """A name for the output that a monitor handle belongs to, the same after a restart. Empty if there is none.

    It is the monitor's device path without its constant ends, such as ``DISPLAY#DELA13B#5&1a2b3c&0&UID4352``.
    """
    try:
        user32 = ctypes.WinDLL("user32")
        user32.GetMonitorInfoW.argtypes = (wintypes.HMONITOR, ctypes.POINTER(_MonitorInfo))
        user32.GetMonitorInfoW.restype = wintypes.BOOL
        user32.EnumDisplayDevicesW.argtypes = (
            *(wintypes.LPCWSTR, wintypes.DWORD),
            *(ctypes.POINTER(_DisplayDevice), wintypes.DWORD),
        )
        user32.EnumDisplayDevicesW.restype = wintypes.BOOL
        info = _MonitorInfo(cbSize=ctypes.sizeof(_MonitorInfo))
        if not monitor or not user32.GetMonitorInfoW(monitor, info):
            return ""
        device = _DisplayDevice(cb=ctypes.sizeof(_DisplayDevice))
        if not user32.EnumDisplayDevicesW(info.szDevice, 0, device, _DEVICE_INTERFACE_NAME) or not device.DeviceID:
            return info.szDevice  # numbered by Windows, which is better than nothing
    except (OSError, AttributeError) as e:
        log.warning("Could not ask which output a display is connected to (%s)", e)
        return ""
    return device.DeviceID.removeprefix("\\\\?\\").partition("#{")[0]
