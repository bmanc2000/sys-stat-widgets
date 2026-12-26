import dataclasses
import math

import pytest

from sys_stat_widgets.model import CoreKind, GpuAdapter, GpuFigures, History, MemoryModules, Reading, Topology
from sys_stat_widgets.sensors import topology
from sys_stat_widgets.sensors.sampler import DRIVE_SPACE_S, IN_USE_S, NETWORK_ADAPTERS_S, REMOVABLE_SPACE_S, Sampler
from sys_stat_widgets.sensors.system import SystemState, read_system
from sys_stat_widgets.sensors.topology import NetworkAdapter
from tests import fake_pcs
from tests.fake_pcs import DEDICATED, GB, INTEGRATED, SOFTWARE, adapter_memory, core_records, counters, engine


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock()


def start(pc, clock):
    """A sampler that has taken its first sample, so the next one has rates."""
    sampler = Sampler(pc, clock)
    first = sampler.sample()
    clock.now += 1
    return sampler, first


def change(pc, **values):
    pc.samples = [dataclasses.replace(pc.samples[0], **values)]


# --- the recorded PC --------------------------------------------------------------------------


def test_recorded_pc(clock):
    pc = fake_pcs.hybrid_32_threads()
    raw = pc.samples[1]
    sampler, first = start(pc, clock)
    r = sampler.sample()

    kinds = [c.kind for c in sampler.topology.cores]
    assert kinds == [CoreKind.PERFORMANCE] * 8 + [CoreKind.EFFICIENCY] * 16
    assert [len(c.threads) for c in sampler.topology.cores] == [2] * 8 + [1] * 16
    assert first.cpu is None
    assert first.threads == (None,) * 32
    assert first.memory is not None
    assert len(r.threads) == 32
    for (group, number), load in zip(sampler.topology.threads, r.threads, strict=True):
        assert load == pytest.approx(min(max(raw.cpu[f"{group},{number}"] or 0, 0) / 100, 1))
    assert len(r.core_loads(sampler.topology)) == 24
    assert r.gpu.adapter.name.startswith("NVIDIA")
    assert 0 <= r.gpu.usage <= 1
    assert 0 < r.gpu.memory_used < r.gpu.adapter.memory_total
    assert [d.letter for d in r.drives] == ["C", "D", "E", "F"]
    assert all(d.read is not None and d.write is not None and 0 < d.free < d.total for d in r.drives)
    adapter = "Marvell AQtion 10Gbit Network Adapter"
    assert speeds(r) == (raw.net_received[adapter], raw.net_sent[adapter])


# --- processors -------------------------------------------------------------------------------


def test_uniform_cores(clock):
    sampler, _ = start(fake_pcs.four_threads_no_gpu(), clock)
    r = sampler.sample()
    assert not sampler.topology.hybrid
    assert r.threads == (0.1, 0.3, 0.5, 0.7)
    assert r.cpu == pytest.approx(0.4)
    assert r.core_loads(sampler.topology) == pytest.approx((0.2, 0.6))


def test_loads_follow_core_type_when_efficiency_cores_are_numbered_first(clock):
    sampler, _ = start(fake_pcs.hybrid_efficiency_first(), clock)
    r = sampler.sample()
    assert sampler.topology.hybrid
    assert sampler.topology.threads == ((0, 2), (0, 3), (0, 0), (0, 1))
    assert r.threads == (0.8, 0.9, 0.01, 0.02)


@pytest.mark.parametrize("first_number", [(0, 1), (0, 2)])  # (0, 2): not numbered like processor groups
def test_more_than_64_threads(clock, first_number):
    sampler, _ = start(fake_pcs.workstation_128_threads(first_number), clock)
    r = sampler.sample()
    assert len(sampler.topology.cores) == 64
    assert len(r.threads) == 128
    assert r.threads[:2] == (0.0, 0.01)
    assert r.threads[64:66] == (0.5, 0.51)
    assert len(r.core_loads(sampler.topology)) == 64


