"""Measure what sys-stat-widgets costs: ``task perf``, or ``task perf -- --seconds 300 --design panels``.

``--popup cpu`` keeps that gadget's pop-up open meanwhile. ``--claude`` also shows the Claude gadgets, with made-up
logs. As a whole: ``--groups --design wide --claude --pin explorer``.

Starts one of its own with a scratch settings folder, waits until it has settled, and compares processor time and
memory with the limits in docs/spec.md. One that is already running is left alone and not measured.
"""

import argparse
import ctypes
import dataclasses
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
from ctypes import wintypes
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import NamedTuple

from sys_stat_widgets.config import Config, ConfigFile, Design, Edge, GadgetId, StripConfig
from sys_stat_widgets.groups import arranged
from sys_stat_widgets.sensors import pdh

CPU_LIMIT = 0.5  # percent of the whole PC
MEMORY_LIMIT = 150  # MB
MB = 1024**2
LAUNCHER = [sys.executable, "-m", "sys_stat_widgets.cli_tools.launcher"]


class _Entry(ctypes.Structure):
    _fields_ = (
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", ctypes.c_long),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * 260),
    )


class _Memory(ctypes.Structure):  # PROCESS_MEMORY_COUNTERS_EX2
    _fields_ = (
        ("cb", wintypes.DWORD),
        ("PageFaultCount", wintypes.DWORD),
        *((name, ctypes.c_size_t) for name in ("PeakWorkingSetSize", "WorkingSetSize")),
        ("pools", ctypes.c_size_t * 4),
        *((name, ctypes.c_size_t) for name in ("PagefileUsage", "PeakPagefileUsage", "PrivateUsage")),
        ("PrivateWorkingSetSize", ctypes.c_size_t),
        ("SharedCommitUsage", ctypes.c_ulonglong),
    )


class State(NamedTuple):
    cpu_s: float
    working_set: float
    private_working_set: float
    private: float
    handles: int
    gdi: int
    user: int


def _load() -> tuple[ctypes.WinDLL, ctypes.WinDLL]:
    kernel32, user32 = ctypes.WinDLL("kernel32", use_last_error=True), ctypes.WinDLL("user32")
    handle, dword, times = wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.FILETIME)
    for dll, name, result, *arguments in (
        (kernel32, "CreateToolhelp32Snapshot", handle, dword, dword),
        (kernel32, "Process32FirstW", wintypes.BOOL, handle, ctypes.POINTER(_Entry)),
        (kernel32, "Process32NextW", wintypes.BOOL, handle, ctypes.POINTER(_Entry)),
        (kernel32, "OpenProcess", handle, dword, wintypes.BOOL, dword),
        (kernel32, "CloseHandle", wintypes.BOOL, handle),
        (kernel32, "GetProcessTimes", wintypes.BOOL, handle, times, times, times, times),
        (kernel32, "GetProcessHandleCount", wintypes.BOOL, handle, ctypes.POINTER(dword)),
        (kernel32, "K32GetProcessMemoryInfo", wintypes.BOOL, handle, ctypes.POINTER(_Memory), dword),
        (user32, "GetGuiResources", dword, handle, dword),
    ):
        function = getattr(dll, name)
        function.restype, function.argtypes = result, arguments
    return kernel32, user32


kernel32, user32 = _load()


def process_tree(root: int) -> list[int]:
    """The process and everything it started. ``python.exe`` in a venv is only a starter for the real one."""
    snapshot = kernel32.CreateToolhelp32Snapshot(2, 0)
    entry = _Entry(dwSize=ctypes.sizeof(_Entry))
    parents = {}
    more = kernel32.Process32FirstW(snapshot, entry)
    while more:
        parents[entry.th32ProcessID] = entry.th32ParentProcessID
        more = kernel32.Process32NextW(snapshot, entry)
    kernel32.CloseHandle(snapshot)
    tree = [root]
    for pid in tree:
        tree += [child for child, parent in parents.items() if parent == pid and child not in tree]
    return tree


def state(pid: int) -> State:
    handle = kernel32.OpenProcess(0x0410, False, pid)  # query information, read memory counters
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        t = [wintypes.FILETIME() for _ in range(4)]
        kernel32.GetProcessTimes(handle, *t)
        cpu = sum((x.dwHighDateTime << 32 | x.dwLowDateTime) / 1e7 for x in t[2:])
        m = _Memory(cb=ctypes.sizeof(_Memory))
        if not kernel32.K32GetProcessMemoryInfo(handle, m, m.cb):
            raise ctypes.WinError(ctypes.get_last_error())
        count = wintypes.DWORD()
        kernel32.GetProcessHandleCount(handle, count)
        gdi, user = (user32.GetGuiResources(handle, kind) for kind in (0, 1))
        sizes = (m.WorkingSetSize / MB, m.PrivateWorkingSetSize / MB, m.PrivateUsage / MB)
        return State(cpu, *sizes, count.value, gdi, user)
    finally:
        kernel32.CloseHandle(handle)


