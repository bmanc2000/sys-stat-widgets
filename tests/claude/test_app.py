"""Claude in the whole app: what runs when, and that a click reaches the settings, the strip and the page."""

import json
from dataclasses import replace
from datetime import UTC, datetime

import pytest

from sys_stat_widgets.claude import paths
from sys_stat_widgets.cli_tools import app as app_module
from sys_stat_widgets.config import CLAUDE_GADGETS, Config, Design, Edge, StripConfig
from sys_stat_widgets.placement import Display, Rect
from sys_stat_widgets.service import Settings
from tests import fake_pcs


@pytest.fixture
def app(qtbot, monkeypatch, claude_dir):
    monkeypatch.setattr("sys_stat_widgets.sensors.source.WindowsSource", fake_pcs.hybrid_32_threads)
    project = claude_dir / "projects" / "example"
    project.mkdir()
    message = {
        "type": "assistant",
        "timestamp": datetime.now(UTC).isoformat(),
        "requestId": "r1",
        "message": {"id": "m1", "model": "claude-opus-5-6", "usage": {"input_tokens": 1000, "output_tokens": 2000}},
    }
    (project / "s.jsonl").write_text(json.dumps(message) + "\n", encoding="utf-8")
    a = app_module.App(opener=lambda _path: None)
    a.settings.change(Config(claude_backup_source=False))
    yield a
    a.close()


def show_claude(app, **strip):
    app.settings.change(Config(claude_backup_source=False, strips=(StripConfig(order=CLAUDE_GADGETS, **strip),)))


def test_claude_is_read_only_while_its_gadgets_are_seen(app):
    app.set_shown(True)
    assert app.service.running
    assert not app.claude.running
    show_claude(app)
    assert app.claude.running
    app.set_shown(False)
    assert not app.claude.running
    app.set_shown(True)
    assert app.claude.running
    app.settings.change(Config())
    assert not app.claude.running


def test_numbers_from_the_logs_reach_the_strip(app, qtbot):
    show_claude(app)
    app.set_shown(True)
    qtbot.waitUntil(lambda: app.claude.view is not None and app.claude.view.today.total_tokens == 3000, timeout=5000)
    assert app.controller.view.claude.today is app.claude.view.today
    assert {p.gadget for p in app.controller.strip.layout_.places} == set(CLAUDE_GADGETS)
    assert paths.db_path().is_file()


def test_a_switch_in_the_strip_changes_settings_strip_and_page(app, qtbot):
    show_claude(app, design=Design.WIDE)
    app.set_shown(True)
    app.open_settings()
    qtbot.waitUntil(lambda: app.controller.view.claude is not None, timeout=5000)
    app.controller.strip.switch_clicked.emit("days:7")
    assert app.settings.config.claude_days == 7
    assert app.controller.view.claude.chart_days == 7
    assert app.settings_window.claude.days.buttons[7].isChecked()
    app.settings.flush()
    assert Settings().config.claude_days == 7


def test_status_line_is_connected_from_the_page(app, monkeypatch):
    monkeypatch.setattr("sys_stat_widgets.claude.setup.shutil.which", lambda name: name)
    app.open_settings()
    page = app.settings_window.claude
    assert not page.connect_button.isHidden()
    assert not paths.settings_path().exists()  # nothing changes it by itself
    page.connect_button.click()
    assert paths.settings_path().exists()
    assert not page.disconnect_button.isHidden()
    page.disconnect_button.click()
    assert not page.connect_button.isHidden()


def test_check_now_on_the_page(app, qtbot):
    asked = []
    app.claude._ask = lambda _conn, _credentials, at: asked.append(at) or []
    app.open_settings()
    page = app.settings_window.claude
    config = Config(strips=(StripConfig(order=CLAUDE_GADGETS),))
    app.settings.change(config)
    assert not page.check_button.isEnabled()
    app.set_shown(True)
    assert page.check_button.isEnabled()
    qtbot.waitUntil(lambda: page.check_note.text().startswith("Last checked: "), timeout=5000)
    page.check_button.click()
    assert page.check_note.text().startswith("Checking")
    qtbot.waitUntil(lambda: page.check_note.text().startswith("Last checked: "), timeout=5000)
    assert len(asked) == 2
    app.set_shown(False)
    assert not page.check_button.isEnabled()


def test_any_group_that_is_seen_has_claude_read(app):
    usual, claude = StripConfig(), StripConfig(name="Claude", order=CLAUDE_GADGETS)
    app.settings.change(Config(claude_backup_source=False, strips=(usual, claude)))
    app.set_shown(True)
    assert app.claude.running
    app.settings.change(Config(claude_backup_source=False, strips=(usual, replace(claude, visible=False))))
    assert app.service.running
    assert not app.claude.running


def test_refresh_in_any_toolbar(app, monkeypatch):
    asked = []
    monkeypatch.setattr(app.claude, "refresh", lambda: asked.append(1))
    strips = (StripConfig(), StripConfig(name="Claude", order=CLAUDE_GADGETS))
    app.settings.change(Config(claude_backup_source=False, strips=strips))
    for controller in app.controllers:
        controller.refresh_requested.emit()
    assert asked == [1, 1]


@pytest.fixture
def first_start(qtbot, monkeypatch, claude_dir):
    """sys-stat-widgets on a PC with Claude Code and a display that is too low for three groups at one edge."""
    monkeypatch.setattr("sys_stat_widgets.sensors.source.WindowsSource", fake_pcs.hybrid_32_threads)
    monkeypatch.setattr("sys_stat_widgets.claude_service.ask_anthropic", lambda *_: [])
    a = app_module.App(opener=lambda _path: None)
    a.claude._ask = lambda *_: []
    display = Display("main", Rect(0, 0, 1920, 1032), Rect(0, 0, 1920, 1032), True)
    a.places._all_displays = lambda: (display,)
    yield a
    a.close()


def edges(app):
    return {s.name: s.edge for s in app.settings.config.strips}


def test_first_groups_are_spread_when_claude_is_there(first_start, qtbot):
    app = first_start
    app.set_shown(True)
    assert app.claude.view is None
    assert set(edges(app).values()) == {Edge.RIGHT}  # how high Claude's gadgets are is not known yet
    qtbot.waitUntil(lambda: app.claude.view is not None, timeout=5000)
    assert set(edges(app).values()) == {Edge.LEFT, Edge.RIGHT}
    assert all(c.strip.scale == 1 and not c.strip.left_out for c in app.controllers)


def test_arranging_waits_for_claude_too_but_not_for_ever(first_start, monkeypatch):
    app = first_start
    monkeypatch.setattr(app.claude, "start", lambda: None)  # it never has anything
    app.set_shown(True)
    app._make_groups(app.settings.config.strips)
    decided = []
    monkeypatch.setattr(app.places, "tight", lambda _strips: decided.append(1))
    app.service._tick()
    assert decided == []
    now = app_module.time.monotonic()
    monkeypatch.setattr(app_module.time, "monotonic", lambda: now + 11)
    app.service._tick()
    app.service._tick()
    assert decided == [1]
