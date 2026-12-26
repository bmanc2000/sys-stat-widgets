import math
import tracemalloc

import pytest

from sys_stat_widgets import history
from sys_stat_widgets.history import SECONDS, Trace, highest
from sys_stat_widgets.model import Gpu, Network, Reading, Topology
from tests import fake_pcs

FOUR = Topology(fake_pcs.four_threads_no_gpu().cores())


def known(values):
    """With None for what is not known, as NaN is not equal to itself."""
    return [None if math.isnan(v) else round(v, 4) for v in values]


def test_one_value_a_second():
    trace = Trace()
    for t, load in ((10.0, 0.1), (11.02, 0.2), (11.99, 0.3)):
        trace.add(Reading(time=t, cpu=load, threads=(load, 0, 1, 1), network=Network(125_000, 250_000)), FOUR)
    assert known(trace.last(history.CPU, 5)) == [None, None, 0.1, 0.2, 0.3]
    assert known(trace.last(history.core(0), 2)) == [0.1, 0.15]
    assert known(trace.last(history.core(1), 1)) == [1]
    assert known(trace.last(history.DOWNLOAD, 1)) == [1]
    assert known(trace.last(history.UPLOAD, 1)) == [2]
    assert len(trace.last(history.CPU, SECONDS)) == SECONDS


@pytest.mark.parametrize(("pause", "before"), [(1, 1), (4, 4), (299, 299), (300, None), (90_000, None)])
def test_pauses_stay_gaps(pause, before):
    trace = Trace()
    trace.add(Reading(time=0, cpu=0.5), FOUR)
    trace.add(Reading(time=pause, cpu=0.7), FOUR)
    values = known(trace.last(history.CPU, SECONDS))
    assert values[-1] == 0.7
    assert [SECONDS - 1 - i for i, v in enumerate(values[:-1]) if v is not None] == ([before] if before else [])


def test_only_five_minutes_are_kept():
    trace = Trace()
    for t in range(700):
        trace.add(Reading(time=t, cpu=t / 1000), FOUR)
    assert known(trace.last(history.CPU, SECONDS)) == [round(t / 1000, 4) for t in range(400, 700)]


def test_unknown_readings_are_gaps():
    trace = Trace()
    trace.add(Reading(time=1, cpu=0.5), FOUR)
    trace.add(Reading(time=2), FOUR)
    assert known(trace.last(history.CPU, 2)) == [0.5, None]
    assert known(trace.last("nonsense", 2)) == [None, None]
    assert highest(trace.last(history.CPU, 9)) == 0.5
    assert highest(trace.last(history.DOWNLOAD, 9)) is None


def test_each_graphics_card_has_a_history_of_its_own():
    a, b = fake_pcs.INTEGRATED, fake_pcs.DEDICATED
    both = Topology(FOUR.cores, (a, b))
    trace = Trace()
    for t in range(2):
        gpus = (Gpu(a, 0.1, None), Gpu(b, 0.8, b.memory_total // 4))
        trace.add(Reading(time=t, gpu=gpus[t], gpus=gpus), both)
    assert known(trace.last(history.gpu(a.luid), 2)) == [0.1, 0.1]
    assert known(trace.last(history.gpu(b.luid), 2)) == [0.8, 0.8]
    assert known(trace.last(history.gpu_memory(a.luid), 1)) == [None]
    assert known(trace.last(history.gpu_memory(b.luid), 1)) == [0.25]
    trace.add(Reading(time=2), both)  # a sample that failed
    assert known(trace.last(history.gpu(b.luid), 2)) == [0.8, None]
    trace.add(Reading(time=3), Topology(FOUR.cores, (a,)))
    assert known(trace.last(history.gpu(b.luid), 4)) == [None] * 4


def test_size_does_not_grow():
    pc = fake_pcs.hybrid_32_threads()
    topology = Topology(pc.cores(), tuple(pc.gpu_list[:1]))
    trace = Trace()
    trace.add(Reading(time=0, threads=(0.5,) * 32), topology)
    assert trace.size == (24 + 6) * SECONDS * 4 == 36_000
    tracemalloc.start()
    for t in range(1, 400):
        trace.add(Reading(time=t, threads=(0.5,) * 32), topology)
    grown, _ = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert trace.size == 36_000
    assert grown < 20_000
