"""Test configuration and fixtures for winfo."""

import logging
import os

import pytest

# Never show real windows. Set before pytest-qt creates the QApplication; child processes inherit it.
os.environ["QT_QPA_PLATFORM"] = "offscreen"


@pytest.fixture(autouse=True)
def winfo_home(tmp_path, monkeypatch):
    """Keep every test away from the real settings, log and Startup folder."""
    home = tmp_path / "winfo-home"
    monkeypatch.setenv("WINFO_HOME", str(home))
    startup = tmp_path / "Startup"
    startup.mkdir()
    monkeypatch.setenv("WINFO_STARTUP_DIR", str(startup))
    return home


@pytest.fixture
def root_logger():
    root = logging.getLogger()
    before, level = list(root.handlers), root.level
    yield root
    root.setLevel(level)
    for h in set(root.handlers) - set(before):
        root.removeHandler(h)
        h.close()
