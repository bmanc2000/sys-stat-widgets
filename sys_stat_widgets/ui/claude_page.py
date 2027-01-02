"""The part of the settings window about Claude: the chart, the limits, and where the numbers come from."""

from typing import TYPE_CHECKING, override

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import QBoxLayout, QHBoxLayout, QVBoxLayout, QWidget

from sys_stat_widgets.claude.setup import ClaudeStatus, Line
from sys_stat_widgets.config import CLAUDE_DAYS, ClaudeMeasure, ClaudeSplit, Config
from sys_stat_widgets.ui.frosted import Button, CheckBox, Choices, Slider, heading, label, note
from sys_stat_widgets.ui.pair_chooser import PairChooser

if TYPE_CHECKING:
    from PySide6.QtGui import QResizeEvent

_TWO_COLUMNS = 480  # from this width on
_LINES = {
    Line.OURS: "Claude Code status line: connected",
    Line.CLAUDE_USAGE: "Claude Code status line: connected through claude-usage",
    Line.OTHER: "Claude Code already has another status line. sys-stat-widgets leaves it alone.",
    Line.UNREADABLE: "Claude Code's settings.json can't be read. sys-stat-widgets leaves it alone.",
    Line.NO_CLAUDE: "Claude Code was not found on this PC.",
}
_NOT_CONNECTED = (
    "Claude Code status line: not connected\n\nIt shows your limits in Claude Code and tells them to sys-stat-widgets. "
    "Connecting adds sys-stat-widgets-statusline to Claude Code's settings.json, after keeping a copy."
)
_NO_FOLDER = "Claude Code's folder was not found on this PC, so there is no sign-in to ask Anthropic with."
_NOT_RUNNING = "Anthropic is asked only while a Claude gadget can be seen. Show one to check now."