def test_one_core_with_threads_in_two_groups():
    pc = fake_pcs.FakePc(core_data=core_records((0, {0: 1, 1: 1 << 63})))
    assert pc.cores()[0].threads == ((0, 0), (1, 63))


def test_three_efficiency_classes_have_one_performance_class():
    pc = fake_pcs.FakePc(core_data=core_records((0, {0: 1}), (1, {0: 2}), (2, {0: 4})))
    assert [c.kind for c in pc.cores()] == [CoreKind.PERFORMANCE, CoreKind.EFFICIENCY, CoreKind.EFFICIENCY]


@pytest.mark.parametrize("data", [b"", b"\0" * 8, core_records((0, {0: 1}))[:6]])
def test_unusable_core_data_gives_no_cores(data):
    assert fake_pcs.FakePc(core_data=data).cores() == ()


def test_thread_loads_are_limited_and_an_invalid_one_is_zero(clock):
    pc = fake_pcs.four_threads_no_gpu()
    sampler, _ = start(pc, clock)
    change(pc, cpu={"0,0": None, "0,1": 104.0, "0,2": -2.0, "0,3": 50.0})
    assert sampler.sample().threads == (0.0, 1.0, 0.0, 0.5)


def test_no_valid_thread_at_all_is_unknown(clock):
    pc = fake_pcs.four_threads_no_gpu()
    sampler, _ = start(pc, clock)
    for cpu in (None, {}, dict.fromkeys(("0,0", "0,1", "0,2", "0,3"))):
        change(pc, cpu=cpu)
        r = sampler.sample()
        assert r.cpu is None
        assert r.threads == (None,) * 4
        clock.now += 1


# --- rates ------------------------------------------------------------------------------------


def test_first_sample_has_no_rates(clock):
    _, first = start(fake_pcs.two_gpus(), clock)
    assert first.cpu is None
    assert first.network is None
    assert first.gpu.usage is None
    assert first.gpu.memory_used == 5 * GB
    assert (first.drives[0].read, first.drives[0].write) == (None, None)
    assert first.drives[0].free == 200 * GB


@pytest.mark.parametrize("gap", [6, 3600, 0, -5])
def test_rates_are_unknown_after_a_pause(clock, gap):
    sampler, _ = start(fake_pcs.two_gpus(), clock)
    assert sampler.sample().cpu is not None
    clock.now += gap
    r = sampler.sample()
    assert r.cpu is None
    assert r.network is None
    assert r.gpu.usage is None
    clock.now += 1
    assert sampler.sample().cpu is not None


def test_failed_collection_does_not_count_as_a_sample(clock):
    pc = fake_pcs.two_gpus()
    good = pc.samples[0]
    sampler = Sampler(pc, clock)

    def network(counters):
        pc.samples = [counters]
        clock.now += 1
        return sampler.sample().network

    assert network(None) is None
    assert network(good) is None  # still the first one
    assert network(None) is None
    assert network(good) is not None  # rates over the two seconds since the last good one


def test_one_failed_reading_leaves_the_others(clock):
    pc = fake_pcs.two_gpus()
    sampler, _ = start(pc, clock)
    change(pc, gpu_engines=None, disk_read=None, net_sent=None)
    pc.memory_now = None
    r = sampler.sample()
    assert r.memory is None
    assert r.gpu.usage is None
    assert r.gpu.memory_used is not None
    assert r.drives[0].read is None
    assert r.drives[0].write == 2000.0
    assert r.network is None
    assert r.cpu is not None


# --- graphics cards ---------------------------------------------------------------------------


def test_no_gpu(clock):
    sampler, first = start(fake_pcs.four_threads_no_gpu(), clock)
    r = sampler.sample()
    assert first.gpu is None
    assert r.gpu is None
    assert r.gpus == ()


