"""The glass of the settings window, and that it is still an ordinary window."""

from typing import TYPE_CHECKING

import pytest
import shiboken6
from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

from sys_stat_widgets.config import Theme
from sys_stat_widgets.ui import frosted
from sys_stat_widgets.ui.frosted import Button, CheckBox, CheckList, Choices, ComboBox, FrostedWindow, Page, Slider
from sys_stat_widgets.win32 import glass as native
from sys_stat_widgets.win32 import zorder
from sys_stat_widgets.win32.messages import Event

if TYPE_CHECKING:
    from PySide6.QtGui import QColor


@pytest.fixture
def contrast(monkeypatch):
    on = []
    monkeypatch.setattr(native, "high_contrast", lambda: bool(on))
    colors = native.SystemColors((0, 0, 0), (255, 255, 0), (26, 235, 255), (1, 1, 1))
    monkeypatch.setattr(native, "system_colors", lambda: colors)
    return on


def make_window():
    w = FrostedWindow("Test", 860, 600)
    w.page = Page()
    line = QVBoxLayout(w.content)
    line.setContentsMargins(0, 0, 0, 0)
    line.addWidget(w.page)
    return w


@pytest.fixture
def window(qtbot, contrast):
    w = make_window()
    column = QVBoxLayout(w.page.body)
    w.choices, w.check, w.box = Choices({1: "One", 2: "Two"}), CheckBox("Check"), ComboBox()
    w.box.addItems(["a", "b"])
    for each in (w.choices, w.check, w.box, Slider(), Button("Button"), CheckList()):
        column.addWidget(each)
    qtbot.addWidget(w)
    return w


def test_it_is_an_ordinary_window(window):
    assert window.windowType() == Qt.WindowType.Window  # so in the taskbar and Alt+Tab
    assert not window.windowFlags() & Qt.WindowType.WindowDoesNotAcceptFocus
    assert not window.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    assert window.backing.on_top is False
    assert window.backing.wanted
    window.show()
    window.title.close_button.click()
    assert not window.isVisible()
    window.show()
    QTest.keyClick(window.check, Qt.Key.Key_Escape)
    assert not window.isVisible()
    window.show()
    window.title.minimize.click()
    assert window.isMinimized()
    assert not window.shadow.isVisible()


def test_moved_by_its_title_row(window):
    window.show()
    before = window.pos()
    title = window.title
    QTest.mousePress(title, Qt.MouseButton.LeftButton, pos=QPoint(50, 20))
    at = QPointF(title.mapToGlobal(QPoint(50, 20)))
    window.drag_to(at + QPointF(-40, 15), title._grab)
    assert window.pos() == before + QPoint(-40, 15)
    QTest.mouseRelease(title, Qt.MouseButton.LeftButton, pos=QPoint(50, 20))
    assert window.pos() == before + QPoint(-40, 15)


def test_it_scrolls_on_a_low_display_and_stays_on_it(window, monkeypatch):
    class Screen:
        def __init__(self, *rect):
            self.rect = QRect(*rect)

        def availableGeometry(self):
            return self.rect

    window.page.body.layout().addSpacing(900)
    monkeypatch.setattr(window, "screen", lambda: Screen(0, 0, 800, 600))
    window.show()
    assert (window.width(), window.height()) == (740, 540)
    assert window.page.verticalScrollBar().maximum() > 0
    window.move(5000, 5000)  # as when its display is gone
    window.fit()
    assert 0 < window.x() < 800
    assert 0 < window.y() < 600
    monkeypatch.setattr(window, "screen", lambda: Screen(0, 0, 3000, 3000))
    window.fit()
    assert (window.width(), window.height()) == (860, 600)  # as large as it was made


def test_focus_shows_for_the_keyboard_only(window, qtbot):
    window.show()
    window.activateWindow()
    qtbot.waitUntil(window.isActiveWindow)
    QTest.mouseClick(window.check, Qt.MouseButton.LeftButton)
    assert window.ring.on is window.check
    assert not window.ring.isVisible()
    QTest.keyClick(window.check, Qt.Key.Key_Tab)
    qtbot.waitUntil(window.ring.isVisible)
    assert window.ring.on is window.focusWidget()
    assert window.ring.on is not window.check


def test_control_that_is_destroyed_while_it_has_the_focus(window):
    button = Button("Button")
    window.ring._focus_changed(None, None)
    window.ring.on = button
    shiboken6.delete(button)
    window.ring._focus_changed(None, None)
    assert window.ring.on is None


def test_hidden_with_its_glass_on_another_virtual_desktop(window, monkeypatch):
    window.show()
    assert window.shadow.isVisible()
    away = [True]
    monkeypatch.setattr(zorder, "is_cloaked", lambda _hwnd: away[0])
    window._look_around()
    assert window.backing.concealed
    assert not window.shadow.isVisible()
    away[0] = False
    window._look_around()
    assert window.shadow.isVisible()


def test_high_contrast_is_solid_and_in_the_users_colours(window, contrast, qtbot):
    assert window.opacity == frosted.OPACITY
    contrast.append(1)
    window.noticed(Event.SETTINGS)
    qtbot.waitUntil(lambda: window.opacity == 1)
    assert not window.backing.wanted
    look = window.look
    assert (look.tint.name(), look.ink.name(), look.dim.name(), look.edge.name()) == ("#000000", *["#ffff00"] * 3)
    assert (look.chosen.name(), look.on_chosen.name()) == ("#1aebff", "#010101")