class ClaudePage(QWidget):
    changed = Signal(object)  # the settings the user changed, by their names in Config
    colors_tried = Signal(object)  # see ``PairChooser.tried``
    line_wanted = Signal()
    line_unwanted = Signal()
    check_wanted = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._config = Config()
        self._status = ClaudeStatus()

        self.measure = Choices({ClaudeMeasure.COST: "Cost", ClaudeMeasure.TOKENS: "Tokens"})
        self.measure.chosen.connect(lambda measure: self._change(claude_measure=measure))
        self.split = Choices({ClaudeSplit.TYPE: "By type", ClaudeSplit.MODEL: "By model"})
        self.split.setToolTip("What the colors in the bars stand for: types of token, or models")
        self.split.chosen.connect(lambda split: self._change(claude_split=split))
        self.days = Choices({days: f"{days} days" for days in CLAUDE_DAYS})
        self.days.chosen.connect(lambda days: self._change(claude_days=days))
        self.mode = Choices({True: "By load", False: "Plain"})
        self.mode.setAccessibleName("Color of limits")
        self.mode.chosen.connect(lambda on: self._change(claude_color_by_load=on))
        self.pair = PairChooser("claude_color_low", "claude_color_high")
        self.pair.changed.connect(lambda values: self._change(**values))
        self.pair.tried.connect(self.colors_tried)
        self.limits_title = heading("")
        self.warn, self.critical = Slider(), Slider()
        for slider, name in ((self.warn, "Amber"), (self.critical, "Red")):
            slider.setAccessibleName(f"{name} from this percentage on")
            slider.setRange(0, 100)
            slider.setPageStep(5)
        # One takes the other along, as red never comes before amber.
        self.warn.valueChanged.connect(
            lambda v: self._change(claude_warn=float(v), claude_critical=max(self._config.claude_critical, float(v)))
        )
        self.critical.valueChanged.connect(
            lambda v: self._change(claude_critical=float(v), claude_warn=min(self._config.claude_warn, float(v)))
        )
        self.line = note("")
        self.problem = note("")
        self.problem.setProperty("quiet", "late")
        self.connect_button, self.disconnect_button = Button("Connect"), Button("Disconnect")
        self.connect_button.clicked.connect(self.line_wanted)
        self.disconnect_button.clicked.connect(self.line_unwanted)
        self.backup = CheckBox("Ask Anthropic when that is old")
        self.backup.setToolTip("With Claude Code's own sign-in, which is sent to Anthropic only")
        self.backup.toggled.connect(lambda on: self._change(claude_backup_source=on))
        self.renew = CheckBox("Renew Claude Code's sign-in when it expires")
        self.renew.setToolTip(
            "Runs Claude Code in the background with a tiny message. That uses a little of your plan "
            "and can start a 5-hour window."
        )
        self.renew.toggled.connect(lambda on: self._change(claude_renew_sign_in=on))
        self.check_button, self.check_note = Button("Check now"), note("")
        self.check_button.clicked.connect(self.check_wanted)
        self.history = note("")  # only what is wrong with it

        self._columns = QBoxLayout(QBoxLayout.Direction.TopToBottom, self)
        self._columns.setContentsMargins(0, 0, 0, 0)
        self._columns.setSpacing(12)
        left = _column(heading("Chart"), self.measure, self.split, self.days, heading("Color of limits"))
        self.plain = QWidget()
        sliders = QVBoxLayout(self.plain)
        sliders.setContentsMargins(0, 0, 0, 0)
        sliders.setSpacing(6)
        sliders.addWidget(self.limits_title)
        names = label("Amber"), label("Red")
        for name, slider in zip(names, (self.warn, self.critical), strict=True):
            name.setMinimumWidth(max(n.sizeHint().width() for n in names))
            sliders.addLayout(_row(name, slider))
        for widget in (self.mode, self.pair, self.plain):
            left.addWidget(widget)
        left.addStretch()
        right = _column(heading("Where limits come from"), self.line, self.problem)
        for button in (self.connect_button, self.disconnect_button):
            right.addWidget(button, 0, Qt.AlignmentFlag.AlignLeft)
        right.addWidget(self.backup)
        right.addWidget(self.renew)
        right.addWidget(self.check_button, 0, Qt.AlignmentFlag.AlignLeft)
        right.addWidget(self.check_note)
        right.addWidget(self.history)
        right.addStretch()
        self._columns.addLayout(left, 1)
        self._columns.addLayout(right, 1)
        self._fill()
        self._show_status()

    def set_config(self, config: Config) -> None:
        self._config = config
        self._fill()

    def set_status(self, status: ClaudeStatus) -> None:
        if status != self._status:
            self._status = status
            self._show_status()

    def _change(self, **values: object) -> None:
        if any(getattr(self._config, name) != value for name, value in values.items()):
            self.changed.emit(values)

    def _fill(self) -> None:
        """Show the settings as they are, without taking that for a change by the user."""
        config = self._config
        blockers = [QSignalBlocker(widget) for widget in (self.warn, self.critical, self.backup, self.renew)]
        self.measure.set_value(config.claude_measure)
        self.split.set_value(config.claude_split)
        self.days.set_value(config.claude_days)
        self.mode.set_value(config.claude_color_by_load)
        self.pair.set_pair(config.claude_color_low, config.claude_color_high)
        self.pair.setVisible(config.claude_color_by_load)
        self.plain.setVisible(not config.claude_color_by_load)
        self.warn.setValue(round(config.claude_warn))
        self.critical.setValue(round(config.claude_critical))
        self.limits_title.setText(
            f"Limits turn amber at {config.claude_warn:.0f}%, red at {config.claude_critical:.0f}%"
        )
        self.backup.setChecked(config.claude_backup_source)
        self.renew.setChecked(config.claude_renew_sign_in)
        self.renew.setEnabled(config.claude_backup_source)
        del blockers
        self._show_check()

    def _show_status(self) -> None:
        status = self._status
        self.line.setText(_LINES.get(status.line, _NOT_CONNECTED))
        self.problem.setText(status.problem)
        self.problem.setVisible(bool(status.problem))
        self.connect_button.setVisible(status.line is Line.NONE)
        self.disconnect_button.setVisible(status.line is Line.OURS)
        if status.damaged and status.shared:
            history = (
                "The history of claude-usage on this PC is damaged, so sys-stat-widgets can't read it. "
                "It leaves the file as it is: %LOCALAPPDATA%\\claude-usage\\usage.db"
            )
        elif status.newer:
            history = "A newer claude-usage keeps the history on this PC. It is only read. Update sys-stat-widgets."
        else:
            history = ""
        self.history.setText(history)
        self.history.setVisible(bool(history))
        self._show_check()

    def _show_check(self) -> None:
        """What came of asking Anthropic, or why that is not possible now."""
        status = self._status
        possible = status.running and status.line is not Line.NO_CLAUDE
        if status.line is Line.NO_CLAUDE:
            text = _NO_FOLDER
        elif not status.running:
            text = _NOT_RUNNING
        elif status.checking:
            text = "Checking\N{HORIZONTAL ELLIPSIS}"
        elif status.checked:
            text = f"Last checked: {status.checked}" + (f". {status.check_problem}" if status.check_problem else "")
        else:
            text = ""
        # Not disabled while it checks, which can be at any time: it would lose the keyboard's focus.
        self.check_button.setEnabled(possible)
        self.check_button.setAccessibleDescription(text)
        self.check_button.setVisible(self._config.claude_backup_source)
        self.check_note.setText(text)
        self.check_note.setVisible(bool(text) and self._config.claude_backup_source)

    @override
    def resizeEvent(self, e: QResizeEvent) -> None:
        wide = e.size().width() >= _TWO_COLUMNS
        self._columns.setDirection(QBoxLayout.Direction.LeftToRight if wide else QBoxLayout.Direction.TopToBottom)
        super().resizeEvent(e)


def _column(*widgets: QWidget) -> QVBoxLayout:
    column = QVBoxLayout()
    column.setSpacing(6)
    for widget in widgets:
        column.addWidget(widget)
    return column


def _row(*widgets: QWidget) -> QHBoxLayout:
    row = QHBoxLayout()
    for widget in widgets:
        row.addWidget(widget)
    return row
