"""Programs in the lists: reading, adding up, sorting, pinning."""

import ctypes
import itertools
import math
import os
import struct

import pytest

from sys_stat_widgets.config import MAX_PINNED, Config
from sys_stat_widgets.processes import KEPT, ProcessWatch, steady, toggle_pin
from sys_stat_widgets.sensors import processes as sensor
from sys_stat_widgets.sensors.processes import Process, ProcessReader, parse_processes, plain_name

SECOND = 10_000_000  # of processor time
MB = 1024**2
ODD = "\N{REPLACEMENT CHARACTER}"
HALF = chr(0xD83D)  # one of the two halves that some characters are written with


def record(pid, name, started=1, user=0, kernel=0, memory=MB, last=False):
    return pid, name, started, user, kernel, memory, last


def buffer_of(*records):
    """As Windows fills it in: each name follows its record, and is given by its address."""
    size = sum(sensor._ENTRY.size + 200 + 2 * len(r[1]) for r in records)
    buffer = ctypes.create_string_buffer(size)
    address, at = ctypes.addressof(buffer), 0
    for pid, name, started, user, kernel, memory, last in records:
        raw = name.encode("utf-16-le", "surrogatepass")
        name_at, step = at + 200, 200 + len(raw)
        sensor._ENTRY.pack_into(
            buffer, at, 0 if last else step, memory, started, user, kernel, len(raw), address + name_at, pid
        )
        buffer[name_at : name_at + len(raw)] = raw
        at += step
    return buffer, address


def parsed(*records, known=None):
    buffer, address = buffer_of(*records)
    return parse_processes(memoryview(buffer), address, {} if known is None else known)


def test_records_are_read_and_the_idle_one_is_left_out():
    found = parsed(
        record(0, "", user=99 * SECOND),
        record(4, "System", kernel=5),
        record(8, "chrome.exe", 7, 1, 2, 3, last=True),
    )
    assert found == [Process(4, 1, 5, MB, "System"), Process(8, 7, 3, 3, "chrome")]


def test_layout_is_that_of_windows():
    assert sensor._ENTRY.size == 88
    assert struct.calcsize("P") == 8


def test_damaged_records_end_the_list_and_never_read_elsewhere():
    buffer, address = buffer_of(record(4, "a"), record(8, "b", last=True))
    struct.pack_into("<I", buffer, 0, 8)  # a step into the record itself
    assert [p.name for p in parse_processes(memoryview(buffer), address, {})] == ["a"]
    assert [p.name for p in parse_processes(memoryview(buffer), address + 10**6, {})] == ["(no name)"]
    assert parse_processes(memoryview(b""), 0, {}) == []


@pytest.mark.parametrize(
    ("name", "shown"),
    [
        ("chrome.exe", "chrome"),
        ("SETUP.EXE", "SETUP"),
        ("Memory Compression", "Memory Compression"),
        ("a\N{RIGHT-TO-LEFT OVERRIDE}exe.exe", f"a{ODD}exe"),  # would turn the text around
        ("two\nlines.exe", f"two{ODD}lines"),
        ("  \t.exe", ODD),
        (".exe", "(no name)"),
        ("", "(no name)"),
        ("Müller.exe", "Müller"),
        (f"half{HALF}.exe", f"half{ODD}"),
    ],
)
def test_names(name, shown):
    assert plain_name(name) == shown
    assert parsed(record(4, name, last=True))[0].name == shown
    shown.encode()  # can be written to the settings


def test_names_are_kept_only_for_the_process_they_belong_to():
    known = {}
    parsed(record(4, "first.exe", 1), record(8, "gone.exe", last=True), known=known)
    assert known == {(4, 1): "first", (8, 1): "gone"}
    found = parsed(record(4, "second.exe", 2, last=True), known=known)  # the number was used again
    assert found[0].name == "second"
    assert known == {(4, 2): "second"}


def test_the_real_ones_can_be_read():
    read = ProcessReader()
    read._buffer = ctypes.create_string_buffer(64)  # too small
    found = read()
    me = next(p for p in found if p.pid == os.getpid())
    assert me.name.casefold().startswith(("python", "pytest"))
    assert me.cpu > 0
    assert me.memory > MB
    assert len({(p.pid, p.started) for p in found}) == len(found)
    assert next(p for p in read() if p.pid == os.getpid()).cpu >= me.cpu


