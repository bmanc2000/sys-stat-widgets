"""The settings window by itself: what it shows, and what it asks for."""

from dataclasses import replace
from datetime import datetime, timedelta

import pytest
from PySide6.QtCore import QModelIndex, QPoint, QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel

from sys_stat_widgets.calendars import GoogleStatus, Link, LinkState, LinkStatus, MailApp, Outlooks
from sys_stat_widgets.config import (
    USUAL_GADGETS,
    Align,
    CalendarApp,
    Config,
    Design,
    Edge,
    GadgetId,
    Layer,
    StripConfig,
    Theme,
)
from sys_stat_widgets.google import Calendar
from sys_stat_widgets.placement import Display, Rect, part_of
from sys_stat_widgets.ui.settings import Facts, SettingsWindow, Tab
from sys_stat_widgets.updates import UpdateState, UpdateStatus
from sys_stat_widgets.version import __version__

STRONG = Qt.FocusPolicy.StrongFocus
SCREEN = Rect(0, 0, 2560, 1440)
FACTS = Facts(
    displays=(Display("DELL/1", SCREEN, SCREEN, True, 1.5, "DELL U3818DW"), Display("LG/2", SCREEN, SCREEN)),
    gpus=("Integrated", "Dedicated"),
    adapters=("Ethernet", "Wi-Fi"),
    drives=("C", "D", "E"),
)


@pytest.fixture
def window(qtbot):
    w = SettingsWindow(lambda _group: ("DELL/1", 300, 200))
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
                order=tuple(reversed(USUAL_GADGETS)),
                hidden=(GadgetId.CPU,),
            ),
            StripConfig(edge=Edge.LEFT, order=()),
        ),
    )
    window.set_config(everything)
    assert window.saved == []
    assert window.groups.design.buttons[Design.DIALS].isChecked()
    assert window.groups.floating.isHidden()
    assert window.groups.layer.buttons[Layer.RESERVE].isChecked()
    assert window.tone.buttons[Theme.LIGHT].isChecked()
    assert window.groups.transparency.value() == 75
    assert not window.groups.blur.isChecked()
    assert window.second_hand.isChecked()
    assert window.groups.gadgets.item(0).text() == "Network"
    assert window.groups.gadgets.item(4).checkState() == Qt.CheckState.Unchecked
    assert window.performance.gpu.currentText() == "Dedicated"
    assert window.performance.network.currentText() == "Wi-Fi"
    assert [d for d, box in window.performance.drive_boxes.items() if box.isChecked()] == ["D"]
    window.groups.blur.click()  # everything else stays, the second strip too
    changed = replace(everything.strips[0], blur=True)
    assert window.saved == [replace(everything, strips=(changed, everything.strips[1]))]


def test_designs_show_their_widths(window):
    buttons = window.groups.design.buttons
    assert list(buttons) == list(Design)
    assert [b.toolTip() for b in buttons.values()] == ["64 px wide", "104 px wide", "136 px wide", "300 px wide"]
    window.groups.design.buttons[Design.PANELS].click()
    assert strip(window).design is Design.PANELS


def test_floating_strip_cannot_reserve_space(window):
    page = window.groups
    assert all(b.isEnabled() for b in page.layer.buttons.values())
    page.layer.buttons[Layer.RESERVE].click()
    assert strip(window).layer is Layer.RESERVE
    window.set_config(Config(strips=(replace(strip(window), edge=Edge.FLOAT),)))
    assert not page.layer.buttons[Layer.RESERVE].isEnabled()
    assert page.layer.buttons[Layer.TOP].isChecked()
    assert "docked" in page.layer_note.text()
    window.set_config(Config(strips=(replace(strip(window), edge=Edge.LEFT),)))
    assert page.layer.buttons[Layer.RESERVE].isChecked()  # remembered


