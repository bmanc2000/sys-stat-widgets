"""The settings page about the groups: where each is, how it looks and what is in it."""

from dataclasses import replace
from typing import TYPE_CHECKING

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import QAbstractItemView, QHBoxLayout, QListWidgetItem, QVBoxLayout, QWidget

from sys_stat_widgets import groups, placement
from sys_stat_widgets.config import (
    CLAUDE_GADGETS,
    MAX_STRIPS,
    OPACITY_RANGE,
    Align,
    Config,
    Design,
    Edge,
    GadgetId,
    Layer,
    StripConfig,
)
from sys_stat_widgets.groups import GADGET_NAMES
from sys_stat_widgets.ui.designs import get_design
from sys_stat_widgets.ui.form import Facts, columns, fill_box, heading, row, stacked
from sys_stat_widgets.ui.frosted import (
    Button,
    CheckBox,
    CheckList,
    Choices,
    ComboBox,
    Field,
    Notice,
    Page,
    Slider,
    note,
    page_title,
)
from sys_stat_widgets.ui.group_map import GroupMap
from sys_stat_widgets.ui.toolbar import LAYER_NAMES

if TYPE_CHECKING:
    from collections.abc import Callable

_EDGE_NAMES = {
    Edge.LEFT: "Left",
    Edge.RIGHT: "Right",
    Edge.TOP: "Top",
    Edge.BOTTOM: "Bottom",
    Edge.FLOAT: "Float",
}
_ALIGN_NAMES = {
    True: {Align.START: "Top", Align.MIDDLE: "Middle", Align.END: "Bottom"},  # upright
    False: {Align.START: "Left", Align.MIDDLE: "Middle", Align.END: "Right"},
}
_NOTHING_TO_SHOW = {
    GadgetId.GPU: "GPU is hidden because Windows reports no graphics card.",
    GadgetId.DRIVES: "Drives is hidden because there is no drive to show.",
}


def _dock(strip: StripConfig, display: str, edge: Edge, part: float) -> StripConfig:
    return replace(strip, display=display, edge=edge, align=Align.FREE, along=part)


