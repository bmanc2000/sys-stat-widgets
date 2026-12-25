"""The settings window by itself: what it shows, and what it asks for."""

from dataclasses import replace
from datetime import datetime, timedelta

import pytest
from PySide6.QtCore import QModelIndex, QPoint, QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QScrollArea

from winfo.calendars import GoogleStatus, Link, LinkState, LinkStatus, MailApp, Outlooks
from winfo.config import Align, CalendarApp, Config, Design, Edge, GadgetId, Layer, StripConfig, Theme
from winfo.google import Calendar
from winfo.placement import Display, Rect
from winfo.ui.settings import Facts, SettingsWindow

SCREEN = Rect(0, 0, 2560, 1440)
FACTS = Facts(
    displays=(Display("DELL/1", SCREEN, SCREEN, True, 1.5, "DELL U3818DW"), Display("LG/2", SCREEN, SCREEN)),
    gpus=("Integrated", "Dedicated"),
    adapters=("Ethernet", "Wi-Fi"),
    drives=("C", "D", "E"),
)


@pytest.fixture
def window(qtbot):
    w = SettingsWindow(lambda: ("DELL/1", 300, 200))
    qtbot.addWidget(w)
    w.saved = []
    w.changed.connect(w.saved.append)
    w.set_facts(FACTS)
    return w


def strip(window) -> StripConfig:
    """What the window asked for last."""
    return window.saved[-1].strips[0]


def choose(box, value):
    box.setCurrentIndex(box.findData(value))
    box.activated.emit(box.currentIndex())


def entries(box):
    return [box.itemText(i) for i in range(box.count())]


def test_showing_settings_changes_nothing(window):
    everything = Config(
        gpu="Dedicated",
        network="Wi-Fi",
        drives=("D",),
        strips=(
            StripConfig(
                design=Design.DIALS,
                display="LG/2",
                edge=Edge.TOP,
                layer=Layer.RESERVE,
                theme=Theme.LIGHT,
                opacity=0.25,
                blur=False,
                second_hand=True,
                order=tuple(reversed(GadgetId)),
                hidden=(GadgetId.CPU,),
            ),
            StripConfig(edge=Edge.LEFT),
        ),
    )
    window.set_config(everything)
    assert window.saved == []
    assert window.designs[Design.DIALS].isChecked()
    assert window.display.currentData() == "LG/2"
    assert window.edge.buttons[Edge.TOP].isChecked()
    assert window.layer.buttons[Layer.RESERVE].isChecked()
    assert window.tone.buttons[Theme.LIGHT].isChecked()
    assert window.transparency.value() == 75
    assert not window.blur.isChecked()
    assert window.second_hand.isChecked()
    assert window.gadgets.item(0).text() == "Network"
    assert window.gadgets.item(4).checkState() == Qt.CheckState.Unchecked
    assert window.gpu.currentText() == "Dedicated"
    assert window.network.currentText() == "Wi-Fi"
    assert [d for d, box in window._drive_boxes.items() if box.isChecked()] == ["D"]
    window.blur.click()  # everything else stays, the second strip too
    changed = replace(everything.strips[0], blur=True)
    assert window.saved == [replace(everything, strips=(changed, everything.strips[1]))]


def test_designs_show_their_widths(window):
    assert list(window.designs) == [Design.SLIVER, Design.DIALS, Design.PANELS, Design.WIDE]
    window.designs[Design.PANELS].click()
    assert strip(window).design is Design.PANELS


def test_place(window):
    assert entries(window.display) == ["Main display", "1: DELL U3818DW, 3840 x 2160", "2: LG/2, 2560 x 1440"]
    choose(window.display, "LG/2")
    assert strip(window).display == "LG/2"
    window.edge.buttons[Edge.TOP].click()
    assert strip(window).edge is Edge.TOP
    window.edge.buttons[Edge.FLOAT].click()
    assert strip(window) == StripConfig(edge=Edge.FLOAT, display="DELL/1", x=300, y=200)


def test_place_along_the_edge(window):
    def names():
        return [button.text() for button in window.align.buttons.values()]

    assert names() == ["Top", "Middle", "Bottom"]
    window.align.buttons[Align.END].click()
    assert strip(window).align is Align.END
    window.edge.buttons[Edge.BOTTOM].click()
    assert names() == ["Left", "Middle", "Right"]
    assert strip(window).align is Align.END
    window.edge.buttons[Edge.FLOAT].click()
    assert not window.align.isEnabled()