@pytest.mark.parametrize("edge", [Edge.LEFT, Edge.FLOAT])
def test_normal_window_is_for_every_strip(window, edge):
    window.set_config(Config(strips=(StripConfig(edge=edge),)))
    window.groups.layer.buttons[Layer.NORMAL].click()
    assert (strip(window).layer, strip(window).effective_layer) == (Layer.NORMAL, Layer.NORMAL)
    assert window.groups.layer.buttons[Layer.NORMAL].isChecked()


def test_direction_shows_only_for_a_floating_strip(window):
    page = window.groups
    assert page.floating.isHidden()
    window.set_config(Config(strips=(StripConfig(edge=Edge.FLOAT),)))
    assert not page.floating.isHidden()
    assert page.flat.buttons[False].isChecked()
    page.flat.buttons[True].click()
    assert strip(window).flat


def test_glass(window):
    window.tone.buttons[Theme.LIGHT].click()
    window.groups.transparency.setValue(95)
    window.groups.blur.click()
    assert (strip(window).theme, strip(window).opacity, strip(window).blur) == (Theme.LIGHT, 0.05, False)
    window.groups.transparency.setValue(0)
    assert strip(window).opacity == 0.9
    assert window.groups.blur_note.isHidden()
    window.set_facts(replace(FACTS, blur_missing=True))
    assert not window.groups.blur_note.isHidden()


def test_gadgets_are_turned_off_and_moved(window):
    window.groups.gadgets.item(2).setCheckState(Qt.CheckState.Unchecked)
    assert strip(window).hidden == (GadgetId.CPU,)
    assert not window.groups.up.isEnabled()
    window.groups.gadgets.setCurrentRow(0)
    assert not window.groups.up.isEnabled()
    window.groups.down.click()
    assert strip(window).order[:3] == (GadgetId.CALENDAR, GadgetId.CLOCK, GadgetId.CPU)
    assert window.groups.gadgets.currentRow() == 1
    window.groups.up.click()
    assert strip(window).order == USUAL_GADGETS
    window.groups.gadgets.model().moveRow(QModelIndex(), 0, QModelIndex(), 7)  # what dragging does
    assert strip(window).order[-1] is GadgetId.CLOCK
    assert strip(window).hidden == (GadgetId.CPU,)


def test_missing_gadgets_are_explained(window):
    assert window.groups.gadget_note.isHidden()
    window.set_facts(replace(FACTS, left_out=(GadgetId.DRIVES, GadgetId.NETWORK), empty=(GadgetId.GPU,)))
    text = window.groups.gadget_note.text()
    assert "no room along this edge: Drives, Network." in text
    window.set_config(Config(strips=(StripConfig(edge=Edge.FLOAT),)))
    assert "no room on this display: Drives, Network." in window.groups.gadget_note.text()
    assert "no graphics card" in text


def test_sources(window):
    choose(window.performance.gpu, "Integrated")
    choose(window.performance.network, "Ethernet")
    assert (window.saved[-1].gpu, window.saved[-1].network) == ("Integrated", "Ethernet")
    window.set_facts(replace(FACTS, gpus=("Dedicated",)))
    assert window.performance.gpu.currentText() == "Integrated (not found)"
    choose(window.performance.gpu, "")
    assert window.saved[-1].gpu == ""


def test_drives(window):
    boxes = window.performance.drive_boxes
    assert all(box.isChecked() for box in boxes.values())
    boxes["D"].click()
    assert window.saved[-1].drives == ("C", "E")
    boxes["C"].click()
    assert window.saved[-1].drives == ("E",)
    assert not boxes["E"].isEnabled()
    boxes["C"].click()
    boxes["D"].click()
    assert window.saved[-1].drives == ("C", "D", "E")
    assert not window.performance.usual_drives.isChecked()
    window.performance.usual_drives.click()
    assert window.saved[-1].drives == ()  # so that new drives show up
    assert window.performance.usual_drives.isChecked()
    window.performance.usual_drives.click()
    assert window.saved[-1].drives == ("C", "D", "E")


