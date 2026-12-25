"""scripts/perf.py measures this very process."""

import importlib.util
import os
from pathlib import Path

import pytest


@pytest.fixture(scope="module")
def perf():
    path = Path(__file__).parent.parent / "scripts" / "perf.py"
    spec = importlib.util.spec_from_file_location("perf", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_state_of_a_process(perf):
    s = perf.state(os.getpid())
    assert s.cpu_s > 0
    assert 0 < s.private_working_set < s.working_set < 4096
    assert s.handles > 10
    with pytest.raises(OSError, match=r"."):
        perf.state(0)


def test_process_tree(perf):
    assert perf.process_tree(os.getpid())[0] == os.getpid()
    assert os.getpid() in perf.process_tree(os.getppid())