def test_position_along_the_edge_by_keyboard(window):
    assert window.along.value() == 50
    QTest.keyClick(window.along, Qt.Key.Key_Right)
    assert (strip(window).align, strip(window).along) == (Align.FREE, 0.51)
    assert not any(b.isChecked() for b in window.align.buttons.values())
    QTest.keyClick(window.along, Qt.Key.Key_Left)
    assert strip(window).align is Align.MIDDLE
    assert window.align.buttons[Align.MIDDLE].isChecked()
    QTest.keyClick(window.along, Qt.Key.Key_Home)
    assert strip(window).align is Align.START
    window.set_config(Config(strips=(StripConfig(align=Align.FREE, along=0.337),)))
    assert window.along.value() == 34
    window.second_hand.click()
    assert strip(window).along == 0.337  # not rounded by looking at it
    window.align.buttons[Align.END].click()
    assert (strip(window).align, window.along.value()) == (Align.END, 100)


def test_display_that_is_not_connected_stays_chosen(window):
    window.set_config(Config(strips=(StripConfig(display="gone"),)))
    assert window.display.currentText() == "Another display, not connected now"
    assert window.saved == []


def test_floating_strip_cannot_reserve_space(window):
    window.layer.buttons[Layer.RESERVE].click()
    assert strip(window).layer is Layer.RESERVE
    window.edge.buttons[Edge.FLOAT].click()
    assert not window.layer.buttons[Layer.RESERVE].isEnabled()
    assert window.layer.buttons[Layer.TOP].isChecked()
    assert "docked" in window.layer_note.text()


def test_glass(window):
    window.tone.buttons[Theme.LIGHT].click()
    window.transparency.setValue(95)
    window.blur.click()
    assert (strip(window).theme, strip(window).opacity, strip(window).blur) == (Theme.LIGHT, 0.05, False)
    window.transparency.setValue(0)
    assert strip(window).opacity == 0.9
    assert window.blur_note.isHidden()
    window.set_facts(replace(FACTS, blur_missing=True))
    assert not window.blur_note.isHidden()


def test_gadgets_are_turned_off_and_moved(window):
    window.gadgets.item(2).setCheckState(Qt.CheckState.Unchecked)
    assert strip(window).hidden == (GadgetId.CPU,)
    assert not window.up.isEnabled()
    window.gadgets.setCurrentRow(0)
    assert not window.up.isEnabled()
    window.down.click()
    assert strip(window).order[:3] == (GadgetId.CALENDAR, GadgetId.CLOCK, GadgetId.CPU)
    assert window.gadgets.currentRow() == 1
    window.up.click()
    assert strip(window).order == tuple(GadgetId)
    window.gadgets.model().moveRow(QModelIndex(), 0, QModelIndex(), 7)  # what dragging does
    assert strip(window).order[-1] is GadgetId.CLOCK
    assert strip(window).hidden == (GadgetId.CPU,)


def test_missing_gadgets_are_explained(window):
    assert window.gadget_note.isHidden()
    window.set_facts(replace(FACTS, left_out=(GadgetId.DRIVES, GadgetId.NETWORK), empty=(GadgetId.GPU,)))
    text = window.gadget_note.text()
    assert "no room along this edge: Drives, Network." in text
    window.set_config(Config(strips=(StripConfig(edge=Edge.FLOAT),)))
    assert "no room on this display: Drives, Network." in window.gadget_note.text()
    assert "no graphics card" in text


def test_sources(window):
    choose(window.gpu, "Integrated")
    choose(window.network, "Ethernet")
    assert (window.saved[-1].gpu, window.saved[-1].network) == ("Integrated", "Ethernet")
    window.set_facts(replace(FACTS, gpus=("Dedicated",)))
    assert window.gpu.currentText() == "Integrated (not found)"
    choose(window.gpu, "")
    assert window.saved[-1].gpu == ""


