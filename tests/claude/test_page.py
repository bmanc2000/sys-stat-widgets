"""The Claude page of the settings, and its part of the settings window."""

from dataclasses import replace

import pytest
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication, QVBoxLayout

from sys_stat_widgets.claude.setup import ClaudeStatus, Line
from sys_stat_widgets.colors import PRESETS
from sys_stat_widgets.config import CLAUDE_GADGETS, ClaudeMeasure, ClaudeSplit, Config, Design, GadgetId, StripConfig
from sys_stat_widgets.ui.claude_page import ClaudePage
from sys_stat_widgets.ui.frosted import FrostedWindow
from sys_stat_widgets.ui.settings import Facts, SettingsWindow, Tab

CHECKED = "Dec 27, 2026, 9:05 AM"


@pytest.fixture
def page(qtbot):
    p = ClaudePage()
    qtbot.addWidget(p)
    p.changes = []
    p.changed.connect(p.changes.append)
    return p


def test_settings_are_shown_without_changing_them(page):
    page.set_config(
        Config(
            claude_measure=ClaudeMeasure.TOKENS,
            claude_split=ClaudeSplit.MODEL,
            claude_days=7,
            claude_warn=72.5,
            claude_critical=90,
            claude_backup_source=False,
            claude_renew_sign_in=True,
        )
    )
    assert page.measure.buttons[ClaudeMeasure.TOKENS].isChecked()
    assert page.split.buttons[ClaudeSplit.MODEL].isChecked()
    assert page.days.buttons[7].isChecked()
    assert (page.warn.value(), page.critical.value()) == (72, 90)
    assert page.limits_title.text() == "Limits turn amber at 72%, red at 90%"
    assert not page.backup.isChecked()
    assert page.renew.isChecked()
    assert page.changes == []


def test_changes(page):
    page.measure.buttons[ClaudeMeasure.TOKENS].click()
    page.split.buttons[ClaudeSplit.MODEL].click()
    page.days.buttons[90].click()
    page.renew.click()
    page.backup.click()
    assert page.changes == [
        {"claude_measure": ClaudeMeasure.TOKENS},
        {"claude_split": ClaudeSplit.MODEL},
        {"claude_days": 90},
        {"claude_renew_sign_in": True},
        {"claude_backup_source": False},
    ]


def test_colors_of_limits(page):
    assert page.mode.buttons[True].isChecked()
    assert (page.pair.isHidden(), page.plain.isHidden()) == (False, True)
    assert [n for n, b in page.pair.presets.items() if b.isChecked()] == ["Blue to red"]
    page.pair.presets["Mint to blue"].click()
    low, high = PRESETS["Mint to blue"]
    page.mode.buttons[False].click()
    assert page.changes == [{"claude_color_low": low, "claude_color_high": high}, {"claude_color_by_load": False}]
    page.set_config(Config(claude_color_by_load=False, claude_color_low=low))
    assert (page.pair.isHidden(), page.plain.isHidden()) == (True, False)
    assert page.pair.low.color == low


def test_red_never_comes_before_amber(page):
    page.warn.setValue(95)
    page.critical.setValue(20)
    assert page.changes == [
        {"claude_warn": 95.0, "claude_critical": 95.0},
        {"claude_critical": 20.0, "claude_warn": 20.0},
    ]


@pytest.mark.parametrize("line", Line)
def test_status_line(page, line):
    page.set_status(ClaudeStatus(line, "A problem"))
    assert page.line.text()
    assert page.connect_button.isHidden() == (line is not Line.NONE)
    assert page.disconnect_button.isHidden() == (line is not Line.OURS)
    assert page.problem.text() == "A problem"


def test_buttons_only_ask(page):
    asked = []
    page.line_wanted.connect(lambda: asked.append("on"))
    page.line_unwanted.connect(lambda: asked.append("off"))
    page.connect_button.click()
    page.disconnect_button.click()
    assert asked == ["on", "off"]


def test_renewal_and_check_belong_to_the_backup(page):
    page.set_status(ClaudeStatus(Line.OURS, running=True, checked=CHECKED))
    for on in (False, True):
        page.set_config(Config(claude_backup_source=on))
        assert page.renew.isEnabled() == on
        assert page.check_button.isHidden() == page.check_note.isHidden() == (not on)
    assert not page.renew.isChecked()