def test_gpu_usage_is_the_busiest_engine_summed_over_processes(clock):
    sampler, _ = start(fake_pcs.two_gpus(), clock)
    r = sampler.sample()
    assert [(g.adapter.name, g.usage) for g in r.gpus] == [("Integrated", 0.05), ("Dedicated", 0.6)]
    assert r.gpu.adapter == DEDICATED


def test_shown_gpu_follows_lasting_load_but_not_a_short_burst(clock):
    pc = fake_pcs.two_gpus(integrated=0, dedicated=50)
    sampler, _ = start(pc, clock)

    def shown(integrated, dedicated):
        change(pc, gpu_engines={engine(1, INTEGRATED.luid, 0): integrated, engine(1, DEDICATED.luid, 0): dedicated})
        clock.now += 1
        return sampler.sample().gpu.adapter

    for _ in range(10):
        assert shown(0.0, 50.0) == DEDICATED
    assert shown(90.0, 0.0) == DEDICATED
    assert [shown(90.0, 0.0) for _ in range(5)][-1] == INTEGRATED


def test_idle_gpus_show_the_one_with_most_memory(clock):
    sampler, first = start(fake_pcs.two_gpus(0.0, 0.0), clock)
    assert first.gpu.adapter == DEDICATED
    assert sampler.sample().gpu.usage == 0.2  # the video decoder


def test_pinned_gpu(clock):
    sampler, _ = start(fake_pcs.two_gpus(), clock)
    sampler.pinned_gpu = "Integrated"
    assert sampler.sample().gpu.adapter == INTEGRATED
    sampler.pinned_gpu = "No longer here"
    clock.now += 1
    assert sampler.sample().gpu.adapter == DEDICATED


def test_graphics_cards_are_listed_again_when_one_restarts(clock):
    pc = fake_pcs.two_gpus()
    sampler, _ = start(pc, clock)
    sampler.sample()
    assert pc.gpu_reads == 1  # the software renderer's unknown LUID does not cause repeated reads
    new = GpuAdapter(0xCAFE, "Dedicated", 12 * GB)
    pc.gpu_list = [new]
    change(pc, gpu_memory={adapter_memory(new.luid): 1.0}, gpu_engines={engine(1, new.luid, 0): 30.0})
    for _ in range(3):
        clock.now += 1
        r = sampler.sample()
    assert pc.gpu_reads == 2
    assert sampler.topology.gpus == (new,)
    assert r.gpu.usage == 0.3


def test_graphics_card_that_windows_lists_late_is_found(clock):
    pc = fake_pcs.two_gpus()
    pc.gpu_list = [INTEGRATED, SOFTWARE]
    sampler, _ = start(pc, clock)
    assert pc.gpu_reads == 2  # the first sample already compares with the list
    reads = []
    for second in range(1, 61):
        before = pc.gpu_reads
        sampler.sample()
        if pc.gpu_reads > before:
            reads.append(second)
        clock.now += 1
    assert reads == [5, 15, 35]
    pc.gpu_list = [INTEGRATED, DEDICATED, SOFTWARE]
    for _ in range(40):
        sampler.sample()
        clock.now += 1
    assert sampler.topology.gpus == (INTEGRATED, DEDICATED)
    count = pc.gpu_reads
    clock.now += 1000
    sampler.sample()
    assert pc.gpu_reads == count


def test_graphics_card_sharing_main_memory_counts_both_kinds(clock):
    pc = fake_pcs.two_gpus()
    sampler, _ = start(pc, clock)
    r = sampler.sample()
    assert [g.memory_used for g in r.gpus] == [2 * GB + 1000, 5 * GB]
    change(pc, gpu_shared=None)
    clock.now += 1
    assert [g.memory_used for g in sampler.sample().gpus] == [None, 5 * GB]


# --- drives -----------------------------------------------------------------------------------


