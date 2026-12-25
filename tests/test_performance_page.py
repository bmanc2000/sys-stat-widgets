"""The performance page by itself: what it shows, and what it asks for."""

from dataclasses import replace

import pytest
from PySide6.QtWidgets import QVBoxLayout

from sys_stat_widgets.config import Config, StripConfig, Theme
from sys_stat_widgets.ui.frosted import FrostedWindow
from sys_stat_widgets.ui.performance_page import PerformancePage


@pytest.fixture
def page(qtbot):
    window = FrostedWindow("Test", 640, 400)
    p = PerformancePage()
    QVBoxLayout(window.content).addWidget(p)
    qtbot.addWidget(window)
    p.holder, p.saved = window, []
    p.changed.connect(p.saved.append)
    p.set_choices(("Integrated", "Dedicated"), ("Ethernet", "Wi-Fi"), ("C", "D", "E"))
    return p


def choose(box, value):
    box.setCurrentIndex(box.findData(value))
    box.activated.emit(box.currentIndex())


def test_showing_settings_changes_nothing(page):
    config = Config(
        gpu="Dedicated",
        network="Gone",
        drives=("D", "Z"),
        top_processes=10,
        pinned_processes=("blender", "<b>odd</b>"),
        strips=(StripConfig(graph_minutes=5),),
    )
    page.set_config(config)
    assert page.saved == []
    assert page.top.buttons[10].isChecked()
    assert list(page.unpin_buttons) == ["blender", "<b>odd</b>"]
    assert page.minutes.buttons[5].isChecked()
    assert [d for d, box in page.drive_boxes.items() if box.isChecked()] == ["D", "Z"]
    assert not page.usual_drives.isChecked()
    assert (page.gpu.currentText(), page.network.currentText()) == ("Dedicated", "Gone (not found)")
    for theme in Theme:
        page.holder.set_appearance(theme, 0.9, False)
        assert not page.holder.grab().isNull()


def test_processes(page):
    page.set_config(Config(pinned_processes=("a", "b")))
    page.top.buttons[0].click()
    assert page.saved[-1] == Config(top_processes=0, pinned_processes=("a", "b"))
    page.unpin_buttons["a"].click()
    assert page.saved[-1] == Config(top_processes=0, pinned_processes=("b",))
    assert list(page.unpin_buttons) == ["b"]
    assert page.pin_note.isHidden()
    page.unpin_buttons["b"].click()
    assert not page.pin_note.isHidden()


def test_minutes_apply_to_every_group(page):
    strips = (StripConfig(graph_minutes=5), StripConfig(second_hand=True))
    page.set_config(Config(strips=strips))
    assert not any(b.isChecked() for b in page.minutes.buttons.values())  # they differ
    page.minutes.buttons[1].click()
    assert page.saved == [Config(strips=(replace(strips[0], graph_minutes=1), strips[1]))]


def test_drives(page):
    assert page.usual_drives.isChecked()
    page.drive_boxes["D"].click()
    assert page.saved[-1].drives == ("C", "E")
    page.drive_boxes["C"].click()
    assert page.saved[-1].drives == ("E",)
    assert not page.drive_boxes["E"].isEnabled()  # the last one
    page.drive_boxes["D"].click()
    assert page.saved[-1].drives == ("D", "E")
    page.usual_drives.click()
    assert page.saved[-1].drives == ()


def test_no_more_than_six_drives(page):
    page.set_choices((), (), tuple("CDEFGHI"))
    assert [d for d, box in page.drive_boxes.items() if not box.isEnabled()] == ["I"]


def test_card_and_network(page):
    choose(page.gpu, "Integrated")
    choose(page.network, "Wi-Fi")
    assert (page.saved[-1].gpu, page.saved[-1].network) == ("Integrated", "Wi-Fi")
    choose(page.gpu, "")
    assert page.saved[-1].gpu == ""
    page.set_config(Config())  # as saved elsewhere
    assert len(page.saved) == 3
    assert page.network.currentText() == "All connected"