def test_drives_written_by_hand_are_kept(window):
    window.set_config(Config(drives=tuple("EXYZWVUC")))  # its own order, more than six, most of them not connected
    boxes = window.performance.drive_boxes
    assert all(boxes[d].isChecked() == (d != "D") for d in "CDEUVWXYZ")
    boxes["D"].click()
    assert window.saved[-1].drives == tuple("EXYZWVUCD")
    boxes["C"].click()
    assert window.saved[-1].drives == tuple("EXYZWVUD")


def test_choosing_all_connected_drives_does_not_bring_back_others(window):
    window.set_config(Config(drives=("C", "D")))  # not F, which is not connected now
    window.performance.drive_boxes["E"].click()
    assert window.saved[-1].drives == ("C", "D", "E")


def wheel_on(window, widget):
    at = QPointF(widget.mapTo(window, widget.rect().center()))
    QTest.wheelEvent(window.windowHandle(), at, QPoint(0, -120))
    QApplication.processEvents()


def test_wheel_scrolls_the_page_and_changes_nothing(window, monkeypatch):
    window.set_config(TWO)
    window.resize(window.width(), 330)
    window.show()
    boxes = {window.groups.others, window.groups.transparency}
    assert not {w for w in (*boxes, window.performance.gpu) if w.focusPolicy() & Qt.FocusPolicy.WheelFocus & ~STRONG}
    page, bar = window.groups, window.groups.verticalScrollBar()
    assert bar.maximum() > 60
    for kind in (type(page.others), type(page.transparency)):
        monkeypatch.setattr(kind, "hasFocus", lambda _self: False)
    for widget in boxes:
        page.ensureWidgetVisible(widget)
        bar.setValue(min(bar.value(), bar.maximum() - 60))
        before = bar.value()
        wheel_on(window, widget)
        assert bar.value() > before
    assert window.saved == []
    monkeypatch.setattr(type(page.transparency), "hasFocus", lambda _self: True)
    page.ensureWidgetVisible(page.transparency)
    wheel_on(window, page.transparency)
    assert window.saved


def test_no_more_than_six_drives(window):
    window.set_facts(replace(FACTS, drives=tuple("CDEFGHI")))
    boxes = window.performance.drive_boxes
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
    assert "does not let sys-stat-widgets" in window.calendar_note.text()


def test_google_card_uses_the_clock_of_the_strip(window, monkeypatch):
    now = datetime(2031, 5, 1, 9)  # noqa: DTZ001
    monkeypatch.setattr("sys_stat_widgets.ui.google_card.local_now", lambda: now, raising=False)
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


def test_updates(window):
    part, asked = window.updates, []
    part.check_wanted.connect(lambda: asked.append("check"))
    part.update_wanted.connect(lambda: asked.append("update"))
    button = part.button

    def show(state, **more):
        window.set_facts(replace(FACTS, update=UpdateStatus(state, **more)))
        return button.text(), button.isEnabled()

    window.show_tab(Tab.GENERAL)
    assert any(__version__ in label.text() for label in part.findChildren(QLabel))
    assert show(UpdateState.IDLE) == ("Check for updates", True)
    assert part.problem.isHidden()
    button.setFocus()
    button.click()
    assert show(UpdateState.CHECKING) == ("Check for updates", False)
    assert window.focusWidget() is not button
    assert show(UpdateState.UP_TO_DATE) == ("Check for updates", True)
    assert part.text.text() == "sys-stat-widgets is up to date."
    assert window.focusWidget() is button  # for the keyboard, to go on where it was
    assert show(UpdateState.AVAILABLE, version="9.8.7") == ("Update to 9.8.7", True)
    assert part.text.text().startswith("Version 9.8.7 is available.")
    assert button.accessibleDescription() == part.text.text()
    button.click()
    assert show(UpdateState.UPDATING, version="9.8.7") == ("Check for updates", False)
    assert part.text.text().startswith("Updating. sys-stat-widgets closes and starts again.")
    window.start_at_login.setFocus()
    assert show(UpdateState.FAILED, problem="Oh") == ("Check for updates", True)
    assert window.focusWidget() is window.start_at_login  # the user went on
    assert (part.text.isHidden(), part.problem.text(), button.accessibleDescription()) == (True, "Oh", "Oh")
    button.click()
    show(UpdateState.AVAILABLE, version="9.8.7", installed=False)
    assert button.isHidden()
    assert "source folder" in part.text.text()
    assert asked == ["check", "update", "check"]
    assert window.saved == []