def test_drives_appear_and_disappear(clock):
    pc = fake_pcs.four_threads_no_gpu()
    sampler, _ = start(pc, clock)
    pc.space["E"] = (64 * GB, 60 * GB)
    r = sampler.sample()
    assert [d.letter for d in r.drives] == ["C", "E"]
    assert r.drives[1].read is None  # no counter yet
    change(pc, disk_read={"C:": 1.0, "E:": 7.0})
    clock.now += 1
    assert sampler.sample().drives[1].read == 7.0
    del pc.space["E"]
    clock.now += 1
    assert [d.letter for d in sampler.sample().drives] == ["C"]


def test_drives_without_readable_space_are_left_out(clock):
    pc = fake_pcs.four_threads_no_gpu()
    pc.space["Z"] = None
    _, first = start(pc, clock)
    assert [d.letter for d in first.drives] == ["C"]


def test_drive_space_is_read_every_30_seconds(clock):
    pc = fake_pcs.four_threads_no_gpu()
    sampler, _ = start(pc, clock)
    pc.space["C"] = (500 * GB, 1 * GB)
    assert sampler.sample().drives[0].free == 200 * GB
    clock.now += DRIVE_SPACE_S
    assert sampler.sample().drives[0].free == 1 * GB
    assert pc.space_reads == 2


def test_removable_drives_are_read_more_often(clock):
    pc = fake_pcs.four_threads_no_gpu()
    pc.removable_letters = "E"
    pc.space["E"] = None  # an empty card reader
    sampler, _ = start(pc, clock)
    pc.space |= {"C": (500 * GB, 1 * GB), "E": (64 * GB, 60 * GB)}
    clock.now += REMOVABLE_SPACE_S
    assert [(d.letter, d.free) for d in sampler.sample().drives] == [("C", 200 * GB), ("E", 60 * GB)]
    pc.space["E"] = None
    clock.now += REMOVABLE_SPACE_S
    assert [d.letter for d in sampler.sample().drives] == ["C"]


# --- network ----------------------------------------------------------------------------------

WIFI, LAN = "Intel(R) Wi-Fi 6E/7 #2", "Ethernet"


def speeds(reading):
    return reading.network.down, reading.network.up


def network_pc(wifi=True, lan=True):
    pc = fake_pcs.four_threads_no_gpu()
    pc.network = [NetworkAdapter(WIFI, wifi), NetworkAdapter(LAN, lan)]
    change(
        pc,
        net_received={"Intel[R] Wi-Fi 6E_7 _2": 100.0, "Ethernet": 10.0, "VPN": 100.0},
        net_sent={"Intel[R] Wi-Fi 6E_7 _2": 20.0, "Ethernet": 2.0, "VPN": 20.0},
    )
    return pc


@pytest.mark.parametrize(
    ("connected", "expected"),
    [
        ((True, True), (110.0, 22.0)),
        ((True, False), (100.0, 20.0)),
        ((False, False), (0.0, 0.0)),
    ],
)
def test_network_adds_up_connected_physical_adapters(clock, connected, expected):
    sampler, _ = start(network_pc(*connected), clock)
    assert speeds(sampler.sample()) == expected


def test_pinned_network_adapter(clock):
    sampler, _ = start(network_pc(), clock)
    sampler.pinned_network = LAN
    assert speeds(sampler.sample()) == (10.0, 2.0)
    sampler.pinned_network = "Unplugged USB adapter"
    clock.now += 1
    assert sampler.sample().network is None


def test_connected_adapter_without_a_counter_is_unknown(clock):
    pc = network_pc()
    pc.network = [NetworkAdapter("Something else", True)]
    sampler, _ = start(pc, clock)
    assert sampler.sample().network is None


def test_network_change_is_noticed(clock):
    pc = network_pc(wifi=False)
    sampler, _ = start(pc, clock)
    pc.network[0] = NetworkAdapter(WIFI, True)
    clock.now += NETWORK_ADAPTERS_S
    sampler.sample()
    clock.now += 1
    assert speeds(sampler.sample()) == (110.0, 22.0)
    assert pc.network_reads == 2


