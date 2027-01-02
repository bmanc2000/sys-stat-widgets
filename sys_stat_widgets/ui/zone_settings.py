"""The part of the settings about other time zones in the clock: which, and what each is called."""

from functools import lru_cache
from itertools import pairwise

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from sys_stat_widgets import zones
from sys_stat_widgets.config import MAX_ZONE_NAME, MAX_ZONES, ClockZone, clean_zone_name
from sys_stat_widgets.ui.frosted import Button, Field, SearchField, heading, note


class ZoneSettings(QWidget):
    changed = Signal(object)  # a tuple of ClockZone

    def __init__(self) -> None:
        super().__init__()
        self.rows: list[_Row] = []
        self.problem = note("")
        self.problem.setProperty("quiet", "late")
        self.problem.hide()
        self.add_button = Button("Add time zone")
        self.add_button.clicked.connect(self._add)
        self._lines = QVBoxLayout()
        self._lines.setSpacing(6)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(8)
        column.addWidget(heading("Time zones in the clock"))
        column.addWidget(note("Wide shows them beside the clock, the other designs in its pop-up."))
        column.addLayout(self._lines)
        column.addWidget(self.problem)
        column.addWidget(self.add_button, 0, Qt.AlignmentFlag.AlignLeft)

    def set_zones(self, chosen: tuple[ClockZone, ...]) -> None:
        """One that the user is just adding stays as it is."""
        if chosen == self._chosen():
            return
        adding = [row for row in self.rows if row.zone is None]
        before = [row for row in self.rows if row.zone is not None]
        for row in before[len(chosen) :] + adding[max(MAX_ZONES - len(chosen), 0) :]:
            self._drop(row)
        for n, zone in enumerate(chosen):
            row = before[n] if n < len(before) else self._new_row(n)
            row.show_zone(zone)
        self._sync()

    def _chosen(self) -> tuple[ClockZone, ...]:
        return tuple(row.zone for row in self.rows if row.zone is not None)

    def _new_row(self, at: int) -> _Row:
        row = _Row()
        self.rows.insert(at, row)
        self._lines.insertWidget(at, row)
        row.place.picked.connect(lambda text: self._find(row, text))
        row.place.editingFinished.connect(lambda: self._find(row, row.place.text()))
        row.name.textEdited.connect(lambda text: self._rename(row, text))
        row.remove.clicked.connect(lambda: self._remove(row))
        return row

    def _drop(self, row: _Row) -> None:
        self.rows.remove(row)
        self._lines.removeWidget(row)
        row.hide()
        row.deleteLater()

    def _sync(self) -> None:
        self.add_button.setEnabled(len(self.rows) < MAX_ZONES)
        self.add_button.setToolTip("" if self.add_button.isEnabled() else f"There can be {MAX_ZONES} at most")
        # Qt puts a new control after all others of the window.
        order = [self.add_button, *(w for row in self.rows for w in (row.place, row.name, row.remove)), self.add_button]
        for before, after in pairwise(order):
            if before is not after:
                QWidget.setTabOrder(before, after)
        for n, row in enumerate(self.rows):
            row.remove.setAccessibleName(f"Remove {row.zone.name if row.zone else f'time zone {n + 1}'}")

    def _say(self, problem: str) -> None:
        self.problem.setText(problem)
        self.problem.setVisible(bool(problem))

    # --- what the user does -------------------------------------------------------------------

    def _add(self) -> None:
        new = next((row for row in self.rows if row.zone is None), None) or self._new_row(len(self.rows))
        self._sync()
        new.place.setFocus()

    def _remove(self, row: _Row) -> None:
        was_chosen = row.zone is not None
        self._drop(row)
        self._say("")
        self._sync()
        self.add_button.setFocus()
        if was_chosen:
            self.changed.emit(self._chosen())

    def _find(self, row: _Row, text: str) -> None:
        """The user has picked a place, or typed one and gone on."""
        if (
            row not in self.rows
            or not text.strip()
            or (row.zone is not None and text == zones.place_of(row.zone).label)
        ):
            self._say("")
            row.show_place()
            return
        found = _places_of(text)
        if len(found) != 1:
            several = f"Several places have {text.strip()} in their name. Pick one from the list."
            none = f"{text.strip()} is not in the list. Try a larger city nearby, or the country."
            self._say(several if found else none)
            row.show_place()
            return
        self._say("")
        # A name of the user's own stays; that of the last place does not.
        place = found[0]
        own = row.zone is not None and row.zone.name != zones.place_of(row.zone).city
        row.show_zone(zones.chosen(place.zone, row.zone.name if own else "", place.city))
        self._sync()
        self.changed.emit(self._chosen())

    def _rename(self, row: _Row, text: str) -> None:
        if row.zone is not None:
            zone = zones.chosen(row.zone.zone, clean_zone_name(text), zones.place_of(row.zone).city)
            if zone != row.zone:
                row.zone = zone
                self._sync()
                self.changed.emit(self._chosen())


class _Row(QWidget):
    """One of them. Without a ``zone`` while the user has not chosen it yet."""

    def __init__(self) -> None:
        super().__init__()
        self.zone: ClockZone | None = None
        self.place = SearchField("City or country", "Type a city or a country", _labels())
        self.name = Field("Name in the clock", "Name")
        self.name.setMaxLength(MAX_ZONE_NAME)
        self.name.setEnabled(False)
        self.remove = Button("Remove")
        line = QHBoxLayout(self)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(8)
        line.addWidget(self.place, 3)
        line.addWidget(self.name, 2)
        line.addWidget(self.remove)

    def show_zone(self, zone: ClockZone) -> None:
        new, self.zone = self.zone is None, zone
        self.show_place()
        self.name.setEnabled(True)
        city = zones.place_of(zone).city
        self.name.setPlaceholderText(city)
        if new or (clean_zone_name(self.name.text()) or city) != zone.name:  # not while it is typed
            self.name.setText(zone.name)

    def show_place(self) -> None:
        """What is chosen, in place of what was typed and not found. Without a choice the text stays, to be changed."""
        if self.zone is not None and self.place.text() != (label := zones.place_of(self.zone).label):
            self.place.setText(label)


@lru_cache(maxsize=1)
def _labels() -> tuple[str, ...]:
    return tuple(place.label for place in zones.places())


def _places_of(text: str) -> list[zones.Place]:
    """Those with this label, or of this city, or else all that have it somewhere in their label."""
    wanted = text.strip().casefold()
    places = zones.places()
    for matches in (
        lambda p: p.label.casefold() == wanted,
        lambda p: p.city.casefold() == wanted,
        lambda p: wanted in p.label.casefold(),
    ):
        if found := [place for place in places if matches(place)]:
            return found
    return []