# --- pages and groups -------------------------------------------------------------------------

CPU, GPU, CLOCK, CALENDAR = GadgetId.CPU, GadgetId.GPU, GadgetId.CLOCK, GadgetId.CALENDAR
TWO = Config(
    strips=(
        StripConfig(name="Speed", edge=Edge.LEFT, order=(CPU, GPU), hidden=(GPU,)),
        StripConfig(name="Time", order=(CLOCK, CALENDAR), second_hand=True),
    )
)


@pytest.fixture
def two(window):
    window.set_config(TWO)
    return window


def rows(window):
    return [(g.value, on) for g, on in window.groups._listed_gadgets()]


def test_tabs_by_keyboard(window, qtbot):
    window.show()
    window.activateWindow()
    qtbot.waitUntil(lambda: QApplication.focusWidget() is not None)
    assert (window.width(), window.height()) == (740, 600)  # Qt's offscreen display is 800 wide
    assert window.tab is Tab.GROUPS
    assert window.focusWidget() is window.tabs.buttons[Tab.GROUPS]
    QTest.keyClick(window.focusWidget(), Qt.Key.Key_Down)
    assert window.tab is Tab.PERFORMANCE
    assert window.performance.gpu.isVisible()
    QTest.keyClick(window.focusWidget(), Qt.Key.Key_Down)
    QTest.keyClick(window.focusWidget(), Qt.Key.Key_Down)
    assert window.tab is Tab.GENERAL  # Claude has nothing to show
    assert window.start_at_login.isVisible()


def test_settings_for_every_group_alike(two):
    two.tone.buttons[Theme.LIGHT].click()
    two.performance.minutes.buttons[5].click()
    assert two.second_hand.isChecked()
    two.second_hand.click()
    for s in two.saved[-1].strips:
        assert (s.theme, s.graph_minutes, s.second_hand) == (Theme.LIGHT, 5, False)
    two.groups.blur.click()  # the pages know of each other's changes
    assert [(s.blur, s.theme) for s in two.saved[-1].strips] == [(False, Theme.LIGHT), (True, Theme.LIGHT)]


def test_a_group_is_chosen_and_changed_by_itself(two):
    two.groups.map.blocks[1].click()
    assert two.groups.name.text() == "Time"
    assert two.saved == []
    two.groups.design.buttons[Design.PANELS].click()
    assert two.saved[-1].strips == (TWO.strips[0], replace(TWO.strips[1], design=Design.PANELS))
    two.show_group(0)
    assert two.groups.name.text() == "Speed"


def test_rename(two):
    two.groups.name.selectAll()
    QTest.keyClicks(two.groups.name, "R&D")
    assert two.saved[-1].strips[0].name == "R&D"
    assert two.groups.map.blocks[0].title == "R&D"
    two.groups.name.clear()
    two.groups.name.textEdited.emit("")
    assert two.groups.map.blocks[0].title == "Group 1"
    assert two.groups.name.placeholderText() == "Group 1"


def test_new_group(two):
    two.groups.new.click()
    new = two.saved[-1].strips[2]
    assert (new.name, new.order) == ("Group 3", ())
    assert two.groups.group == 2
    assert "no gadgets" in two.groups.gadget_note.text()
    for _ in range(9):
        two.groups.new.click()
    assert len(two.saved[-1].strips) == 8
    assert not two.groups.new.isEnabled()