class Average:
    """The average of a counter between two moments, added up over the instances whose name starts with ``prefix``."""

    def __init__(self, path: str, prefix: str) -> None:
        self._prefix = prefix
        self._query = pdh.Query()
        self._counter = self._query.add(path)
        self._query.collect()

    def end(self) -> float | None:
        self._query.collect()
        values = self._counter.values() if self._counter else None
        self._query.close()
        return None if values is None else sum(v or 0 for name, v in values.items() if name.startswith(self._prefix))


DWM = r"\Process(*)\% Processor Time", "dwm"


class App:
    def __init__(self, command: list[str], home: str) -> None:
        self._command, self._env = command, {**os.environ, "SYS_STAT_WIDGETS_HOME": home}
        self._process = subprocess.Popen(command, env=self._env)

    def main_process(self) -> tuple[int, list[int]]:
        """The one that does the work, and the ones that only started it."""
        tree = process_tree(self._process.pid)
        main = max(tree, key=lambda pid: state(pid).private)
        return main, [pid for pid in tree if pid != main]

    def quit(self) -> None:
        subprocess.run([*LAUNCHER, "--quit"], env=self._env, check=False, timeout=20)
        try:
            self._process.wait(10)
        except subprocess.TimeoutExpired:
            print("It did not quit when asked; ending it.")
            for pid in process_tree(self._process.pid)[::-1]:
                os.kill(pid, 9)


def serve(gadget: GadgetId) -> None:
    """Run sys-stat-widgets in this process, with a pop-up that opens by itself and stays."""
    from PySide6.QtCore import QTimer

    from sys_stat_widgets.cli_tools import app

    class WithPopup(app.App):
        def set_shown(self, shown: bool) -> None:
            super().set_shown(shown)
            QTimer.singleShot(2000, self, lambda: self.controller.show_flyout(gadget))

    app.App = WithPopup
    app.main()


def make_up_logs(folder: Path, files: int = 1000, messages: int = 100) -> None:
    """What a busy user of Claude Code has after three months: 100,000 messages."""
    now = datetime.now(UTC)
    for f in range(files):
        project = folder / "projects" / f"project{f % 20}"
        project.mkdir(parents=True, exist_ok=True)
        with (project / f"session{f}.jsonl").open("w", encoding="utf-8") as log:
            for m in range(messages):
                usage = {"input_tokens": 3, "output_tokens": 500 + m, "cache_creation_input_tokens": 9000}
                usage["cache_read_input_tokens"] = 100_000 + 700 * m
                message = {"id": f"m{f}-{m}", "model": "claude-opus-5-6", "content": ["x" * 400], "usage": usage}
                at = (now - timedelta(days=f * 90 / files, minutes=m)).isoformat()
                line = {"type": "assistant", "timestamp": at, "requestId": "r", "message": message}
                log.write(json.dumps(line) + "\n")


def measure(command: list[str], home: str, seconds: float, settle: float) -> bool:
    app = App(command, home)
    try:
        time.sleep(settle)
        pid, starters = app.main_process()
        dwm, gpu = Average(*DWM), Average(r"\GPU Engine(*)\Utilization Percentage", f"pid_{pid}_")
        first, began = state(pid), time.monotonic()
        peak, now, looks, worked = first.working_set, first, 0, 0
        while (left := seconds - (time.monotonic() - began)) > 0:
            time.sleep(min(left, 5))
            before, now = now, state(pid)
            looks, worked = looks + 1, worked + (now.cpu_s > before.cpu_s)
            peak = max(peak, now.working_set)
        last, passed = state(pid), time.monotonic() - began
        dwm_load, gpu_load = dwm.end(), gpu.end()
        extra = sum(state(p).private_working_set for p in starters)
    finally:
        app.quit()
    core = 100 * (last.cpu_s - first.cpu_s) / passed
    whole = core / os.cpu_count()
    print(f"Start until settled: {first.cpu_s:.2f} s of processor time")
    print(f"Processor: {whole:.3f}% of the PC, {core:.2f}% of one core, over {passed:.0f} s (limit {CPU_LIMIT}% of PC)")
    print(f"{'':22}{'start':>10}{'end':>10}")
    for name, a, b in zip(
        ("Working set MB", "Private working set MB", "Private memory MB", "Handles", "GDI objects", "User objects"),
        first[1:],
        last[1:],
        strict=True,
    ):
        print(f"{name:22}{a:10.1f}{b:10.1f}" if isinstance(a, float) else f"{name:22}{a:10}{b:10}")
    print(f"Largest working set: {peak:.1f} MB (limit {MEMORY_LIMIT} MB)")
    print(f"{len(starters)} starter process(es): {extra:.1f} MB private working set together")
    if gpu_load is not None:
        print(f"Graphics card, all engines: {gpu_load:.2f}%")
    if dwm_load is not None:
        print(f"dwm.exe meanwhile: {dwm_load:.2f}% of one core, for everything on screen")
    if worked < looks:  # with the PC locked or the display off, for example
        print(f"NOT MEASURED: sys-stat-widgets was paused, it worked in {worked} of {looks} parts of the time.")
        return False
    ok = whole < CPU_LIMIT and peak < MEMORY_LIMIT
    print("Within the limits." if ok else "OVER THE LIMITS.")
    return ok


