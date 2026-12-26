"""The part of the settings window that looks for a new version and starts the update."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QVBoxLayout, QWidget

from sys_stat_widgets.ui.frosted import Button, note
from sys_stat_widgets.updates import UpdateState, UpdateStatus
from sys_stat_widgets.version import __version__

_TEXTS = {
    UpdateState.IDLE: "GitHub is asked for the latest version only when you click.",
    UpdateState.CHECKING: "Checking for updates\N{HORIZONTAL ELLIPSIS}",
    UpdateState.UP_TO_DATE: "sys-stat-widgets is up to date.",
    UpdateState.AVAILABLE: "Version {version} is available. To update, sys-stat-widgets closes and starts again. "
    "Your settings are kept.",
    UpdateState.UPDATING: "Updating. sys-stat-widgets closes and starts again. A window shows how far it is.",
}
_FROM_SOURCE = "Version {version} is available. This sys-stat-widgets runs from a source folder, so update it there."


class UpdatePart(QWidget):
    check_wanted = Signal()
    update_wanted = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._status = UpdateStatus()
        self._focus_went_to: QWidget | None = None  # when the button was disabled under the user's keys
        self.text, self.problem = note(""), note("")
        self.problem.setProperty("quiet", "late")
        self.button = Button("")
        self.button.clicked.connect(self._clicked)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(6)
        for widget in (note(f"sys-stat-widgets {__version__}"), self.text, self.problem):
            column.addWidget(widget)
        column.addWidget(self.button, 0, Qt.AlignmentFlag.AlignLeft)
        self._show()

    def set_status(self, status: UpdateStatus) -> None:
        if status != self._status:
            self._status = status
            self._show()

    def _clicked(self) -> None:
        available = self._status.state is UpdateState.AVAILABLE
        (self.update_wanted if available else self.check_wanted).emit()

    def _show(self) -> None:
        status = self._status
        available = status.state is UpdateState.AVAILABLE
        text = _FROM_SOURCE if available and not status.installed else _TEXTS.get(status.state, "")
        self.text.setText(text.format(version=status.version))
        self.text.setVisible(bool(text))
        self.problem.setText(status.problem)
        self.problem.setVisible(bool(status.problem))
        self.button.setText(f"Update to {status.version}" if available else "Check for updates")
        self.button.setAccessibleDescription(status.problem or self.text.text())
        self.button.setVisible(status.installed or not available)
        self._enable(status.state not in (UpdateState.CHECKING, UpdateState.UPDATING))

    def _enable(self, on: bool) -> None:
        """A disabled button loses the keyboard's focus. It gets it back, unless the user went on elsewhere."""
        window = self.window()
        had_focus = window.focusWidget() is self.button
        self.button.setEnabled(on)
        if not on and had_focus:
            self._focus_went_to = window.focusWidget()
        elif on and self._focus_went_to is not None:
            if window.focusWidget() is self._focus_went_to:
                self.button.setFocus()
            self._focus_went_to = None
