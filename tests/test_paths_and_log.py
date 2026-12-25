import logging
from logging.handlers import RotatingFileHandler

import pytest

from sys_stat_widgets import paths
from sys_stat_widgets.log import configure_logging


def test_data_dir_honors_the_override_and_is_created(widgets_home):
    assert paths.data_dir() == widgets_home
    assert widgets_home.is_dir()
    assert paths.config_path() == widgets_home / "config.toml"
    assert paths.log_path() == widgets_home / "sys-stat-widgets.log"


def test_data_dir_defaults_to_localappdata(monkeypatch, tmp_path):
    monkeypatch.delenv("SYS_STAT_WIDGETS_HOME")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert paths.data_dir() == tmp_path / "sys-stat-widgets"


@pytest.fixture
def local_app_data(monkeypatch, tmp_path):
    monkeypatch.delenv("SYS_STAT_WIDGETS_HOME")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    return tmp_path


def test_data_of_winfo_is_taken_over(local_app_data):
    (local_app_data / "winfo").mkdir()
    (local_app_data / "winfo" / "config.toml").write_text("theme = 'light'", encoding="utf-8")
    assert paths.config_path().read_text(encoding="utf-8") == "theme = 'light'"
    assert paths.data_dir() == local_app_data / "sys-stat-widgets"
    assert not (local_app_data / "winfo").exists()


def test_data_of_winfo_is_left_alone_when_there_is_newer(local_app_data):
    for name in ("winfo", "sys-stat-widgets"):
        (local_app_data / name).mkdir()
    assert paths.data_dir() == local_app_data / "sys-stat-widgets"
    assert (local_app_data / "winfo").is_dir()


def test_data_of_winfo_that_is_in_use_is_used_where_it_is(local_app_data, monkeypatch):
    (local_app_data / "winfo").mkdir()

    def in_use(*_):
        raise PermissionError

    with monkeypatch.context() as m:
        m.setattr(paths.Path, "rename", in_use)
        assert paths.data_dir() == local_app_data / "winfo"
        assert not (local_app_data / "sys-stat-widgets").exists()
    assert paths.data_dir() == local_app_data / "sys-stat-widgets"  # the next time


def test_logging_adds_one_rotating_file(root_logger):
    configure_logging()
    configure_logging()
    ours = [h for h in root_logger.handlers if isinstance(h, RotatingFileHandler)]
    assert len(ours) == 1
    assert (ours[0].maxBytes, ours[0].backupCount) == (1_000_000, 3)
    logging.getLogger("x").warning("hello")
    assert "hello" in paths.log_path().read_text(encoding="utf-8")