def test_refusal_by_windows_is_an_error():
    read = ProcessReader()
    read._ask = lambda *_: 0xC0000022
    with pytest.raises(OSError, match="C0000022"):
        read()


# --- adding up ----------------------------------------------------------------------------------


class Pc:
    """A PC with one thread, so a second of work in two is a load of a half."""

    def __init__(self, count=5, pinned=(), **processes):
        self.now, self.asked, self.rows = 100.0, 0, []
        self.watch = ProcessWatch(self.read, lambda: self.now, threads=1)
        self.watch.choose(count, pinned)
        self.set(**processes)

    def set(self, **processes):
        """Each as name=(processor seconds, ...), one for each process."""
        self.rows = [
            Process(100 * n + i, 1, round(s * SECOND), 10 * MB, name)
            for n, (name, each) in enumerate(processes.items(), 1)
            for i, s in enumerate(each)
        ]

    def read(self):
        self.asked += 1
        return self.rows

    def step(self, seconds=2.0, **processes):
        self.now += seconds
        if processes:
            self.set(**processes)
        self.watch.sample()
        return self.watch.programs()


def loads(programs):
    return {p.name: None if p.cpu is None else round(p.cpu, 3) for p in programs}


def test_processes_of_a_program_count_together():
    pc = Pc(chrome=(1, 1), dwm=(5,))
    first = pc.step()
    assert first.top == ()  # a load needs two readings
    assert {p.name: p.memory for p in first.largest} == {"chrome": 20 * MB, "dwm": 10 * MB}
    second = pc.step(chrome=(1.4, 1.2), dwm=(5.1,))
    assert loads(second.top) == {"chrome": 0.3, "dwm": 0.05}
    assert [p.name for p in second.top] == ["chrome", "dwm"]


def test_upper_case_makes_no_other_program():
    pc = Pc()
    pc.rows = [Process(1, 1, 0, MB, "Code"), Process(2, 1, 0, MB, "code")]
    assert [(p.name, p.memory) for p in pc.step().largest] == [("Code", 2 * MB)]


def test_number_used_again_is_another_process():
    pc = Pc()
    pc.rows = [Process(7, 1, 900 * SECOND, MB, "old")]
    pc.step()
    pc.rows = [Process(7, 2, SECOND, MB, "new")]
    assert loads(pc.step().top) == {"new": 0.5}  # all of its time, since it started after the last reading
    pc.rows = [Process(7, 2, 0, MB, "new")]  # never less than nothing
    assert pc.step().top[0].cpu >= 0


def test_process_that_ends_does_not_count_against_the_others():
    pc = Pc(build=(50, 1))
    pc.step()
    assert loads(pc.step(build=(50.4,)).top) == {"build": 0.2}


def test_a_load_is_never_more_than_the_pc():
    pc = Pc(a=(0,))
    pc.step()
    assert pc.step(a=(90,)).top[0].cpu == 1


def test_windows_is_asked_every_two_seconds_at_most():
    pc = Pc(a=(0,))
    for _ in range(10):
        pc.step(1.0)
    assert pc.asked == 5
    pc.watch.choose(0, ())
    pc.step()
    assert pc.asked == 5
    assert pc.watch.programs() is None


def test_after_a_pause_nothing_old_is_shown():
    pc = Pc(pinned=("a",), a=(0,), b=(0,))
    pc.step()
    before = pc.step(a=(1,), b=(1,))
    assert before.top[0].cpu == before.pinned[0].cpu == 0.5
    pc.now += 58  # hidden or asleep
    stale = pc.watch.programs()
    assert (stale.top, stale.largest) == ((), ())
    assert (stale.pinned[0].name, stale.pinned[0].cpu, stale.pinned[0].memory) == ("a", None, None)
    back = pc.step(a=(31,), b=(31,))
    assert loads(back.top) == {"b": None}  # not the average over the pause
    again = pc.step(a=(31.2,), b=(31.2,))
    assert loads(again.top) == {"b": 0.1}
    trace = again.pinned[0].trace
    assert trace[-32] == 0.5
    assert all(math.isnan(v) for v in trace[-31:-1])


