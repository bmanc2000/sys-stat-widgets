"""The performance page by itself: what it shows, and what it asks for."""

from dataclasses import replace

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QVBoxLayout

from sys_stat_widgets.colors import PRESETS
from sys_stat_widgets.config import COLOR_GADGETS, Config, GadgetId, NetworkColors, StripConfig, Theme
from sys_stat_widgets.ui.frosted import FrostedWindow
from sys_stat_widgets.ui.performance_page import PerformancePage


@pytest.fixture
def page(qtbot):
    window = FrostedWindow("Test", 640, 400)
    p = PerformancePage()
    QVBoxLayout(window.content).addWidget(p)
    qtbot.addWidget(window)
    p.holder, p.saved, p.tried = window, [], []
    p.changed.connect(p.saved.append)
    p.colors_tried.connect(p.tried.append)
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


# --- colors -----------------------------------------------------------------------------------


def test_plain_leaves_nothing_else_to_choose(page):
    colors = page.colors
    controls = (
        *colors.pair.presets.values(),
        colors.pair.low,
        colors.pair.high,
        *colors.gadgets.values(),
        colors.network,
    )
    assert colors.mode.buttons[False].isChecked()
    assert not any(c.isEnabled() for c in controls)
    colors.mode.buttons[True].click()
    assert page.saved == [Config(color_by_load=True)]
    assert all(c.isEnabled() for c in controls)
    page.set_config(Config())
    assert not any(c.isEnabled() for c in controls)


def test_choice_can_be_seen_while_it_does_not_apply(page):
    choices = page.colors.network
    seen = {}
    for style in NetworkColors:
        page.set_config(Config(network_colors=style))
        assert not choices.isEnabled()
        seen[style] = [button.grab().toImage().pixelColor(6, 6) for button in choices.buttons.values()]
    first, second = seen.values()
    assert first[0] != first[1]
    assert first == second[::-1]


def test_color_pairs(page):
    page.set_config(Config(color_by_load=True))
    presets = page.colors.pair.presets
    assert [n for n, b in presets.items() if b.isChecked()] == ["Blue to red"]
    presets["Mint to blue"].click()
    assert (page.saved[-1].color_low, page.saved[-1].color_high) == PRESETS["Mint to blue"]
    assert [n for n, b in presets.items() if b.isChecked()] == ["Mint to blue"]
    page.set_config(replace(page.saved[-1], color_low="#123456"))
    assert not any(b.isChecked() for b in presets.values())
    assert page.colors.pair.low.accessibleName() == "Low color, #123456"
    for button in (*presets.values(), page.colors.pair.low, page.colors.pair.high):
        assert button.focusPolicy() & Qt.FocusPolicy.TabFocus
        assert button.accessibleName() or button.text()


def test_gadgets_and_network_colors(page):
    page.set_config(Config(color_by_load=True))
    page.colors.gadgets[GadgetId.GPU].click()
    assert page.saved[-1].color_gadgets == tuple(g for g in COLOR_GADGETS if g is not GadgetId.GPU)
    page.colors.network.buttons[NetworkColors.SPEED].click()
    assert page.saved[-1].network_colors is NetworkColors.SPEED
    page.colors.gadgets[GadgetId.NETWORK].click()
    assert not page.colors.network.isEnabled()


@pytest.fixture
def asking(page, qtbot):
    """The page while a color is being chosen."""
    page.set_config(Config(color_by_load=True))
    page.holder.show()
    page.colors.pair.high.setFocus()
    qtbot.keyClick(page.colors.pair.high, Qt.Key.Key_Space)
    dialog = page.colors.pair.dialog
    assert dialog.isVisible()
    return dialog


def test_a_color_applies_while_it_is_tried(page, asking):
    assert asking.currentColor() == QColor("#ff5a4f")
    assert asking.windowFlags() & Qt.WindowType.WindowStaysOnTopHint  # groups on top must not cover it
    assert asking.windowHandle().transientParent() is page.holder.windowHandle()
    asking.setCurrentColor(QColor("#00ff00"))
    assert page.tried == [{"color_high": "#00ff00"}]
    assert page.colors.pair.high.color == "#00ff00"
    assert page.saved == []
    asking.accept()
    assert page.saved == [Config(color_by_load=True, color_high="#00ff00")]
    assert page.tried[-1] == {}
    assert page.colors.pair.dialog is None


def test_cancel_brings_the_color_back(page, asking, qtbot):
    asking.setCurrentColor(QColor("#00ff00"))
    qtbot.keyClick(asking, Qt.Key.Key_Escape)
    assert (page.saved, page.tried[-1], page.colors.pair.high.color) == ([], {}, "#ff5a4f")
    assert page.colors.pair.dialog is None


def test_closing_the_window_closes_the_dialog(page, asking):
    asking.setCurrentColor(QColor("#00ff00"))
    page.holder.close()
    assert page.colors.pair.dialog is None
    assert (page.saved, page.tried[-1]) == ([], {})