def test_delete_and_undo(two):
    assert two.groups.delete.isEnabled()
    two.show_group(1)
    two.groups.delete.click()
    assert two.saved[-1].strips == TWO.strips[:1]
    assert not two.groups.delete.isEnabled()  # the last one
    assert "Time was deleted" in two.groups.notice.text.text()
    assert ("clock", False) in rows(two)
    two.groups.notice.yes.click()
    assert two.saved[-1] == TWO
    assert two.groups.group == 1
    assert two.groups.notice.isHidden()


def test_undo_leaves_a_gadget_where_it_went_meanwhile(two):
    two.show_group(1)
    two.groups.delete.click()
    clock = [g for g, _ in rows(two)].index("clock")
    two.groups.gadgets.item(clock).setCheckState(Qt.CheckState.Checked)
    two.groups.notice.yes.click()
    assert [s.shown for s in two.saved[-1].strips] == [(CPU, CLOCK), (CALENDAR,)]


def test_gadgets_of_other_groups_can_be_moved_here(two):
    assert rows(two)[:2] == [("cpu", True), ("gpu", False)]
    assert ("clock", False) not in rows(two)
    assert entries(two.groups.others) == ["Clock (Time)", "Calendar (Time)"]
    choose(two.groups.others, "calendar")
    two.groups.move_here.click()
    assert [s.shown for s in two.saved[-1].strips] == [(CPU, CALENDAR), (CLOCK,)]
    two.groups.move_here.click()
    assert two.groups.others_row.isHidden()


def test_a_gadget_that_is_off_has_no_place_to_move_to(two):
    two.groups.gadgets.setCurrentRow(1)
    assert two.groups.up.isEnabled()
    assert not two.groups.down.isEnabled()
    two.groups.gadgets.setCurrentRow(2)
    assert not two.groups.up.isEnabled()
    two.groups.gadgets.item(2).setCheckState(Qt.CheckState.Checked)
    assert two.saved[-1].strips[0].order == (CPU, GPU, GadgetId.MEMORY)
    assert two.groups.up.isEnabled()


def test_arranging_is_asked_first(two, qtbot):
    asked = []
    two.arrange_requested.connect(lambda: asked.append(1))
    two.groups.arrange.click()
    assert "Performance and Time" in two.groups.notice.text.text()
    two.groups.notice.no.click()
    assert asked == []
    two.groups.arrange.click()
    two.groups.notice.yes.click()
    assert asked == [1]
    assert two.saved == []


def test_hidden_group_can_be_shown_again(two):
    two.groups.shown.click()
    assert two.saved[-1].strips[0].visible is False
    two.groups.shown.click()
    assert two.saved[-1] == TWO


# --- the map ----------------------------------------------------------------------------------

PLACES = (("DELL/1", Rect(0, 0, 64, 900)), ("LG/2", Rect(2496, 1000, 64, 440)))


@pytest.fixture
def mapped(two):
    two.set_facts(replace(FACTS, places=PLACES))
    two.show()
    return two.groups.map


def pull(block, to):
    """Drag a block so that the point at 10, 10 of it is at ``to`` in the map."""
    grab = QPoint(10, 10)
    QTest.mousePress(block, Qt.MouseButton.LeftButton, pos=grab)
    for part in (0.5, 1):
        at = block.pos() + (to - grab - block.pos()) * part
        QTest.mouseMove(block, block.mapFromParent(at + grab))
        QApplication.processEvents()
    QTest.mouseRelease(block, Qt.MouseButton.LeftButton, pos=grab)


def test_map_shows_where_the_groups_are(mapped):
    speed, time = (b.geometry() for b in mapped.blocks)
    assert speed.left() == 4
    assert time.right() == mapped.width() - 5
    assert speed.height() > time.height() > 20
    assert mapped.blocks[0].isChecked()
    assert not mapped.grab().isNull()