def test_failure_is_logged_once_without_names_and_shows_nothing_old(caplog):
    pc = Pc(pinned=("secret",), secret=(0,))
    pc.step()

    def refused():
        raise OSError("refused")

    pc.watch._read = refused
    for _ in range(4):
        programs = pc.step()
    assert programs.pinned[0].memory is None
    assert caplog.text.count("can't be read") == 1
    assert "secret" not in caplog.text + repr(programs)
    pc.watch._read = pc.read
    assert pc.step().pinned[0].memory == 10 * MB


# --- order --------------------------------------------------------------------------------------


def test_close_values_keep_their_places():
    used = {"a": 0.0, "b": 0.0, "c": 0.0}
    pc = Pc(**{name: (s,) for name, s in used.items()})
    pc.step()
    orders = []
    for i in range(12):
        for name, more in {"a": 0.20 + 0.02 * (i % 2), "b": 0.21, "c": 0.02}.items():
            used[name] += more
        orders.append(tuple(p.name for p in pc.step(**{n: (s,) for n, s in used.items()}).top))
    assert len(set(orders)) == 1
    assert orders[0][2] == "c"
    for _ in range(6):
        used["c"] += 1.5
        top = pc.step(**{n: (s,) for n, s in used.items()}).top
    assert top[0].name == "c"


def test_no_name_is_far_below_one_with_less():
    scores = {name: value / 100 for name, value in zip("abcdefgh", (3, 9, 1, 40, 8.9, 2, 2.1, 0), strict=True)}
    for before in itertools.permutations("abcde"):
        chosen = steady(before, scores, 5, 0.001, 0.15)
        assert len(chosen) == len(set(chosen)) == 5
        for above, below in itertools.combinations(chosen, 2):
            assert scores[above] >= scores[below] * 0.85 - 0.001
        assert steady(chosen, scores, 5, 0.001, 0.15) == chosen
    assert steady("xy", scores, 2, 0.001, 0.15) == ["d", "b"]  # those that ended are gone
    assert steady((), {}, 5, 0.001, 0.15) == []


# --- pins ---------------------------------------------------------------------------------------


def test_pinned_program_stays_while_it_does_not_run():
    pc = Pc(pinned=("Blender",), blender=(0,), a=(0,))
    pc.step()
    on = pc.step(blender=(1,), a=(0,))
    assert loads(on.pinned) == {"Blender": 0.5}
    assert [p.name for p in on.top] == ["a"]  # it is not listed twice
    off = pc.step(a=(0,))
    (blender,) = off.pinned
    assert (blender.cpu, blender.memory) == (None, None)
    assert blender.trace[-2] == 0.5
    assert math.isnan(blender.trace[-1])
    again = pc.step(blender=(0.2,), a=(0,)).pinned[0]
    assert again.trace[-3] == 0.5
    assert again.trace[-1] == pytest.approx(0.1)


def test_graphs_keep_five_minutes():
    pc = Pc(pinned=("a",), a=(0,))
    for i in range(KEPT + 20):
        programs = pc.step(a=(i * 0.2,))
    assert len(programs.pinned[0].trace) == KEPT == 150
    assert programs.pinned[0].trace[0] == pytest.approx(0.1)
    pc.step(a=(0,))
    assert programs.pinned[0].trace[-1] == pytest.approx(0.1)  # what was handed out does not change


def test_choosing_answers_at_once():
    pc = Pc(a=(0,), b=(0,))
    pc.step()
    pc.step(a=(1,), b=(0.5,))
    assert pc.watch.choose(5, ("a",))
    programs = pc.watch.programs()
    assert (loads(programs.pinned), loads(programs.top)) == ({"a": 0.5}, {"b": 0.25})
    assert not pc.watch.choose(5, ("a",))
    pc.watch.choose(5, ())
    assert [p.name for p in pc.watch.programs().top] == ["a", "b"]


def test_pinning_and_unpinning():
    config = Config()
    for name in "abcdef":
        config = toggle_pin(config, name)
    assert config.pinned_processes == tuple("abcde")
    assert len(config.pinned_processes) == MAX_PINNED
    assert toggle_pin(config, "C").pinned_processes == tuple("abde")
