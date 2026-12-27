"""Test configuration and fixtures for sys-stat-widgets."""

import logging
import os

import pytest

# Never show real windows. Set before pytest-qt creates the QApplication; child processes inherit it.
os.environ["QT_QPA_PLATFORM"] = "offscreen"


@pytest.fixture(autouse=True)
def widgets_home(tmp_path, monkeypatch):
    """Keep every test away from the real settings, log and Startup folder."""
    home = tmp_path / "sys-stat-widgets-home"
    monkeypatch.setenv("SYS_STAT_WIDGETS_HOME", str(home))
    startup = tmp_path / "Startup"
    startup.mkdir()
    monkeypatch.setenv("SYS_STAT_WIDGETS_STARTUP_DIR", str(startup))
    # Nor may a test read Claude Code's logs and sign-in, or the history of claude-usage.
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "dot-claude"))
    monkeypatch.setenv("CLAUDE_USAGE_HOME", str(tmp_path / "claude-usage-home"))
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


@pytest.fixture(autouse=True)
def no_real_outlook(monkeypatch):
    """No test may start a helper that talks to the Outlook of this PC, or depend on which mail app it has."""
    from sys_stat_widgets import calendars, service

    monkeypatch.setattr(
        service.CalendarService.__init__, "__defaults__", (calendars.Outlooks, _no_source, _no_day, None)
    )


@pytest.fixture(autouse=True)
def no_real_update(monkeypatch):
    """No test may ask GitHub or run an installer."""
    from sys_stat_widgets import updates

    monkeypatch.setattr(updates, "fetch", _no_request)
    monkeypatch.setattr(updates, "start", _no_installer)


@pytest.fixture(autouse=True)
def no_real_claude(monkeypatch):
    """No test may run the Claude Code of this PC."""
    from sys_stat_widgets.claude import renew

    monkeypatch.setattr(renew, "find_program", _no_claude)


def _no_claude():
    raise AssertionError("a test must bring its own Claude Code")


def _no_request(_address, _most):
    raise AssertionError("a test must not ask GitHub")


def _no_installer(_script):
    raise AssertionError("a test must not run an installer")


def _no_source():
    raise AssertionError("a test must bring its own events")


def _no_day(_day):
    raise AssertionError("a test must not open Outlook")