@pytest.mark.parametrize("count", range(1, 9))
def test_blocks_never_cover_each_other(window, count):
    window.show()
    for edge in Edge:
        strips = tuple(StripConfig(edge=edge if n % 2 else Edge.RIGHT, order=()) for n in range(count))
        window.set_config(Config(strips=strips))
        blocks = [
            b.geometry() for b, s in zip(window.groups.map.blocks, strips, strict=True) if s.edge is not Edge.FLOAT
        ]
        assert not [1 for i, a in enumerate(blocks) for b in blocks[i + 1 :] if a.intersects(b)]
        assert all(window.groups.map.rect().contains(b) for b in blocks)


def test_group_is_dragged_in_the_map(two, mapped):
    asked = []
    two.groups._drop = lambda *place: asked.append(place) or replace(TWO.strips[0], edge=place[2])
    middle = mapped.width() // 2
    pull(mapped.blocks[0], QPoint(middle - 20, 60))  # the right edge of the first display
    ((group, display, edge, part),) = asked
    assert (group, display, edge) == (0, "DELL/1", Edge.RIGHT)
    assert 0 < part <= 1
    assert two.saved[-1].strips[0].edge is Edge.RIGHT


def test_map_shows_floating_groups_as_they_lie(two, mapped):
    upright, flat = (replace(s, edge=Edge.FLOAT, flat=f) for s, f in zip(TWO.strips, (False, True), strict=True))
    two.set_config(replace(TWO, strips=(upright, flat)))
    places = (("DELL/1", Rect(640, 144, 64, 900)), ("LG/2", Rect(900, 720, 1600, 64)))
    two.set_facts(replace(FACTS, places=places))
    first, second = (b.geometry() for b in mapped.blocks)
    assert first.height() > 26 == second.height()
    assert second.width() > first.width() == 92
    saved = len(two.saved)
    grab = second.topLeft() + QPoint(10, 10)
    pull(mapped.blocks[1], grab + QPoint(0, 8))  # it goes where it is put
    (floated,) = (c.strips[1] for c in two.saved[saved:])
    assert floated.flat
    assert abs(floated.x - 900) < 20
    assert abs(floated.y - 720 - 8 * 1440 / 120) < 20


def test_group_dropped_in_the_middle_of_the_map_floats(two, mapped):
    pull(mapped.blocks[1], QPoint(round(mapped.width() * 0.75), 60))
    floated = two.saved[-1].strips[1]
    assert (floated.edge, floated.display) == (Edge.FLOAT, "LG/2")
    assert 0 < floated.x < 2560
    assert 0 < floated.y < 1440
    assert two.groups.group == 1  # and it is chosen


# --- the map by keyboard ----------------------------------------------------------------------

LEFT, RIGHT, UP, DOWN = Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down
CTRL = Qt.KeyboardModifier.ControlModifier


@pytest.fixture
def steer(two, mapped):
    """Gives a group a place, presses keys on it in the map, and gives its settings then."""

    def press(keys, held=Qt.KeyboardModifier.NoModifier, **place):
        if place:
            two.set_config(replace(TWO, strips=(replace(TWO.strips[0], **place), TWO.strips[1])))
        for key in keys:
            QTest.keyClick(mapped.blocks[0], key, held)
        return two.groups._config.strips[0]

    return press


def test_arrow_keys_slide_a_group_along_its_edge(steer):
    moved = steer([UP], edge=Edge.LEFT)
    assert (moved.edge, moved.align, moved.along) == (Edge.LEFT, Align.FREE, 0.45)
    assert steer([DOWN]).align is Align.MIDDLE
    assert steer([DOWN] * 10).align is Align.END
    moved = steer([LEFT, LEFT], edge=Edge.BOTTOM, align=Align.FREE, along=0.337)
    assert (moved.edge, moved.along) == (Edge.BOTTOM, 0.237)