# --- model ------------------------------------------------------------------------------------


def test_history_keeps_one_minute():
    history = History()
    assert history.latest is None
    for t in range(100):
        history = history.add(Reading(time=float(t)))
    assert len(history.readings) == 60
    assert history.latest.time == 99
    assert [r.time for r in history.add(Reading(time=150.0)).readings] == [*range(91, 100), 150]


def test_history_starts_again_if_the_clock_goes_back():
    history = History().add(Reading(time=50.0)).add(Reading(time=1.0))
    assert [r.time for r in history.readings] == [1.0]


def test_core_loads_without_readings():
    topology = Topology(fake_pcs.four_threads_no_gpu().cores())
    assert Reading(time=0).core_loads(topology) == (None, None)


def test_close(clock):
    pc = fake_pcs.four_threads_no_gpu()
    Sampler(pc, clock).close()
    assert pc.closed


def test_totals_are_not_taken_for_threads(clock):
    pc = fake_pcs.four_threads_no_gpu()
    pc.samples = [counters({"0,0": 0.0, "0,1": 0.0, "0,2": 0.0, "0,3": 0.0})]
    sampler, _ = start(pc, clock)
    assert sampler.sample().cpu == 0


@pytest.mark.parametrize("broken", ["counters", "memory", "drive_letters", "network_adapters", "gpus"])
def test_one_reading_that_raises_leaves_the_others_and_its_gadget(clock, broken, caplog):
    pc = fake_pcs.two_gpus()
    sampler, first = start(pc, clock)

    def fail(*_):
        raise RuntimeError("driver gone")

    setattr(pc, broken, fail)
    if broken == "gpus":
        change(pc, gpu_memory={adapter_memory(0x77): 1.0})  # makes it list them again
    clock.now += NETWORK_ADAPTERS_S
    sampler.sample()
    clock.now += 1
    r = sampler.sample()
    assert [d.letter for d in r.drives] == [d.letter for d in first.drives]
    assert (r.memory is None) == (broken == "memory")
    assert (r.cpu is None) == (broken == "counters")
    assert (r.network is None) == (broken in ("counters", "network_adapters"))
    assert r.gpu is not None
    assert caplog.text.count("driver gone") <= 2  # once, and in the traceback
    delattr(pc, broken)
    clock.now += 1
    sampler.sample()
    assert not sampler._failing


# --- the figures of Wide ----------------------------------------------------------------------


def test_figures_of_the_pc(clock):
    pc = fake_pcs.two_gpus()
    pc.system_now = SystemState(processes=312, committed=38 * GB, commit_limit=70 * GB, up_time=99.0)
    change(pc, cpu_mhz={"_Total": 4617.0}, memory_free={"": 3.0 * GB}, disk_idle={"C:": 88.0, "_Total": 1.0})
    sampler, first = start(pc, clock)
    r = sampler.sample()
    assert first.clock is None  # a rate
    assert (r.clock, r.processes, r.up_time) == (4617e6, 312, 99.0)
    assert (r.memory.free, r.memory.committed, r.memory.commit_limit) == (3 * GB, 38 * GB, 70 * GB)
    assert next(d.busy for d in r.drives if d.letter == "C") == pytest.approx(0.12)


def test_figures_windows_does_not_give_are_unknown(clock):
    sampler, _ = start(fake_pcs.two_gpus(), clock)
    r = sampler.sample()
    assert r.clock is r.processes is r.up_time is r.memory.free is r.memory.committed is None
    assert all(d.busy is None for d in r.drives)


def test_empty_memory_is_never_more_than_is_not_used(clock):
    pc = fake_pcs.two_gpus()
    change(pc, memory_free={"": 1e15})
    r = start(pc, clock)[0].sample()
    assert r.memory.free == r.memory.total - r.memory.used