def test_another_contrast_theme(window, contrast, qtbot, monkeypatch):
    contrast.append(1)
    window.set_theme(window.theme)
    # Windows' own answer: Qt's palette may not have followed yet.
    others = native.SystemColors((255, 255, 255), (1, 2, 3), (55, 0, 110), (255, 255, 254))
    monkeypatch.setattr(native, "system_colors", lambda: others)
    window.noticed(Event.SETTINGS)
    qtbot.waitUntil(lambda: window.look.ink.name() == "#010203")
    assert "rgba(1,2,3,1.000)" in window.styleSheet()
    contrast.clear()
    window.set_theme(window.theme)
    assert window.look == frosted.look_of(window.theme)


@pytest.mark.parametrize("text", ["R&D", "&File", "A && B", "Last &"])
def test_names_are_shown_as_they_are(qtbot, text, monkeypatch):
    w = make_window()
    qtbot.addWidget(w)
    box = CheckBox(text)
    QVBoxLayout(w.page.body).addWidget(box)
    assert box.shortcut().isEmpty()
    assert box.accessibleName() == text
    written = []
    monkeypatch.setattr(frosted, "_write", lambda _p, _place, words, _color: written.append(words))
    w.grab()
    assert text in written


def test_nearly_solid_where_windows_does_not_blur(window):
    window.backing._refused = True
    assert window._tint() == frosted.UNBLURRED_OPACITY


def over(color: QColor, below: tuple[float, ...], opacity: float = 1) -> tuple[float, ...]:
    alpha = color.alphaF() * opacity
    return tuple(c * alpha + b * (1 - alpha) for c, b in zip(color.getRgbF()[:3], below, strict=True))


def ratio(one: tuple[float, ...], other: tuple[float, ...]) -> float:
    """The contrast of two colours as WCAG defines it."""

    def light(color):
        parts = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in color]
        return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]

    low, high = sorted((light(one), light(other)))
    return (high + 0.05) / (low + 0.05)


@pytest.mark.parametrize("below", [(0, 0, 0), (1, 1, 1)], ids=["black", "white"])
@pytest.mark.parametrize("theme", Theme)
def test_text_can_be_read_over_anything(theme, below):
    look = frosted.look_of(theme)
    glass = over(look.tint, below, frosted.OPACITY)
    found = {
        "text": ratio(over(look.ink, glass), glass),
        "dim": ratio(over(look.dim, glass), glass),
        "hovered": ratio(over(look.ink, over(look.track, glass)), over(look.track, glass)),
        "chosen": ratio(over(look.on_chosen, glass), over(look.chosen, glass)),
        "mark": ratio(over(look.mark, glass), glass),
        "late": ratio(over(look.late, glass), glass),
        "typed": ratio(over(look.ink, over(look.track, glass)), over(look.track, glass)),
    }
    print(theme, below, {k: round(v, 1) for k, v in found.items()})  # shown by pytest -s
    assert min(found.values()) >= 4.5


def test_list_is_checked_by_mouse_and_space(window):
    from PySide6.QtWidgets import QListWidgetItem

    rows = window.findChild(CheckList)
    item = QListWidgetItem("Row")
    item.setCheckState(Qt.CheckState.Checked)
    rows.addItem(item)
    window.show()
    place = rows.visualItemRect(item)
    QTest.mouseClick(rows.viewport(), Qt.MouseButton.LeftButton, pos=place.topLeft() + QPoint(16, 14))
    assert item.checkState() == Qt.CheckState.Unchecked
    QTest.mouseClick(rows.viewport(), Qt.MouseButton.LeftButton, pos=place.topLeft() + QPoint(90, 14))
    assert item.checkState() == Qt.CheckState.Unchecked  # that only selects it
    QTest.keyClick(rows, Qt.Key.Key_Space)
    assert item.checkState() == Qt.CheckState.Checked


@pytest.mark.parametrize("theme", Theme)
def test_everything_is_painted_in_both_themes(window, theme, caplog):
    window.set_theme(theme)
    window.choices.set_value(1)
    window.check.setChecked(True)
    window.show()
    assert isinstance(window, QWidget)
    assert not window.grab().isNull()
    assert not caplog.records


@pytest.mark.parametrize("border", range(8))
def test_window_is_resized_at_its_edges_and_corners(window, border):
    window.show()
    window.setGeometry(100, 50, 800, 500)
    grip = window.borders[border]
    assert window.childAt(grip.geometry().center()) is grip
    outwards = QPoint(-30 if border in {0, 4, 6} else 30, -20 if border in {1, 4, 5} else 20)
    for by, across, down in ((outwards, 30, 20), (outwards * -100, None, None)):
        window.setGeometry(100, 50, 800, 500)
        start = QPointF(grip.rect().center())
        QApplication.sendEvent(grip, mouse(grip, QEvent.Type.MouseButtonPress, start))
        QApplication.sendEvent(grip, mouse(grip, QEvent.Type.MouseMove, start + QPointF(by)))
        QApplication.sendEvent(grip, mouse(grip, QEvent.Type.MouseButtonRelease, start))
        g, least = window.geometry(), window.minimumSize()
        width = 800 + across if across else least.width()
        height = 500 + down if down else least.height()
        assert g.width() == (width if border not in {1, 3} else 800)
        assert g.height() == (height if border not in {0, 2} else 500)
        assert g.right() == 899 or border not in {0, 4, 6}
        assert g.bottom() == 549 or border not in {1, 4, 5}


def mouse(widget, kind, at):
    left = Qt.MouseButton.LeftButton
    held = Qt.MouseButton.NoButton if kind is QEvent.Type.MouseButtonRelease else left
    return QMouseEvent(kind, at, widget.mapToGlobal(at), left, held, Qt.KeyboardModifier.NoModifier)