class GroupsPage(Page):
    changed = Signal(object)  # a Config
    arrange_requested = Signal()

    def __init__(
        self,
        float_place: Callable[[int], tuple[str, int, int]],
        drop: Callable[[int, str, Edge, float], StripConfig] | None = None,
    ) -> None:
        """``float_place`` gives the display and position for a group that is undocked here. ``drop`` gives the settings
        of a group that is dropped at an edge in the map, at a part of its free length.
        """
        super().__init__()
        self._float_place = float_place
        self._drop = drop or (lambda n, *place: _dock(self._config.strips[n], *place))
        self._config = Config()
        self._facts = Facts()
        self.group = 0  # the one that is chosen

        self.map = GroupMap()
        self.map.chosen.connect(self.choose)
        self.map.docked.connect(lambda n, *place: self._put(n, self._drop(n, *place)))
        self.map.floated.connect(self._float_at)
        self.new = Button("New group")
        self.new.clicked.connect(self._add)
        self.notice = Notice()
        self.name = Field("Name")
        self.name.setMaxLength(groups.MAX_NAME)
        self.name.textEdited.connect(lambda text: self._change(name=text))
        self.delete = Button("Delete group")
        self.delete.clicked.connect(self._delete)
        self.arrange = Button("Arrange in groups")
        self.arrange.clicked.connect(self._ask_to_arrange)
        self.shown = CheckBox("Show this group")
        self.shown.toggled.connect(lambda on: self._change(visible=on))

        column = QVBoxLayout(self.body)
        column.setContentsMargins(20, 4, 20, 16)
        column.setSpacing(8)
        column.addWidget(page_title("Groups"))
        column.addWidget(self.map)
        line = QHBoxLayout()
        line.addWidget(note("Drag a group to an edge or corner, here or on the desktop."), 1)
        line.addWidget(self.new)
        column.addLayout(line)
        column.addWidget(self.notice)
        left = (
            *(heading("Name"), self.name, heading("Design"), self._design_choices()),
            *(heading("Dock to"), self._place_section(), heading("Layer"), self._layer_section()),
        )
        right = (heading("Gadgets in this group"), self._gadget_section(), heading("Glass"), self._glass_section())
        column.addWidget(columns(left, right))
        column.addStretch()
        last = QHBoxLayout()
        last.addWidget(self.shown)
        last.addStretch()
        last.addWidget(self.arrange)
        last.addWidget(self.delete)
        column.addLayout(last)

    def set_config(self, config: Config) -> None:
        self._config = config
        self.group = min(self.group, len(config.strips) - 1)
        self._fill()

    def set_facts(self, facts: Facts) -> None:
        self._facts = facts
        self._fill()

    def choose(self, group: int) -> None:
        if group != self.group and group < len(self._config.strips):
            self.group = group
            self._fill()

    # --- parts --------------------------------------------------------------------------------

    def _design_choices(self) -> QWidget:
        self.design = Choices({d: groups.design_name(d) for d in Design})
        for design, button in self.design.buttons.items():
            button.setToolTip(f"{get_design(design).thickness} px wide")
        self.design.chosen.connect(lambda design: self._change(design=design))
        return self.design

    def _place_section(self) -> QWidget:
        self.display = ComboBox()
        self.display.setAccessibleName("Display")
        self.display.setSizeAdjustPolicy(ComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.display.setMinimumContentsLength(20)  # long names must not make the page wide
        self.display.activated.connect(lambda _: self._change(display=self.display.currentData()))
        self.edge = Choices(_EDGE_NAMES)
        self.edge.chosen.connect(self._choose_edge)
        self.align = Choices(_ALIGN_NAMES[True])
        self.align.setAccessibleName("Where along the edge")
        self.align.chosen.connect(lambda align: self._change(align=align, along=0.5))
        self.along = Slider()
        self.along.setAccessibleName("Position along the edge")
        self.along.setRange(0, 100)
        self.along.setPageStep(10)
        self.along.valueChanged.connect(self._slide_along)
        self.flat = Choices({False: "Upright", True: "Flat"})
        self.flat.setAccessibleName("Direction while floating")
        self.flat.chosen.connect(lambda flat: self._change(flat=flat))
        self.floating = row("Floating", self.flat)
        return stacked(self.edge, self.align, row("Position", self.along), self.floating, self.display)

    def _layer_section(self) -> QWidget:
        names = {Layer.NORMAL: "Normal", Layer.BEHIND: "Behind", Layer.RESERVE: "Reserve space"}
        self.layer = Choices({Layer.TOP: "On top", **names})
        for layer, button in self.layer.buttons.items():
            button.setToolTip(LAYER_NAMES[layer])
        self.layer.chosen.connect(lambda layer: self._change(layer=layer))
        self.layer_note = note("")
        return stacked(self.layer, self.layer_note)

    def _glass_section(self) -> QWidget:
        self.transparency = Slider()
        self.transparency.setAccessibleName("Transparency")
        self.transparency.setRange(*(round(100 - 100 * v) for v in reversed(OPACITY_RANGE)))
        self.transparency.setPageStep(5)
        self.transparency.valueChanged.connect(lambda v: self._change(opacity=round(1 - v / 100, 2)))
        self.blur = CheckBox("Blur")
        self.blur.toggled.connect(lambda on: self._change(blur=on))
        self.blur_note = note(
            "Windows does not show blur now. It needs Windows 11, with transparency effects turned on in "
            "Settings, Personalization, Colors."
        )
        return stacked(row("Transparency", self.transparency), self.blur, self.blur_note)

    def _gadget_section(self) -> QWidget:
        self.gadgets = CheckList()
        self.gadgets.setAccessibleName("Gadgets")
        self.gadgets.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.gadgets.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.gadgets.itemChanged.connect(self._gadgets_changed)
        self.gadgets.model().rowsMoved.connect(self._gadgets_changed)
        self.gadgets.currentRowChanged.connect(self._sync_move_buttons)
        self.up, self.down = Button("Move up"), Button("Move down")
        self.up.clicked.connect(lambda: self._move_gadget(-1))
        self.down.clicked.connect(lambda: self._move_gadget(1))
        buttons = QWidget()
        line = QHBoxLayout(buttons)
        line.setContentsMargins(0, 0, 0, 0)
        line.addWidget(self.up)
        line.addWidget(self.down)
        line.addStretch()
        self.others = ComboBox()
        self.others.setAccessibleName("In other groups")
        self.move_here = Button("Move here")
        self.move_here.clicked.connect(self._move_here)
        choice = QWidget()
        line = QHBoxLayout(choice)
        line.setContentsMargins(0, 0, 0, 0)
        line.addWidget(self.others, 1)
        line.addWidget(self.move_here)
        self.others_row = stacked(note("In other groups"), choice)
        self.gadget_note = note("")
        return stacked(self.gadgets, buttons, self.others_row, self.gadget_note)

    # --- what the user does -------------------------------------------------------------------

    @property
    def _strip(self) -> StripConfig:
        return self._config.strips[self.group]

    def _change(self, **values: object) -> None:
        self._change_strips(groups.change(self._config.strips, self.group, **values))

    def _put(self, group: int, strip: StripConfig) -> None:
        self._change_strips(groups.change_to(self._config.strips, group, strip))

    def _change_strips(self, strips: groups.Strips) -> None:
        if strips != self._config.strips:
            self._config = replace(self._config, strips=strips)
            self._fill()
            self.changed.emit(self._config)

    def _add(self) -> None:
        strips = groups.add(self._config.strips)
        self.group = len(strips) - 1
        self._change_strips(strips)
        self.name.setFocus()
        self.name.selectAll()

    def _delete(self) -> None:
        group, deleted = self.group, self._strip
        name = groups.title(self._config.strips, group)

        def undo() -> None:
            self.group = min(group, len(self._config.strips))
            self._change_strips(groups.restore(self._config.strips, self.group, deleted))

        self.group = max(group - 1, 0)
        self._change_strips(groups.delete(self._config.strips, group))
        off = "Its gadgets are off now." if deleted.shown else ""
        self.notice.tell(f"{name} was deleted. {off}".strip(), "Undo", undo)
        self.notice.yes.setFocus()

    def _ask_to_arrange(self) -> None:
        names = ["Performance", "Time", *(["Claude"] if self._facts.uses_claude else [])]
        text = f"Replace your groups with {', '.join(names[:-1])} and {names[-1]}, in the look of the first one? "
        text += "A copy of the settings file is kept."
        self.notice.tell(text, "Arrange", self.arrange_requested.emit, no="Cancel")
        self.notice.yes.setFocus()

    def _choose_edge(self, edge: Edge) -> None:
        if edge is Edge.FLOAT and self._strip.edge is not Edge.FLOAT:
            display, x, y = self._float_place(self.group)
            self._change(edge=edge, display=display, x=x, y=y)
        else:
            self._change(edge=edge)

    def _float_at(self, group: int, display: str, across: float, down: float) -> None:
        found = placement.match_display(self._facts.displays, display)
        if found is not None:
            work = found.work
            x = work.x - found.area.x + round(across * work.width)
            y = work.y - found.area.y + round(down * work.height)
            strip = replace(self._config.strips[group], edge=Edge.FLOAT, display=display, x=x, y=y)
            self._put(group, strip)

    def _slide_along(self, percent: int) -> None:
        align = {0: Align.START, 50: Align.MIDDLE, 100: Align.END}.get(percent, Align.FREE)
        self._change(align=align, along=percent / 100 if align is Align.FREE else 0.5)

    def _listed_gadgets(self) -> list[tuple[GadgetId, bool]]:
        items = (self.gadgets.item(n) for n in range(self.gadgets.count()))
        return [
            (GadgetId(item.data(Qt.ItemDataRole.UserRole)), item.checkState() == Qt.CheckState.Checked)
            for item in items
        ]

    def _gadgets_changed(self, *_: object) -> None:
        self._change_strips(groups.fill(self._config.strips, self.group, self._listed_gadgets()))
        self._fill()  # one that is off, and never was in this group, goes back to its place in the list

    def _move_gadget(self, by: int) -> None:
        at = self.gadgets.currentRow()
        if at < 0 or not 0 <= at + by < len(self._strip.order):
            return
        with QSignalBlocker(self.gadgets):
            self.gadgets.insertItem(at + by, self.gadgets.takeItem(at))
            self.gadgets.setCurrentRow(at + by)
        self._gadgets_changed()

    def _sync_move_buttons(self, *_: object) -> None:
        """Only gadgets of this group have a place in its order; they are listed first."""
        at, last = self.gadgets.currentRow(), len(self._strip.order) - 1
        self.up.setEnabled(0 < at <= last)
        self.down.setEnabled(0 <= at < last)

    def _move_here(self) -> None:
        gadget = self.others.currentData()
        if gadget is not None:
            self._change_strips(groups.move_here(self._config.strips, self.group, GadgetId(gadget)))

    # --- showing the settings -----------------------------------------------------------------

    def _fill(self) -> None:
        """Show the settings as they are, without taking that for a change by the user."""
        strips, strip, facts = self._config.strips, self._strip, self._facts
        inputs = (self.along, self.transparency, self.blur, self.shown, self.gadgets, self.display, self.others)
        blockers = [QSignalBlocker(widget) for widget in inputs]
        titles = [groups.title(strips, n) for n in range(len(strips))]
        self.map.show_groups(strips, titles, self.group, facts.displays, facts.places)
        self.new.setEnabled(len(strips) < MAX_STRIPS)
        self.new.setToolTip("" if len(strips) < MAX_STRIPS else f"There can be {MAX_STRIPS} groups at most")
        self.delete.setEnabled(len(strips) > 1)
        self.shown.setChecked(strip.visible)
        if self.name.text() != strip.name:
            self.name.setText(strip.name)
        self.name.setPlaceholderText(titles[self.group])
        self.design.set_value(strip.design)
        self._fill_displays()
        self.edge.set_value(strip.edge)
        self.layer.set_value(strip.effective_layer)
        docked = strip.edge is not Edge.FLOAT
        self.align.setEnabled(docked)
        self.align.rename(_ALIGN_NAMES[placement.is_vertical(strip.edge)])
        self.align.set_value(strip.align)
        self.along.setEnabled(docked)
        named = {Align.START: 0, Align.MIDDLE: 50, Align.END: 100}
        self.along.setValue(named.get(strip.align, round(100 * strip.along)))
        self.floating.setEnabled(not docked)
        self.flat.set_value(strip.flat)
        for layer, button in self.layer.buttons.items():
            button.setEnabled(layer in strip.layers)
        self.layer_note.setText(
            "Reserve space: maximized windows stop beside the group. Normal needs a group that floats."
            if docked
            else "Normal: like any other window. Reserve space needs a group that is docked to an edge."
        )
        self.transparency.setValue(round(100 - 100 * strip.opacity))
        self.blur.setChecked(strip.blur)
        self.blur_note.setVisible(facts.blur_missing)
        self._fill_gadgets()
        del blockers

    def _fill_displays(self) -> None:
        displays = [
            (f"{n}: {d.name or d.identity}, {round(d.area.width * d.pixels)} x {round(d.area.height * d.pixels)}", d)
            for n, d in enumerate(self._facts.displays, 1)
        ]
        items = [("Main display", ""), *((text, d.identity) for text, d in displays)]
        found = placement.match_display(self._facts.displays, self._strip.display)
        chosen = found.identity if found else self._strip.display
        fill_box(self.display, items, chosen, "Another display, not connected now")

    def _fill_gadgets(self) -> None:
        strips, strip, facts = self._config.strips, self._strip, self._facts
        offered = [g for g in GadgetId if facts.uses_claude or g not in CLAUDE_GADGETS]
        listed = groups.listed(strips, self.group, offered)
        if self._listed_gadgets() != listed:
            current = self.gadgets.currentItem()
            chosen = current.data(Qt.ItemDataRole.UserRole) if current else None
            self.gadgets.clear()
            for gadget, on in listed:
                item = QListWidgetItem(GADGET_NAMES[gadget])
                item.setData(Qt.ItemDataRole.UserRole, gadget)
                item.setFlags(
                    Qt.ItemFlag.ItemIsEnabled
                    | Qt.ItemFlag.ItemIsSelectable
                    | Qt.ItemFlag.ItemIsUserCheckable
                    | Qt.ItemFlag.ItemIsDragEnabled
                )
                item.setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
                self.gadgets.addItem(item)
                if gadget == chosen:
                    self.gadgets.setCurrentItem(item)
        height = 28 * max(len(listed), 1) + 2 * self.gadgets.frameWidth() + 10
        self.gadgets.setFixedHeight(height)
        elsewhere = groups.elsewhere(strips, self.group)
        self.others_row.setVisible(bool(elsewhere))
        if elsewhere:
            names = [
                (f"{GADGET_NAMES[g]} ({groups.title(strips, groups.owner(strips, g))})", g.value) for g in elsewhere
            ]
            chosen = self.others.currentData()
            fill_box(self.others, names, chosen if chosen in elsewhere else names[0][1], "")
        notes = [_NOTHING_TO_SHOW[g] for g in facts.empty if g in strip.shown and g in _NOTHING_TO_SHOW]
        if not strip.shown:
            notes.append("This group has no gadgets, so nothing of it shows on the desktop.")
        if left_out := [g for g in facts.left_out if g in strip.shown]:
            where = "on this display" if strip.edge is Edge.FLOAT else "along this edge"
            notes.append(f"Left out because there is no room {where}: {', '.join(GADGET_NAMES[g] for g in left_out)}.")
        self.gadget_note.setText("\n".join(notes))
        self.gadget_note.setVisible(bool(notes))
        self._sync_move_buttons()


__all__ = ["GADGET_NAMES", "GroupsPage"]
