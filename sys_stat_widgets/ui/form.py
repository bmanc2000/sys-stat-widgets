"""What the pages of the settings window have in common: what this PC offers, and how their parts are laid out."""

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from sys_stat_widgets.calendars import GoogleStatus, LinkStatus, Outlooks
from sys_stat_widgets.claude.setup import ClaudeStatus, Line
from sys_stat_widgets.ui.frosted import FONT_SIZE, heading, label
from sys_stat_widgets.ui.theme import font_for
from sys_stat_widgets.updates import UpdateStatus

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    from PySide6.QtWidgets import QComboBox

    from sys_stat_widgets.config import GadgetId
    from sys_stat_widgets.placement import Display, Rect

__all__ = ["Facts", "columns", "fill_box", "fill_names", "heading", "row", "stacked"]


@dataclass(frozen=True, slots=True)
class Facts:
    """What this PC offers to choose from, and how the groups came out."""

    displays: tuple[Display, ...] = ()
    gpus: tuple[str, ...] = ()
    adapters: tuple[str, ...] = ()
    drives: tuple[str, ...] = ()
    left_out: tuple[GadgetId, ...] = ()  # for lack of room, in any group
    empty: tuple[GadgetId, ...] = ()  # this PC has nothing to show in them
    blur_missing: bool = False
    places: tuple[tuple[str, Rect] | None, ...] = ()  # of each group: its display and where it is
    starts_at_login: bool = False
    outlooks: Outlooks = field(default_factory=Outlooks)
    events_refused: bool = False
    google: GoogleStatus = field(default_factory=GoogleStatus)
    link: LinkStatus = field(default_factory=LinkStatus)
    claude: ClaudeStatus = field(default_factory=ClaudeStatus)
    update: UpdateStatus = field(default_factory=UpdateStatus)

    @property
    def uses_claude(self) -> bool:
        """Whether Claude Code is on this PC, without which its gadgets are not offered."""
        return self.claude.line is not Line.NO_CLAUDE


def row(name: str, widget: QWidget, *more: QWidget) -> QWidget:
    result = QWidget()
    line = QHBoxLayout(result)
    line.setContentsMargins(0, 0, 0, 0)
    line.addWidget(label(name))
    line.addWidget(widget, 1)
    for each in more:
        line.addSpacing(12)
        line.addWidget(each)
    return result


def stacked(*widgets: QWidget, spacing: int = 6) -> QWidget:
    section = QWidget()
    column = QVBoxLayout(section)
    column.setContentsMargins(0, 0, 0, 0)
    column.setSpacing(spacing)
    for widget in widgets:
        column.addWidget(widget)
    return section


def columns(left: Sequence[QWidget], right: Sequence[QWidget]) -> QWidget:
    """Two columns of equal width."""
    result = QWidget()
    line = QHBoxLayout(result)
    line.setContentsMargins(0, 4, 0, 0)
    line.setSpacing(26)
    for widgets in (left, right):
        line.addWidget(stacked(*widgets, spacing=8), 1, Qt.AlignmentFlag.AlignTop)
    return result


def fill_names(box: QComboBox, automatic: str, names: Iterable[str], chosen: str) -> None:
    items = [(automatic, ""), *((name, name) for name in dict.fromkeys(names))]
    fill_box(box, items, chosen, f"{chosen} (not found)")


def fill_box(box: QComboBox, items: list[tuple[str, str]], chosen: str, unknown: str) -> None:
    """List the items and select the chosen one, which is added under the name ``unknown`` if it is not among them."""
    if chosen not in (value for _, value in items):
        items = [*items, (unknown, chosen)]
    if items != [(box.itemText(i), box.itemData(i)) for i in range(box.count())]:
        box.clear()
        for text, value in items:
            box.addItem(text, value)
        box.setFont(font_for("".join(text for text, _ in items), FONT_SIZE))  # Windows names things in its own language
    box.setCurrentIndex([value for _, value in items].index(chosen))
