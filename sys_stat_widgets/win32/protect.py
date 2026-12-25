"""Encrypt data so that only the same Windows user on the same PC can read it again (DPAPI). No Qt here."""

import ctypes
from ctypes import POINTER, byref, wintypes

_NO_QUESTIONS = 0x1  # CRYPTPROTECT_UI_FORBIDDEN
_PURPOSE = b"winfo sign-in 1"  # not another program's data. The app's first name: a new one would lose sign-ins


class _Blob(ctypes.Structure):
    _fields_ = (("size", wintypes.DWORD), ("data", ctypes.c_void_p))


def protect(data: bytes) -> bytes:
    """Raises ``OSError`` if Windows can't."""
    return _call("CryptProtectData", data)


def unprotect(data: bytes) -> bytes:
    """Raises ``OSError`` if it was not made by this user on this PC."""
    return _call("CryptUnprotectData", data)


def _call(name: str, data: bytes) -> bytes:
    function = getattr(ctypes.WinDLL("crypt32", use_last_error=True), name)
    blob = POINTER(_Blob)
    description = wintypes.LPCWSTR if name == "CryptProtectData" else ctypes.c_void_p
    function.argtypes = (blob, description, blob, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, blob)
    function.restype = wintypes.BOOL
    free = ctypes.WinDLL("kernel32").LocalFree
    free.argtypes, free.restype = (ctypes.c_void_p,), ctypes.c_void_p
    (given, given_buffer), (purpose, purpose_buffer) = _blob(data), _blob(_PURPOSE)
    result = _Blob()
    if not function(byref(given), None, byref(purpose), None, None, _NO_QUESTIONS, byref(result)):
        raise ctypes.WinError(ctypes.get_last_error())
    del given_buffer, purpose_buffer  # had to live until here
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        ctypes.memset(result.data, 0, result.size)
        free(result.data)


def _blob(data: bytes) -> tuple[_Blob, ctypes.Array]:
    buffer = ctypes.create_string_buffer(data, len(data))
    return _Blob(len(data), ctypes.cast(buffer, ctypes.c_void_p)), buffer
