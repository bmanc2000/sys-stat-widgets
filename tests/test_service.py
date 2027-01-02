import dataclasses
import math
from datetime import UTC, datetime
from pathlib import Path

import pytest
from PySide6.QtCore import QFileSystemWatcher

from sys_stat_widgets import paths
from sys_stat_widgets.claude.view import empty_view
from sys_stat_widgets.config import Config, Edge, StripConfig, retry
from sys_stat_widgets.model import GpuFigures
from sys_stat_widgets.processes import ProcessWatch
from sys_stat_widgets.sensors.processes import Process
from sys_stat_widgets.sensors.sampler import Sampler
from sys_stat_widgets.sensors.system import SystemState
from sys_stat_widgets.service import SamplerService, Settings, _until_next_second
from sys_stat_widgets.win32.localtime import local_now
from tests import fake_pcs


@pytest.fixture
def service(qtbot, request):
    pc = getattr(request, "param", fake_pcs.two_gpus)()
    s = SamplerService(Sampler(pc))
    s.pc = pc
    yield s
    s.close()


def test_first_view_comes_at_once_and_then_every_second(service, qtbot):
    views = []
    service.updated.connect(views.append)
    service.start()
    assert len(views) == 1
    assert views[0].reading.memory is not None
    service.start()  # already running
    assert len(views) == 1
    qtbot.waitUntil(lambda: len(views) == 2, timeout=1500)
    assert views[1].reading.cpu is not None
    assert views[1].now.microsecond < 500_000


def test_nothing_is_sampled_while_stopped(service, qtbot):
    views = []
    service.updated.connect(views.append)
    service.start()
    service.stop()
    assert not service.running
    qtbot.wait(1200)
    assert len(views) == 1


def test_failed_sample_shows_unknown_values_and_goes_on(service, monkeypatch, caplog):
    views = []
    service.updated.connect(views.append)
    service.start()

    def fail():
        raise RuntimeError("driver gone")

    monkeypatch.setattr(service._sampler, "sample", fail)
    service._tick()
    service._tick()
    assert views[-1].reading.memory is None
    assert caplog.text.count("Taking a sample failed") == 1
    assert service.running


def test_settings_reach_the_sampler(service):
    service.set_config(Config(gpu="Integrated", network="LAN", drives=("D",), strips=(StripConfig(),)))
    views = []
    service.updated.connect(views.append)
    service.start()
    assert views[0].reading.gpu.adapter.name == "Integrated"
    assert views[0].drive_letters == ("D",)


def one_gpu():
    pc = fake_pcs.two_gpus()
    pc.gpu_list = [fake_pcs.DEDICATED]
    pc.figures = {fake_pcs.DEDICATED.luid: GpuFigures(temperature=50)}
    return pc


@pytest.mark.parametrize("service", [one_gpu], indirect=True)
def test_figures_of_the_graphics_card_are_read_while_somebody_shows_them(service, qtbot):
    views = []
    service.updated.connect(views.append)
    service.start()
    assert views[-1].reading.gpu.figures is None
    service.watch_gpu("a", True)
    service.watch_gpu("b", True)
    qtbot.waitUntil(lambda: len(views) == 2, timeout=500)  # sooner than the next sample
    assert views[-1].reading.gpu.figures == GpuFigures(temperature=50)
    assert views[-1].reading.time == views[0].reading.time
    service.watch_gpu("a", False)
    assert service._sampler.gpu_figures
    service.watch_gpu("b", False)
    assert not service._sampler.gpu_figures


@pytest.mark.parametrize("service", [one_gpu], indirect=True)
def test_a_failed_sample_keeps_the_places_of_the_figures(service, monkeypatch):
    service.watch_gpu("a", True)
    views = []
    service.updated.connect(views.append)
    service.start()
    monkeypatch.setattr(service._sampler, "sample", lambda: 1 / 0)
    service._tick()
    gpu = views[-1].reading.gpu
    assert gpu.usage is None
    assert math.isnan(gpu.figures.temperature)
    assert gpu.figures.clock is None


@pytest.mark.parametrize("service", [fake_pcs.two_gpus], indirect=True)
def test_a_failed_sample_keeps_what_the_pc_gives(service, monkeypatch):
    views = []
    service.updated.connect(views.append)
    service.pc.system_now = SystemState(1, 38 * fake_pcs.GB, 70 * fake_pcs.GB, 9.0)
    service.start()
    before = views[-1].reading
    assert before.memory_gives == {"committed"}
    monkeypatch.setattr(service._sampler, "sample", lambda: 1 / 0)
    service._tick()
    now = views[-1].reading
    assert now.memory_gives == before.memory_gives
    assert [g.adapter for g in now.gpus] == [g.adapter for g in before.gpus]
    assert now.gpus[0].shared is None
    assert math.isnan(now.gpus[1].shared)