def test_engines_people_know(clock):
    pc = fake_pcs.two_gpus()
    change(
        pc,
        gpu_engines={
            engine(1, 0xBEEF, 0): 20.0,
            engine(2, 0xBEEF, 0): 5.0,
            engine(1, 0xBEEF, 1): 11.0,
            engine(1, 0xBEEF, 2, "VideoDecode"): 4.0,
            engine(1, 0xBEEF, 3, "VideoEncode"): 0.0,
            engine(1, 0xBEEF, 4, "Copy"): 90.0,
            engine(1, 0x1_0000_ABCD, 1, "Video Codec 0"): 7.0,
        },
    )
    integrated, dedicated = start(pc, clock)[0].sample().gpus
    assert dict(dedicated.engines) == {"3D": 0.25, "Decode": 0.04, "Copy": 0.9}
    assert dict(integrated.engines) == {"Video": 0.07}


def test_new_figures_of_memory(clock):
    pc = fake_pcs.two_gpus()
    pc.system_now = SystemState(1, 38 * GB, 70 * GB, 9.0, kernel=2 * GB, page_size=4096)
    pc.modules = MemoryModules("DDR5", 4800)
    change(pc, memory_modified={"": 1.0 * GB}, memory_pages={"": 256.0})
    sampler, _ = start(pc, clock)
    m = sampler.sample().memory
    assert (m.modified, m.paging, m.kernel) == (GB, 2**20, 2 * GB)
    assert sampler.topology.modules == MemoryModules("DDR5", 4800)


# --- what a graphics card says about itself ---------------------------------------------------

HOT = GpuFigures(temperature=60, hottest=90, clock=2e9, power=0.5, fan=0)


def one_gpu():
    pc = fake_pcs.two_gpus()
    pc.gpu_list = [DEDICATED, SOFTWARE]
    pc.figures = {DEDICATED.luid: HOT}
    return pc


def test_figures_are_read_only_while_wanted_and_every_other_second(clock):
    pc = one_gpu()
    sampler, _ = start(pc, clock)
    assert sampler.sample().gpu.figures is None
    assert pc.figure_reads == []
    sampler.gpu_figures = True
    for _ in range(6):
        clock.now += 1
        assert sampler.sample().gpu.figures == HOT
    assert pc.figure_reads == [DEDICATED.luid] * 3


def test_a_figure_that_is_gone_is_unknown_rather_than_left_out(clock):
    pc = one_gpu()
    sampler, _ = start(pc, clock)
    sampler.gpu_figures = True
    sampler.sample()
    pc.figures = {DEDICATED.luid: dataclasses.replace(HOT, clock=None)}
    clock.now += 5
    figures = sampler.sample().gpu.figures
    assert math.isnan(figures.clock)
    assert (figures.temperature, figures.memory_clock) == (60, None)


def test_failure_of_the_figures_leaves_the_card(clock, caplog):
    pc = one_gpu()
    pc.gpu_figures = lambda _luid: 1 / 0
    sampler, _ = start(pc, clock)
    sampler.gpu_figures = True
    gpu = sampler.sample().gpu
    assert (gpu.figures, gpu.usage) == (GpuFigures(), 0.6)


