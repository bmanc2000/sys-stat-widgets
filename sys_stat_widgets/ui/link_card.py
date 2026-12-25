"""The part of the settings window for the link to a published Outlook calendar, as in mockups/groups.html."""

from typing import TYPE_CHECKING, override

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from sys_stat_widgets.calendars import LinkState, LinkStatus
from sys_stat_widgets.events import ago
from sys_stat_widgets.ui import theme as themes
from sys_stat_widgets.ui.frosted import FONT_SIZE, Button, Field, heading, note
from sys_stat_widgets.ui.painting import painting
from sys_stat_widgets.win32.localtime import local_now

if TYPE_CHECKING:
    from datetime import datetime

_TEXTS = {
    LinkState.NONE: "Paste the link from Outlook on the web: Settings, Calendar, Shared calendars, Publish a calendar. "
    "Either link works. sys-stat-widgets keeps it encrypted.",
    LinkState.CHECKING: "Checking the link\N{HORIZONTAL ELLIPSIS}",
}


class LinkCard(QFrame):
    added = Signal(str)  # what the user has pasted
    canceled = Signal()
    removed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("card")
        self._status = LinkStatus()
        column = QVBoxLayout(self)
        column.setContentsMargins(16, 12, 16, 14)
        column.setSpacing(4)
        top = QHBoxLayout()
        top.setSpacing(8)
        top.addWidget(_Badge())
        top.addWidget(heading("Outlook calendar link"), 1)
        column.addLayout(top)
        self.text, self.problem = note(""), note("")
        self.problem.setProperty("quiet", "late")
        column.addWidget(self.text)
        column.addWidget(self.problem)
        self.field = Field("Link to the published calendar", "https://outlook.office365.com/\N{HORIZONTAL ELLIPSIS}")
        self.add_button, self.cancel_button = Button("Add", main=True), Button("Cancel")
        self.updated = note("")
        self.updated.setFont(themes.font(12))
        self.remove_button = Button("Remove")
        line = QHBoxLayout()
        line.setContentsMargins(0, 6, 0, 0)
        line.setSpacing(8)
        line.addWidget(self.field, 1)
        line.addWidget(self.add_button)
        line.addWidget(self.cancel_button)
        line.addWidget(self.updated, 1)
        line.addWidget(self.remove_button)
        column.addLayout(line)
        self.field.returnPressed.connect(self._add)
        self.add_button.clicked.connect(self._add)
        self.cancel_button.clicked.connect(self.canceled)
        self.remove_button.clicked.connect(self.removed)
        self._show()

    def set_status(self, status: LinkStatus) -> None:
        if status != self._status:
            self._status = status
            self._show()
        elif status.state is LinkState.CONNECTED:
            self._show_updated(local_now())

    def _add(self) -> None:
        self.added.emit(self.field.text())

    def _show(self) -> None:
        status = self._status
        connected, checking = (status.state is s for s in (LinkState.CONNECTED, LinkState.CHECKING))
        _write(self.text, (status.name or "Calendar") if connected else _TEXTS[status.state])
        _write(self.problem, status.problem)
        if connected:
            self.field.setText("")  # it is not shown again, nor brought back by undoing
        self.field.setVisible(not connected)
        self.field.setEnabled(not checking)
        self.add_button.setVisible(not connected and not checking)
        self.cancel_button.setVisible(checking)
        self.remove_button.setVisible(connected)
        self.updated.setVisible(connected)
        self._show_updated(local_now())

    def _show_updated(self, now: datetime) -> None:
        updated = self._status.updated
        self.updated.setText(f"Updated {ago(updated, now)}" if updated else "Events are read when you look at them")


def _write(label: QLabel, text: str) -> None:
    label.setTextFormat(Qt.TextFormat.PlainText)  # some of it comes from the calendar
    label.setFont(themes.font_for(text, FONT_SIZE))
    label.setText(text)
    label.setVisible(bool(text))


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
            p.setBrush(themes.color(theme, "outlook"))
            p.drawRoundedRect(QRectF(self.rect()), 4, 4)
            p.setPen(themes.color(theme, "on_outlook"))
            p.setFont(themes.font(11, 700))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "O")
