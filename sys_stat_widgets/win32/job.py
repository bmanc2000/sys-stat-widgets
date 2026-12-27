"""Processes that can be ended together: a program, and whatever it starts, in a job object of Windows. No Qt here."""

import ctypes
import subprocess
from ctypes import wintypes
from typing import TYPE_CHECKING, Any, Self

if TYPE_CHECKING:
    from types import TracebackType

_SUSPENDED = 0x4  # CREATE_SUSPENDED


class Job:
    """What is started in it can be ended together. It goes on if it is not, also when this app ends."""

    def __init__(self) -> None:
        """Raises ``OSError`` if Windows can't."""
        self._kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self._handle = self._call(
            "CreateJobObjectW", wintypes.HANDLE, (ctypes.c_void_p, None), (wintypes.LPCWSTR, None)
        )

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self, _type: type[BaseException] | None, _error: BaseException | None, _traceback: TracebackType | None
    ) -> None:
        self._call("CloseHandle", wintypes.BOOL, (wintypes.HANDLE, self._handle))

    def end(self) -> None:
        """At once, without a chance to save anything. Raises ``OSError``."""
        self._call("TerminateJobObject", wintypes.BOOL, (wintypes.HANDLE, self._handle), (wintypes.UINT, 1))

    def start(self, command: str, flags: int = 0, **options: Any) -> subprocess.Popen:
        """Like ``subprocess.Popen``. Raises ``OSError``.

        The program waits until it is in the job, so that it can't start another one outside of it before that.
        """
        process = subprocess.Popen(command, creationflags=flags | _SUSPENDED, **options)
        handle = int(process._handle)
        try:
            self._call(
                "AssignProcessToJobObject", wintypes.BOOL, (wintypes.HANDLE, self._handle), (wintypes.HANDLE, handle)
            )
            resume = ctypes.WinDLL("ntdll").NtResumeProcess
            resume.argtypes, resume.restype = (wintypes.HANDLE,), ctypes.c_long
            if resume(handle) < 0:
                raise OSError("NtResumeProcess failed")
        except OSError:
            process.kill()
            process.wait()
            raise
        return process

    def _call(self, name: str, result: Any, *arguments: tuple[Any, Any]) -> Any:
        function = getattr(self._kernel, name)
        function.argtypes, function.restype = tuple(kind for kind, _ in arguments), result
        answer = function(*(value for _, value in arguments))
        if not answer:
            raise ctypes.WinError(ctypes.get_last_error())
        return answer