def test_drives(window):
    boxes = window._drive_boxes
    assert all(box.isChecked() for box in boxes.values())
    boxes["D"].click()
    assert window.saved[-1].drives == ("C", "E")
    boxes["C"].click()
    assert window.saved[-1].drives == ("E",)
    assert not boxes["E"].isEnabled()
    boxes["C"].click()
    boxes["D"].click()
    assert window.saved[-1].drives == ("C", "D", "E")
    assert not window.usual_drives.isChecked()
    window.usual_drives.click()
    assert window.saved[-1].drives == ()  # so that new drives show up
    assert window.usual_drives.isChecked()
    window.usual_drives.click()
    assert window.saved[-1].drives == ("C", "D", "E")


def test_drives_written_by_hand_are_kept(window):
    window.set_config(Config(drives=tuple("EXYZWVUC")))  # its own order, more than six, most of them not connected
    boxes = window._drive_boxes
    assert all(boxes[d].isChecked() == (d != "D") for d in "CDEUVWXYZ")
    boxes["D"].click()
    assert window.saved[-1].drives == tuple("EXYZWVUCD")
    boxes["C"].click()
    assert window.saved[-1].drives == tuple("EXYZWVUD")


def test_choosing_all_connected_drives_does_not_bring_back_others(window):
    window.set_config(Config(drives=("C", "D")))  # not F, which is not connected now
    window._drive_boxes["E"].click()
    assert window.saved[-1].drives == ("C", "D", "E")


def wheel_on(window, widget):
    at = QPointF(widget.mapTo(window, widget.rect().center()))
    QTest.wheelEvent(window.windowHandle(), at, QPoint(0, -120))
    QApplication.processEvents()


def test_wheel_scrolls_the_page_and_changes_nothing(window, monkeypatch):
    window.resize(window.width(), 300)
    window.show()
    bar = window.findChild(QScrollArea).verticalScrollBar()
    monkeypatch.setattr(type(window.display), "hasFocus", lambda _self: False)
    monkeypatch.setattr(type(window.transparency), "hasFocus", lambda _self: False)
    for widget in (window.display, window.gpu, window.network, window.transparency):
        assert not widget.focusPolicy() & Qt.FocusPolicy.WheelFocus & ~Qt.FocusPolicy.StrongFocus
        window.findChild(QScrollArea).ensureWidgetVisible(widget)
        bar.setValue(min(bar.value(), bar.maximum() - 60))
        before = bar.value()
        wheel_on(window, widget)
        assert bar.value() > before
    assert window.saved == []
    monkeypatch.setattr(type(window.transparency), "hasFocus", lambda _self: True)
    window.findChild(QScrollArea).ensureWidgetVisible(window.transparency)
    wheel_on(window, window.transparency)
    assert window.saved


def test_no_more_than_six_drives(window):
    window.set_facts(replace(FACTS, drives=tuple("CDEFGHI")))
    boxes = window._drive_boxes
    assert [d for d, box in boxes.items() if box.isChecked()] == list("CDEFGH")
    assert not boxes["I"].isEnabled()
    boxes["C"].click()
    boxes["I"].click()
    assert window.saved[-1].drives == tuple("DEFGHI")


def test_calendar(window):
    assert not window.events.isEnabled()  # no Outlook here
    assert "Google Calendar" in window.calendar_note.text()
    classic = Outlooks(classic=True, mail_app=MailApp.CLASSIC_OUTLOOK)
    window.set_facts(replace(FACTS, outlooks=classic))
    assert window.events.isChecked()
    window.events.click()
    assert window.saved[-1].outlook_events is False
    choose(window.calendar, CalendarApp.GOOGLE)
    assert window.saved[-1].calendar is CalendarApp.GOOGLE
    assert not window.events.isEnabled()
    window.set_facts(replace(FACTS, outlooks=Outlooks(new=True, mail_app=MailApp.NEW_OUTLOOK)))
    choose(window.calendar, CalendarApp.AUTOMATIC)
    assert "need classic Outlook" in window.calendar_note.text()
    window.set_facts(replace(FACTS, outlooks=classic, events_refused=True))
    window.events.click()
    assert "does not let winfo" in window.calendar_note.text()


def test_google_card_uses_the_clock_of_the_strip(window, monkeypatch):
    now = datetime(2031, 5, 1, 9)  # noqa: DTZ001
    monkeypatch.setattr("winfo.ui.google_card.local_now", lambda: now, raising=False)
    status = GoogleStatus(Link.CONNECTED, updated=now - timedelta(hours=3))
    window.set_facts(replace(FACTS, google=status))
    assert window.google.updated.text() == "Updated 3 hours ago"