@pytest.mark.parametrize(
    ("edge", "align", "key", "expected"),
    [
        (Edge.LEFT, Align.START, UP, (Edge.TOP, 0)),
        (Edge.LEFT, Align.END, DOWN, (Edge.BOTTOM, 0)),
        (Edge.RIGHT, Align.START, UP, (Edge.TOP, 1)),
        (Edge.TOP, Align.START, LEFT, (Edge.LEFT, 0)),
        (Edge.BOTTOM, Align.END, RIGHT, (Edge.RIGHT, 1)),
    ],
)
def test_arrow_keys_go_round_a_corner(steer, edge, align, key, expected):
    moved = steer([key], edge=edge, align=align)
    assert (moved.edge, part_of(moved)) == expected
    assert moved.display == ""  # the main one, as before


def test_arrow_keys_cross_the_displays(steer):
    moved = steer([RIGHT], edge=Edge.LEFT, align=Align.START)
    assert (moved.edge, moved.display, part_of(moved)) == (Edge.RIGHT, "", 0)
    moved = steer([RIGHT])
    assert (moved.edge, moved.display, part_of(moved)) == (Edge.LEFT, "LG/2", 0)
    steer([RIGHT])
    last = steer([RIGHT])
    assert (last.edge, last.display) == (Edge.RIGHT, "LG/2")
    assert steer([RIGHT]) == last  # there is none beyond
    assert steer([LEFT, LEFT]).display == "DELL/1"
    top = steer([UP], edge=Edge.TOP)
    assert top.edge is Edge.TOP  # the map has nothing above
    assert steer([DOWN]).edge is Edge.BOTTOM


def test_arrow_keys_move_a_floating_group_and_dock_it_at_the_edge(steer):
    moved = steer([RIGHT, DOWN], edge=Edge.FLOAT, x=640, y=144)
    assert (moved.edge, moved.x, moved.y) == (Edge.FLOAT, 640 + 128, 144 + 72)
    assert steer([UP] * 2).edge is Edge.FLOAT
    moved = steer([UP])
    assert moved.edge is Edge.TOP
    assert part_of(moved) == pytest.approx(768 / (2560 - 64), abs=0.001)
    assert steer([RIGHT] * 20, edge=Edge.FLOAT, x=640, y=144).edge is Edge.RIGHT


def test_ctrl_with_an_arrow_key_undocks(steer):
    moved = steer([RIGHT], CTRL, edge=Edge.LEFT)
    assert (moved.edge, moved.display, moved.x, moved.y) == (Edge.FLOAT, "DELL/1", 300, 200)
    assert steer([RIGHT], CTRL).x == 300 + 128  # one that floats already just moves


def test_keys_choose_the_group_they_move(two, mapped):
    QTest.keyClick(mapped.blocks[1], UP)
    assert two.groups.group == 1
    assert [b.isChecked() for b in mapped.blocks] == [False, True]
    assert [s.along for s in two.saved[-1].strips] == [0.5, 0.45]
    saved = len(two.saved)
    QTest.keyClick(mapped.blocks[1], Qt.Key.Key_Left, Qt.KeyboardModifier.AltModifier)
    assert len(two.saved) == saved


def test_tab_reaches_every_group_in_the_map(two, mapped, qtbot):
    two.activateWindow()
    qtbot.waitUntil(lambda: QApplication.focusWidget() is not None)
    mapped.blocks[0].setFocus()
    QTest.keyClick(mapped.blocks[0], Qt.Key.Key_Tab)
    assert two.focusWidget() is mapped.blocks[1]
    assert mapped.blocks[0].isChecked()  # looking does not choose
    QTest.keyClick(mapped.blocks[1], Qt.Key.Key_Space)
    assert two.groups.group == 1
    QTest.keyClick(mapped.blocks[1], Qt.Key.Key_Space)
    assert mapped.blocks[1].isChecked()
    assert "arrow keys" in mapped.blocks[1].accessibleDescription()
    QTest.keyClick(mapped.blocks[1], Qt.Key.Key_Tab)
    assert two.focusWidget() is two.groups.new