def test_a_card_that_can_sleep_is_not_asked_while_it_does_nothing(clock):
    pc = fake_pcs.two_gpus(dedicated=0.0)
    pc.samples[0].gpu_engines[engine(11, DEDICATED.luid, 5, "VideoDecode")] = 0.0
    pc.figures = {DEDICATED.luid: HOT, INTEGRATED.luid: GpuFigures(clock=1e9)}
    sampler, _ = start(pc, clock)
    sampler.gpu_figures = True
    sampler.pinned_gpu = "Dedicated"
    for _ in range(5):
        clock.now += 1
        assert sampler.sample().gpu.figures is None  # not asked, which is not the same as giving nothing
    assert pc.figure_reads == []
    pc.samples[0].gpu_engines[engine(10, DEDICATED.luid, 0)] = 30.0  # it works now
    clock.now += 1
    assert sampler.sample().gpu.figures == HOT
    pc.samples[0].gpu_engines[engine(10, DEDICATED.luid, 0)] = 0.0
    clock.now += IN_USE_S + 1
    asked = len(pc.figure_reads)
    figures = sampler.sample().gpu.figures
    assert math.isnan(figures.temperature)
    assert len(pc.figure_reads) == asked
    sampler.pinned_gpu = "Integrated"  # it draws the desktop, so it is awake anyway
    clock.now += 1
    assert sampler.sample().gpu.figures.clock == 1e9


def adapter(name, received=None, sent=None, connected=True, kind="Ethernet", link=10**9):
    return NetworkAdapter(name, connected, kind, link, received, sent)


def test_traffic_since_the_app_started(clock):
    pc = network_pc()
    pc.network = [adapter(WIFI, 5000, 500, kind="Wi-Fi"), adapter(LAN, 100, 10)]
    sampler, _ = start(pc, clock)
    n = sampler.sample().network
    assert (n.adapters, n.link, n.total) == (("Wi-Fi", "Ethernet"), None, (0, 0))
    for received, total in ((400, 300), (50, 350), (60, 360)):  # the second time it started again from zero
        pc.network[1] = adapter(LAN, received, 10)
        clock.now += NETWORK_ADAPTERS_S
        n = sampler.sample().network
        assert n is None or n.total == (total, 0)
    sampler.pinned_network = LAN
    clock.now += 1
    n = sampler.sample().network
    assert (n.adapters, n.link, n.total) == (("Ethernet",), 10**9, (360, 0))
    pc.network = [adapter(WIFI, 5000, 500, connected=False)]
    sampler.pinned_network = ""
    clock.now += NETWORK_ADAPTERS_S
    sampler.sample()
    clock.now += 1
    n = sampler.sample().network
    assert (n.adapters, n.link, n.total) == ((), None, (360, 0))  # what an unplugged one did still counts


def test_peaks_stay(clock):
    pc = network_pc(wifi=False)
    sampler, _ = start(pc, clock)
    peaks = []
    for down, up in ((10, 2), (70, 1), (5, 9)):
        change(pc, net_received={"Ethernet": float(down)}, net_sent={"Ethernet": float(up)})
        peaks.append(sampler.sample().network.peak)
        clock.now += 1
    assert peaks == [(10, 2), (70, 2), (70, 9)]


def test_names_of_adapters_and_networks_are_not_in_a_reading(clock):
    pc = network_pc()
    pc.network = [adapter(WIFI, 5, 5, kind="Wi-Fi")]
    assert WIFI not in repr(start(pc, clock)[0].sample().network)


@pytest.mark.parametrize(
    ("kind", "medium", "speed", "expected"),
    [
        (6, 14, 10**9, ("Ethernet", 10**9)),
        (71, 9, 866 * 10**6, ("Wi-Fi", 866 * 10**6)),
        (6, 10, 3 * 10**6, ("Bluetooth", 3 * 10**6)),
        (243, 0, 2**64 - 1, ("Mobile", None)),
        (1, 0, 0, ("Other", None)),
    ],
)
def test_adapter_is_described_by_its_kind(kind, medium, speed, expected):
    row = topology._IfRow2(Type=kind, PhysicalMediumType=medium, ReceiveLinkSpeed=speed, OperStatus=1)
    row.Counters[0], row.Counters[9] = 7, 8
    a = topology.describe_adapter(row)
    assert (a.kind, a.link) == expected
    assert (a.connected, a.received, a.sent) == (True, 7, 8)


def test_real_state_of_the_pc():
    state = read_system()
    assert state.processes > 10
    assert 0 < state.committed <= state.commit_limit
    assert state.up_time > 0