def test_colors_that_are_only_tried(service):
    views = []
    service.updated.connect(views.append)
    service.set_config(Config(color_by_load=True))
    service.start()
    service.try_colors({"color_high": "#00ff00"})
    service.set_config(Config(color_by_load=True, gpu="Integrated"))  # another change meanwhile
    assert views[-1].colors.pair == ("#4fb3ff", "#00ff00")
    service.try_colors({})
    assert views[-1].colors.pair == ("#4fb3ff", "#ff5a4f")


def test_colors_of_claudes_limits(service):
    views = []
    service.updated.connect(views.append)
    service.start()
    service.set_claude(empty_view(datetime.now(UTC)))
    assert views[-1].claude.limit_colors == ("#4fb3ff", "#ff5a4f")
    shown = views[-1].claude
    service._tick()
    assert views[-1].claude is shown  # so its drawings are kept
    service.try_colors({"claude_color_high": "#00ff00"})
    assert views[-1].claude.limit_colors == ("#4fb3ff", "#00ff00")
    service.try_colors({})
    assert views[-1].claude == shown
    service.set_config(Config(claude_color_by_load=False))
    assert views[-1].claude.limit_colors is None
    assert views[-1].colors is None  # those of the other gadgets are not touched


def test_colors_apply_at_once(service):
    views = []
    service.updated.connect(views.append)
    service.set_config(Config(color_by_load=True))
    assert views == []  # it does not run yet
    service.start()
    assert views[-1].colors.pair == ("#4fb3ff", "#ff5a4f")
    service.set_config(Config(color_by_load=True, color_low="#000000"))
    assert [v.colors.pair.low for v in views] == ["#4fb3ff", "#000000"]
    service.set_config(Config(color_by_load=True, color_low="#000000", gpu="Integrated"))
    assert len(views) == 2
    service.set_config(Config())
    assert views[-1].colors is None


@pytest.mark.parametrize(("ms", "wait"), [(0, 1060), (60, 1000), (999, 61)])
def test_ticks_come_just_after_the_full_second(ms, wait):
    assert _until_next_second(datetime(2026, 1, 1, 0, 0, 0, ms * 1000)) == wait  # noqa: DTZ001


def test_local_time_is_the_pcs():
    assert abs((local_now() - datetime.now()).total_seconds()) < 2  # noqa: DTZ005


def test_edits_by_hand_are_applied(qtbot):
    settings = Settings(delay_ms=20)
    settings.save()
    path = paths.config_path()
    with qtbot.waitSignal(settings.changed, timeout=3000) as signal:
        path.write_text(path.read_text(encoding="utf-8").replace('edge = "right"', 'edge = "left"'), encoding="utf-8")
    assert signal.args[0].strips[0].edge is Edge.LEFT
    assert settings.config == signal.args[0]
    replacement = path.with_name("new.toml")  # how many editors save
    replacement.write_text('gpu = "A"\n', encoding="utf-8")
    with qtbot.waitSignal(settings.changed, timeout=3000):
        retry(lambda: replacement.replace(path))  # another program can have it open, see below for sys-stat-widgets
    assert settings.config.gpu == "A"
    path.unlink()
    path.write_text('gpu = "B"\n', encoding="utf-8")
    qtbot.waitUntil(lambda: settings.config.gpu == "B", timeout=3000)


def test_watching_the_settings_does_not_open_them(qtbot, monkeypatch):
    """Windows refuses to replace a file that anybody has open, so an editor's save would fail now and then."""
    settings = Settings(delay_ms=20)
    settings.save()
    assert settings.findChildren(QFileSystemWatcher) == []  # it opens what it watches, on a thread of its own
    with monkeypatch.context() as m:
        for name in ("open", "stat"):
            m.setattr(f"os.{name}", lambda *_a, **_k: pytest.fail("opened"))
        settings._watch._look()
    seen = []
    settings._watch.changed.connect(lambda: seen.append(1))
    (paths.config_path().parent / "sys-stat-widgets.log").write_text("something else", encoding="utf-8")
    settings._watch._look()
    assert seen == []


def test_changes_in_the_app_are_saved_and_keep_edits_by_hand(qtbot):
    settings = Settings(delay_ms=10_000)
    settings.save()
    path = paths.config_path()
    path.write_text(path.read_text(encoding="utf-8").replace("blur = true", "blur = false"), encoding="utf-8")
    seen = []
    settings.changed.connect(seen.append)
    settings.change_strip(StripConfig(edge=Edge.TOP))
    assert settings.config.strips[0] == StripConfig(edge=Edge.TOP, blur=False)
    assert seen == [settings.config]
    assert Settings().config == settings.config


def test_quick_changes_apply_at_once_and_are_saved_once(qtbot):
    settings = Settings(delay_ms=20)
    settings.save()
    path = paths.config_path()
    before = path.read_bytes()
    for opacity in (0.5, 0.4, 0.3):
        settings.change(Config(strips=(StripConfig(opacity=opacity),)))
        assert settings.config.strips[0].opacity == opacity
    assert path.read_bytes() == before
    qtbot.waitUntil(lambda: b"opacity = 0.3" in path.read_bytes(), timeout=2000)


