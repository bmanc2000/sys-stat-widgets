"""The part of the settings window that connects Google Calendar: the cards of mockups/google-events.html."""

from datetime import datetime
from typing import TYPE_CHECKING, override

from PySide6.QtCore import QRectF, QSignalBlocker, Qt, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from winfo.calendars import GoogleStatus, Link
from winfo.events import ago, clock
from winfo.ui import theme as themes
from winfo.ui.frosted import FONT_SIZE, Button, CheckBox, heading, note
from winfo.ui.painting import painting

if TYPE_CHECKING:
    from datetime import date

SETUP_STEPS = "https://github.com/bmanc2000/winfo/blob/main/docs/google-calendar-setup.md"
_TEXTS = {
    Link.NO_CLIENT: "Show your Google events in the calendar pop-up. winfo can read them but never change them.\n\n"
    "This needs a key that you make in your own Google account. The setup steps show how. Then choose the file you "
    "downloaded.",
    Link.READY: "Show your Google events in the calendar pop-up. winfo can read them but never change them.",
    Link.SIGNING_IN: "Finish signing in on the Google page that opened in your browser.",
    Link.EXPIRED: "Google needs you to sign in again.",
}


class GoogleCard(QFrame):
    file_wanted = Signal()
    steps_wanted = Signal()
    sign_in = Signal()
    canceled = Signal()
    disconnected = Signal()
    calendar_toggled = Signal(str, bool)

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("card")
        self._status = GoogleStatus()
        self.boxes: dict[str, CheckBox] = {}
        column = QVBoxLayout(self)
        column.setContentsMargins(16, 12, 16, 14)
        column.setSpacing(4)
        top = QHBoxLayout()
        top.setSpacing(8)
        top.addWidget(_Badge())
        top.addWidget(heading("Google Calendar"), 1)
        column.addLayout(top)
        self.text = note("")
        self.problem = note("")
        self.problem.setProperty("quiet", "late")
        column.addWidget(self.text)
        column.addWidget(self.problem)
        self._calendars = QVBoxLayout()
        self._calendars.setSpacing(2)
        column.addLayout(self._calendars)
        self.main, self.other = Button("", main=True), Button("")
        self.updated = note("")
        self.updated.setFont(themes.font(12))
        self.disconnect_button = Button("Disconnect")
        line = QHBoxLayout()
        line.setContentsMargins(0, 6, 0, 0)
        line.setSpacing(8)
        line.addWidget(self.main)
        line.addWidget(self.other)
        line.addWidget(self.updated, 1)
        line.addWidget(self.disconnect_button)
        line.addStretch()
        column.addLayout(line)
        self.main.clicked.connect(lambda: self._clicked(main=True))
        self.other.clicked.connect(lambda: self._clicked(main=False))
        self.disconnect_button.clicked.connect(self.disconnected)
        self._show()

    def set_status(self, status: GoogleStatus) -> None:
        if status != self._status:
            self._status = status
            self._show()
        elif status.link is Link.CONNECTED:
            self._show_updated(datetime.now())  # noqa: DTZ005 - local time, as on the clock

    def _clicked(self, main: bool) -> None:
        match self._status.link, main:
            case (Link.NO_CLIENT, True) | (Link.READY | Link.EXPIRED, False):
                self.file_wanted.emit()
            case Link.NO_CLIENT, False:
                self.steps_wanted.emit()
            case Link.SIGNING_IN, _:
                self.canceled.emit()
            case _:
                self.sign_in.emit()

    def _show(self) -> None:
        status, now = self._status, datetime.now()  # noqa: DTZ005 - local time, as on the clock
        link = status.link
        text = status.name if link is Link.CONNECTED else _TEXTS[link]
        if link is Link.EXPIRED and status.updated is not None:
            text += f" Events were last updated {_when(status.updated, now)}."
        _write(self.text, text)
        # The card says itself that the sign-in ran out.
        _write(self.problem, "" if link is Link.EXPIRED and status.problem == _TEXTS[link] else status.problem)
        main = {
            Link.NO_CLIENT: "Choose file",
            Link.READY: "Connect Google Calendar",
            Link.EXPIRED: "Sign in again",
        }.get(link, "")
        other = {
            Link.NO_CLIENT: "Setup steps",
            Link.READY: "Other file",
            Link.SIGNING_IN: "Cancel",
            Link.EXPIRED: "Other file",
        }.get(link, "")
        for button, name in ((self.main, main), (self.other, other)):
            button.setText(name)
            button.setVisible(bool(name))
        self.disconnect_button.setVisible(link in (Link.CONNECTED, Link.EXPIRED))
        self.updated.setVisible(link is Link.CONNECTED)
        self._show_updated(now)
        self._show_calendars()

    def _show_updated(self, now: datetime) -> None:
        updated = self._status.updated
        self.updated.setText(f"Updated {ago(updated, now)}" if updated else "Events are read when you look at them")

    def _show_calendars(self) -> None:
        calendars = self._status.calendars if self._status.link is Link.CONNECTED else ()
        if [(c.id, c.name) for c in calendars] != [(i, b.text()) for i, b in self.boxes.items()]:
            for box in self.boxes.values():
                box.hide()
                box.deleteLater()
            self.boxes = {}
            for calendar in calendars:
                box = CheckBox(calendar.name)
                box.toggled.connect(lambda on, c=calendar.id: self.calendar_toggled.emit(c, on))
                self._calendars.addWidget(box)
                self.boxes[calendar.id] = box
        for calendar in calendars:
            box = self.boxes[calendar.id]
            with QSignalBlocker(box):
                box.setChecked(calendar.chosen)


def _write(label: QLabel, text: str) -> None:
    label.setTextFormat(Qt.TextFormat.PlainText)  # some of it comes from Google
    label.setFont(themes.font_for(text.replace("\n", " "), FONT_SIZE))
    label.setText(text)
    label.setVisible(bool(text))


def _when(then: datetime, now: datetime) -> str:
    days = (now.date() - then.date()).days
    day = {0: "today", 1: "yesterday"}.get(days) or _date(then.date())
    return f"{day} at {clock(then)}"


def _date(day: date) -> str:
    return f"on {day:%B} {day.day}"


class _Badge(QWidget):
    """The same mark as in the pop-up."""

    def __init__(self) -> None:
        super().__init__()
        self.setFixedSize(18, 18)

    @override
    def paintEvent(self, _event) -> None:
        theme = self.window().theme
        with painting(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(themes.color(theme, "google"))
            p.drawEllipse(QRectF(self.rect()))
            p.setPen(themes.color(theme, "on_google"))
            p.setFont(themes.font(11, 700))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "G")
