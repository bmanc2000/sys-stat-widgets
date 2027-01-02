"""The part of the settings about colors: whether graphs and meters have them, which, and where."""

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import QGridLayout, QVBoxLayout, QWidget

from sys_stat_widgets.config import COLOR_GADGETS, Config, NetworkColors
from sys_stat_widgets.groups import GADGET_NAMES
from sys_stat_widgets.ui.form import columns, stacked
from sys_stat_widgets.ui.frosted import CheckBox, Choices, heading, note
from sys_stat_widgets.ui.pair_chooser import PairChooser

_SWITCHES_PER_ROW = 3
_NETWORK = {NetworkColors.DIRECTION: "One per direction", NetworkColors.SPEED: "By speed"}


class ColorSettings(QWidget):
    changed = Signal(object)  # settings by name in a dict; as a Signal(dict) Qt would turn choices into plain text
    tried = Signal(object)  # the same, to be shown but not saved; empty when that is over

    def __init__(self) -> None:
        super().__init__()
        self._config = Config()
        self.mode = Choices({False: "Plain", True: "By load"})
        self.mode.setAccessibleName("Color of graphs and meters")
        self.mode.chosen.connect(lambda on: self._change(color_by_load=on))

        self.pair = PairChooser("color_low", "color_high")
        self.pair.changed.connect(self.changed)
        self.pair.tried.connect(self.tried)

        self.gadgets: dict[object, CheckBox] = {}
        switches = QWidget()
        grid = QGridLayout(switches)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setColumnStretch(_SWITCHES_PER_ROW, 1)
        for n, gadget in enumerate(COLOR_GADGETS):
            box = self.gadgets[gadget] = CheckBox(GADGET_NAMES[gadget])
            box.toggled.connect(self._gadgets_toggled)
            grid.addWidget(box, *divmod(n, _SWITCHES_PER_ROW))
        self.network = Choices(_NETWORK)
        self.network.setAccessibleName("Network colors")
        # Qt hands on the plain text.
        self.network.chosen.connect(lambda style: self._change(network_colors=NetworkColors(style)))

        right = (
            heading("Use color for"),
            switches,
            heading("Network colors"),
            self.network,
            note("One per direction: downloads have the low color, uploads the high one."),
        )
        self.options = columns((self.pair,), right)
        whole = QVBoxLayout(self)
        whole.setContentsMargins(0, 0, 0, 0)
        whole.setSpacing(6)
        whole.addWidget(stacked(heading("Color of graphs and meters"), self.mode))
        whole.setAlignment(Qt.AlignmentFlag.AlignTop)
        whole.addWidget(self.options)
        self._fill()

    def set_config(self, config: Config) -> None:
        self._config = config
        self._fill()

    def _change(self, **values: object) -> None:
        self.changed.emit(values)

    def _gadgets_toggled(self, _on: bool) -> None:
        self._change(color_gadgets=tuple(g for g, box in self.gadgets.items() if box.isChecked()))

    def _fill(self) -> None:
        config = self._config
        self.mode.set_value(config.color_by_load)
        self.options.setEnabled(config.color_by_load)
        self.pair.set_pair(config.color_low, config.color_high)
        for gadget, box in self.gadgets.items():
            with QSignalBlocker(box):
                box.setChecked(gadget in config.color_gadgets)
        self.network.set_value(config.network_colors)
        self.network.setEnabled(COLOR_GADGETS[-1] in config.color_gadgets)