def test_google_card(window):
    card, asked = window.google, []
    for name in ("file_wanted", "steps_wanted", "sign_in", "canceled", "disconnected"):
        getattr(card, name).connect(lambda n=name: asked.append(n))
    card.calendar_toggled.connect(lambda *what: asked.append(what))

    def show(link, **more):
        window.set_facts(replace(FACTS, google=GoogleStatus(link, **more)))
        return [b.text() for b in (card.main, card.other, card.disconnect_button) if not b.isHidden()]

    assert show(Link.NO_CLIENT) == ["Choose file", "Setup steps"]
    card.main.click()
    card.other.click()
    assert show(Link.READY, problem="Oh") == ["Connect Google Calendar", "Other file"]
    assert card.problem.text() == "Oh"
    card.main.click()
    assert show(Link.SIGNING_IN) == ["Cancel"]
    card.other.click()
    show(Link.CONNECTED, calendars=(Calendar("a", "R&D"),))
    box = card.boxes["a"]
    show(Link.CONNECTED, calendars=(Calendar("a", "R&D"),))
    assert card.boxes["a"] is box  # not made again each second
    assert box.accessibleName() == "R&D"
    assert box.shortcut().isEmpty()
    calendars = (Calendar("a", "<b>One</b>"), Calendar("b", "Two", False))
    updated = datetime.now() - timedelta(minutes=3, seconds=5)  # noqa: DTZ005
    assert show(Link.CONNECTED, name="you@example.com", calendars=calendars, updated=updated) == ["Disconnect"]
    assert card.updated.text() == "Updated 3 minutes ago"
    assert card.problem.isHidden()
    assert [(b.text(), b.isChecked()) for b in card.boxes.values()] == [("<b>One</b>", True), ("Two", False)]
    card.boxes["b"].click()
    card.disconnect_button.click()
    yesterday = datetime.now().replace(hour=18, minute=12) - timedelta(days=1)  # noqa: DTZ005
    assert show(Link.EXPIRED, updated=yesterday) == ["Sign in again", "Other file", "Disconnect"]
    assert card.text.text().endswith("Events were last updated yesterday at 6:12 PM.")
    assert card.boxes == {}
    card.main.click()
    assert asked == ["file_wanted", "steps_wanted", "sign_in", "canceled", ("b", True), "disconnected", "sign_in"]
    assert window.saved == []  # nothing of it is in the settings file


def test_link_card(window):
    card, asked = window.link, []
    card.added.connect(asked.append)
    card.canceled.connect(lambda: asked.append("canceled"))
    card.removed.connect(lambda: asked.append("removed"))

    def show(state, **more):
        window.set_facts(replace(FACTS, outlooks=classic, link=LinkStatus(state, **more)))
        return [b.text() for b in (card.add_button, card.cancel_button, card.remove_button) if not b.isHidden()]

    classic = Outlooks(classic=True, mail_app=MailApp.CLASSIC_OUTLOOK)
    assert show(LinkState.NONE) == ["Add"]
    assert window.events.isEnabled()
    card.field.setText("https://example.com/secret")
    card.add_button.click()
    QTest.keyClick(card.field, Qt.Key.Key_Return)
    assert show(LinkState.CHECKING) == ["Cancel"]
    assert not card.field.isEnabled()
    card.cancel_button.click()
    assert show(LinkState.NONE, problem="Oh") == ["Add"]
    assert (card.problem.text(), card.field.text()) == ("Oh", "https://example.com/secret")  # to be corrected
    updated = datetime.now() - timedelta(minutes=3, seconds=5)  # noqa: DTZ005
    assert show(LinkState.CONNECTED, name="<b>Work</b>", updated=updated) == ["Remove"]
    assert (card.text.text(), card.updated.text()) == ("<b>Work</b>", "Updated 3 minutes ago")
    assert not window.events.isEnabled()  # so that nothing shows twice
    assert "calendar link" in window.calendar_note.text()
    card.remove_button.click()
    show(LinkState.NONE)
    assert not card.field.isHidden()
    assert card.field.text() == ""
    card.field.undo()
    assert card.field.text() == ""  # nor can it be brought back
    assert asked == ["https://example.com/secret"] * 2 + ["canceled", "removed"]
    assert window.saved == []