def test_check_now(page):
    asked = []
    page.check_wanted.connect(lambda: asked.append(1))

    def show(**status):
        page.set_status(ClaudeStatus(Line.OURS, **status))
        return page.check_note.text(), page.check_button.isEnabled()

    text, enabled = show(checked=CHECKED)
    assert "only while a Claude gadget can be seen" in text
    assert not enabled
    page.check_button.click()
    assert asked == []
    page.set_status(ClaudeStatus(Line.NO_CLAUDE, running=True))
    assert "folder was not found" in page.check_note.text()
    assert not page.check_button.isEnabled()
    assert show(running=True) == ("", True)
    page.check_button.click()
    assert asked == [1]
    assert show(running=True, checking=True) == ("Checking\N{HORIZONTAL ELLIPSIS}", True)
    assert show(running=True, checked=CHECKED) == (f"Last checked: {CHECKED}", True)
    problem = "Offline or unreachable"
    assert show(running=True, checked=CHECKED, check_problem=problem)[0] == f"Last checked: {CHECKED}. {problem}"


def test_only_problems_with_the_history_are_shown(page):
    def text(**status):
        page.set_status(ClaudeStatus(Line.OURS, **status))
        assert page.history.isHidden() == (not page.history.text())
        return page.history.text()

    assert text() == text(shared=True) == ""
    assert "only read" in text(shared=True, newer=True)
    assert "is damaged" in text(shared=True, damaged=True)
    assert text(damaged=True) == ""  # sys-stat-widgets' own is made again


@pytest.mark.parametrize(("width", "beside"), [(390, False), (560, True)])
def test_two_columns_where_there_is_room(real_fonts, qtbot, page, width, beside):
    window = FrostedWindow("Claude", width, 400)
    window.setMinimumSize(0, 0)
    window.resize(width, 400)
    qtbot.addWidget(window)
    QVBoxLayout(window.content).addWidget(page)
    window.show()
    qtbot.waitUntil(lambda: page.width() > 300)
    QApplication.processEvents()  # the layout follows the new direction
    assert (page.line.x() > page.measure.x()) == beside


# --- in the window ----------------------------------------------------------------------------


@pytest.fixture
def window(qtbot):
    w = SettingsWindow(lambda _group: ("", 0, 0))
    qtbot.addWidget(w)
    w.saved = []
    w.changed.connect(w.saved.append)
    return w


def test_gadgets_are_offered_where_claude_code_is(window):
    def offered():
        items = [window.groups.gadgets.item(n) for n in range(window.groups.gadgets.count())]
        return [i.text() for i in items if not i.isHidden() and "Claude" in i.text()]

    window.set_facts(Facts(claude=ClaudeStatus(Line.NO_CLAUDE)))
    window.set_config(Config())
    assert offered() == []
    without = window.groups.gadgets.height()
    window.set_facts(Facts(claude=ClaudeStatus(Line.OTHER)))
    assert len(offered()) == 3
    assert window.groups.gadgets.height() > without


def test_the_tab_is_there_where_claude_code_is(window):
    tab = window.tabs.buttons[Tab.CLAUDE]
    assert tab.isHidden()
    window.set_facts(Facts(claude=ClaudeStatus(Line.NONE)))
    assert not tab.isHidden()
    window.show_tab(Tab.CLAUDE)
    window.set_facts(Facts())
    assert tab.isHidden()
    assert window.stack.currentWidget() is window.groups


def test_a_color_is_tried_and_canceled(window, qtbot):
    tried = []
    window.colors_tried.connect(tried.append)
    window.set_facts(Facts(claude=ClaudeStatus(Line.OURS)))
    window.show()
    window.show_tab(Tab.CLAUDE)
    window.claude.pair.high.click()
    dialog = window.claude.pair.dialog
    dialog.setCurrentColor(QColor("#00ff00"))
    assert tried == [{"claude_color_high": "#00ff00"}]
    dialog.reject()
    assert (tried[-1], window.saved, window.claude.pair.high.color) == ({}, [], "#ff5a4f")
    window.claude.pair.high.click()
    window.claude.pair.dialog.setCurrentColor(QColor("#00ff00"))
    window.claude.pair.dialog.accept()
    assert window.saved == [Config(claude_color_high="#00ff00")]


def test_changes_go_into_the_whole_config(window):
    config = Config(strips=(StripConfig(design=Design.WIDE, order=tuple(GadgetId)),))
    window.set_config(config)
    assert set(CLAUDE_GADGETS) <= set(config.strips[0].shown)
    window.claude.days.buttons[7].click()
    assert window.saved == [replace(config, claude_days=7)]
    assert window.claude.days.buttons[7].isChecked()