def compare_dwm(command: list[str], home: str, seconds: float, pairs: int) -> None:
    """dwm.exe draws the blur. Its load depends on everything on screen, so take turns with and without the strip."""
    differences = []
    for n in range(pairs):
        loads = {}
        for shown in (False, True) if n % 2 else (True, False):
            app = App(command, home) if shown else None
            time.sleep(5)
            counter = Average(*DWM)
            time.sleep(seconds)
            loads[shown] = counter.end() or 0.0
            if app:
                app.quit()
        differences.append(loads[True] - loads[False])
        print(f"dwm.exe with the strip {loads[True]:.2f}%, without {loads[False]:.2f}% of one core")
    spread = statistics.stdev(differences) if pairs > 1 else float("nan")
    print(f"Difference: {statistics.mean(differences):+.2f}% of one core, varying by {spread:.2f}")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--seconds", type=float, default=60)
    p.add_argument("--settle", type=float, default=8, help="seconds before measuring starts")
    p.add_argument("--design", type=Design, choices=list(Design), default=Design.SLIVER)
    p.add_argument("--edge", type=Edge, choices=[e for e in Edge if e is not Edge.FLOAT], default=Edge.LEFT)
    p.add_argument("--second-hand", action="store_true")
    p.add_argument("--no-blur", action="store_true")
    p.add_argument("--claude", action="store_true", help="show the Claude gadgets, too, with made-up logs")
    p.add_argument("--exe", help="an installed sys-stat-widgets.exe to measure instead of this folder")
    p.add_argument("--groups", action="store_true", help="the groups of a first run, on both sides, not one strip")
    p.add_argument("--pin", action="append", default=[], metavar="NAME", help="a program that is always listed")
    p.add_argument("--dwm", type=int, metavar="PAIRS", help="instead compare dwm.exe with and without the strip")
    p.add_argument("--popup", type=GadgetId, choices=list(GadgetId), help="keep this gadget's pop-up open")
    p.add_argument("--serve", type=GadgetId, help=argparse.SUPPRESS)  # used by this script itself
    a = p.parse_args()
    if a.serve:
        serve(a.serve)
        return 0
    command = [a.exe] if a.exe else LAUNCHER
    if a.popup:
        command = [sys.executable, str(Path(__file__).resolve()), "--serve", a.popup]
    with tempfile.TemporaryDirectory(prefix="sys-stat-widgets-perf-", ignore_cleanup_errors=True) as home:
        strip = StripConfig(design=a.design, edge=a.edge, second_hand=a.second_hand, blur=not a.no_blur)
        # Never the real logs, sign-in or history of Claude Code.
        claude = Path(home) / "claude"
        os.environ |= {"CLAUDE_CONFIG_DIR": str(claude), "CLAUDE_USAGE_HOME": str(Path(home) / "claude-usage")}
        if a.claude:
            strip = dataclasses.replace(strip, order=tuple(GadgetId))
            make_up_logs(claude)
        strips = arranged((strip,), claude=a.claude, spread=True) if a.groups else (strip,)
        ConfigFile(Path(home) / "config.toml").save(
            Config(strips=strips, pinned_processes=tuple(a.pin), claude_backup_source=False)
        )
        print(f"{a.design}, {a.edge} edge")
        if a.dwm:
            compare_dwm(command, home, a.seconds, a.dwm)
            return 0
        return 0 if measure(command, home, a.seconds, a.settle) else 1


if __name__ == "__main__":
    sys.exit(main())
