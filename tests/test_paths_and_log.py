import logging
from logging.handlers import RotatingFileHandler

import pytest

from winfo import paths
from winfo.log import configure_logging


def test_data_dir_honors_the_override_and_is_created(winfo_home):
    assert paths.data_dir() == winfo_home
    assert winfo_home.is_dir()
    assert paths.config_path() == winfo_home / "config.toml"
    assert paths.log_path() == winfo_home / "winfo.log"


def test_data_dir_defaults_to_localappdata(monkeypatch, tmp_path):
    monkeypatch.delenv("WINFO_HOME")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert paths.data_dir() == tmp_path / "winfo"


@pytest.fixture
def root_logger():
    root = logging.getLogger()
    before, level = list(root.handlers), root.level
    yield root
    root.setLevel(level)
    for h in set(root.handlers) - set(before):
        root.removeHandler(h)
        h.close()


def test_logging_adds_one_rotating_file(root_logger):
    configure_logging()
    configure_logging()
    ours = [h for h in root_logger.handlers if isinstance(h, RotatingFileHandler)]
    assert len(ours) == 1
    assert (ours[0].maxBytes, ours[0].backupCount) == (1_000_000, 3)
    logging.getLogger("x").warning("hello")
    assert "hello" in paths.log_path().read_text(encoding="utf-8")