def test_cards_can_sleep_beside_another_even_if_none_is_known_to_share_memory(clock):
    pc = fake_pcs.two_gpus(dedicated=0.0)
    pc.samples[0].gpu_engines[engine(11, DEDICATED.luid, 5, "VideoDecode")] = 0.0
    pc.gpu_list = [dataclasses.replace(INTEGRATED, shares_memory=False), DEDICATED, SOFTWARE]
    pc.figures = {DEDICATED.luid: HOT}
    sampler, _ = start(pc, clock)
    sampler.gpu_figures = True
    sampler.pinned_gpu = "Dedicated"
    for _ in range(3):
        clock.now += 1
        assert sampler.sample().gpu.figures is None
    assert pc.figure_reads == []


def test_only_card_of_a_pc_is_asked_while_it_does_nothing(clock):
    pc = one_gpu()
    pc.samples[0] = dataclasses.replace(pc.samples[0], gpu_engines={engine(10, DEDICATED.luid, 0): 0.0})
    sampler, _ = start(pc, clock)
    sampler.gpu_figures = True
    clock.now += IN_USE_S + 1
    assert sampler.sample().gpu.figures == HOT


def test_other_cards_say_which_figures_they_have_given(clock):
    pc = fake_pcs.two_gpus()
    pc.figures = {DEDICATED.luid: HOT, INTEGRATED.luid: GpuFigures(clock=1e9)}
    sampler, _ = start(pc, clock)
    sampler.gpu_figures = True
    sampler.pinned_gpu = "Integrated"
    reading = sampler.sample()
    assert [g.figures for g in reading.gpus] == [GpuFigures(clock=1e9), None]
    sampler.pinned_gpu = "Dedicated"
    clock.now += 1
    reading = sampler.sample()
    assert reading.gpus[1] is reading.gpu
    sampler.pinned_gpu = "Integrated"
    clock.now += 1
    figures = sampler.sample().gpus[1].figures
    assert math.isnan(figures.temperature)
    assert figures.memory_clock is None  # that one it never gave


def test_main_memory_of_a_card_missing_in_one_sample(clock):
    pc = fake_pcs.two_gpus()
    sampler, _ = start(pc, clock)
    assert [g.shared for g in sampler.sample().gpus] == [None, GB]
    change(pc, gpu_shared=None)
    clock.now += 1
    integrated, dedicated = sampler.sample().gpus
    assert integrated.shared is None
    assert math.isnan(dedicated.shared)
    never, _ = start(pc, clock)
    assert never.sample().gpus[1].shared is None


FIGURES = {"memory_free": {"": 4.0 * GB}, "memory_modified": {"": 1.0 * GB}}


def test_figures_of_the_memory_that_this_pc_gives(clock):
    pc = fake_pcs.two_gpus()
    change(pc, **FIGURES, memory_pages={"": 100.0})
    pc.system_now = SystemState(1, 38 * GB, 70 * GB, 9.0)
    whole = pc.samples[0]
    sampler, first = start(pc, clock)
    assert first.memory.paging is None
    assert "paging" in first.memory_gives  # it is only a second away
    known = sampler.sample()
    assert known.memory.paging > 0
    pc.samples = [dataclasses.replace(whole, memory_free=None, memory_modified=None, memory_pages=None)]
    clock.now += 1
    missing = sampler.sample()
    assert (missing.memory.free, missing.memory.paging) == (None, None)
    assert missing.memory_gives == known.memory_gives >= {"free", "modified", "paging"}


def test_paging_that_windows_does_not_count_is_given_up(clock):
    pc = fake_pcs.two_gpus()
    change(pc, **FIGURES)
    sampler, _ = start(pc, clock)
    given = []
    for _ in range(4):
        given.append("paging" in sampler.sample().memory_gives)
        clock.now += 1
    assert given[-1] is False
    assert given == sorted(given, reverse=True)