def test_edit_by_hand_and_a_change_waiting_to_be_saved_both_count(qtbot):
    settings = Settings(delay_ms=20)
    settings.save()
    path = paths.config_path()
    path.write_text(path.read_text(encoding="utf-8").replace("blur = true", "blur = false"), encoding="utf-8")
    settings.change(Config(strips=(StripConfig(opacity=0.3),)))
    settings._reload()
    assert settings.config.strips[0] == StripConfig(opacity=0.3, blur=False)
    assert Settings().config == settings.config


def test_failed_save_keeps_the_change_until_the_end(qtbot, monkeypatch, caplog):
    settings = Settings()

    def fail(_config):
        raise PermissionError("read-only")

    monkeypatch.setattr(settings._file, "save", fail)
    settings.change_strip(dataclasses.replace(StripConfig(), edge=Edge.TOP))
    assert settings.config.strips[0].edge is Edge.TOP
    assert "Could not save" in caplog.text


def test_failed_save_and_a_later_edit_by_hand_both_count(qtbot, monkeypatch):
    settings = Settings(delay_ms=20)
    settings.save()

    def fail(_config):
        raise PermissionError("in use")

    with monkeypatch.context() as m:
        m.setattr(settings._file, "save", fail)
        settings.change_strip(StripConfig(edge=Edge.TOP))
    path = paths.config_path()
    path.write_text(path.read_text(encoding="utf-8").replace("blur = true", "blur = false"), encoding="utf-8")
    settings._reload()
    assert settings.config.strips[0] == StripConfig(edge=Edge.TOP, blur=False)
    qtbot.waitUntil(lambda: Settings().config == settings.config, timeout=2000)


def test_failed_save_is_tried_again_at_the_end(monkeypatch):
    settings = Settings()

    def fail(_config):
        raise PermissionError("in use")

    with monkeypatch.context() as m:
        m.setattr(settings._file, "save", fail)
        settings.change_strip(StripConfig(edge=Edge.TOP))
    settings.flush()
    assert Settings().config.strips[0].edge is Edge.TOP


def test_locked_file_is_read_again_by_one_timer_that_ends(qtbot, monkeypatch):
    path = paths.config_path()
    path.write_text('gpu = "A"', encoding="utf-8")
    monkeypatch.setattr("sys_stat_widgets.config._RETRY_S", 0)
    monkeypatch.setattr("sys_stat_widgets.service._RETRY_READING_MS", 30)
    real, reads = Path.read_bytes, []

    def locked(self):
        if self == path:  # not of settings left by other tests
            reads.append(1)
        raise PermissionError(13, "in use")

    monkeypatch.setattr(Path, "read_bytes", locked)
    settings = Settings()
    for _ in range(20):  # the folder changes while the file stays locked
        settings._reload()
    reads.clear()
    qtbot.wait(300)
    assert 1 <= len(reads) <= 11
    monkeypatch.setattr(Path, "read_bytes", real)
    qtbot.waitUntil(lambda: settings.config.gpu == "A", timeout=2000)
    assert not settings._retry_timer.isActive()


def test_failed_sample_keeps_the_drives_listed(service, monkeypatch):
    service.start()
    views = []
    service.updated.connect(views.append)
    monkeypatch.setattr(service._sampler, "sample", lambda: 1 / 0)
    for _ in range(2):
        service._tick()
        (drive,) = views[-1].reading.drives
        assert (drive.letter, drive.read, drive.write) == ("C", None, None)


def test_processes_are_read_only_while_somebody_shows_them(qtbot):
    asked = []
    clock = [100.0]

    def read():
        asked.append(clock[0])
        return [Process(1, 1, int(clock[0] * 10**7), 2**20, "a"), Process(2, 1, 0, 2**20, "b")]

    s = SamplerService(Sampler(fake_pcs.two_gpus()), processes=ProcessWatch(read, lambda: clock[0], threads=2))
    views = []
    s.updated.connect(views.append)
    s.set_config(Config(top_processes=5))
    s.start()
    assert asked == []
    s.watch_processes("left", True)
    s.watch_processes("right", True)
    assert asked == [100.0]
    s.watch_processes("left", False)
    clock[0] = 102.0
    s._tick()
    assert asked == [100.0, 102.0]
    assert next((p.name, p.cpu) for p in views[-1].programs.top) == ("a", 0.5)
    count = len(views)
    s.set_config(Config(top_processes=5, pinned_processes=("b",)))  # a click is answered at once
    assert len(views) == count + 1
    assert views[-1].programs.pinned[0].name == "b"
    s.watch_processes("right", False)
    clock[0] = 104.0
    s._tick()
    assert len(asked) == 2
    s.close()
