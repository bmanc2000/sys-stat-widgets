"""The map in the settings window: every display with the groups on it, to choose one and to move it elsewhere."""

from dataclasses import dataclass
from typing import TYPE_CHECKING, override

from PySide6.QtCore import QPoint, QRect, QRectF, QSignalBlocker, Qt, Signal
from PySide6.QtGui import QPainter, QPen
from PySide6.QtWidgets import QPushButton, QWidget

from sys_stat_widgets import placement
from sys_stat_widgets.config import MAX_STRIPS, Edge
from sys_stat_widgets.ui import theme as themes
from sys_stat_widgets.ui.painting import painting

if TYPE_CHECKING:
    from collections.abc import Sequence

    from PySide6.QtGui import QKeyEvent, QMouseEvent

    from sys_stat_widgets.config import StripConfig
    from sys_stat_widgets.placement import Display, Rect

_HEIGHT = 128
_INSET = 4  # between a display's edge and a group
_ACROSS, _LEAST = 92, 26  # the thickness of an upright group, and the least length of one
_BETWEEN = 8  # displays
_NEAR = 0.3  # the part of a display from its edge within which a group is docked there
_DRAG = 5
_FONT = 12
_WAYS = {
    Qt.Key.Key_Left: Edge.LEFT,
    Qt.Key.Key_Right: Edge.RIGHT,
    Qt.Key.Key_Up: Edge.TOP,
    Qt.Key.Key_Down: Edge.BOTTOM,
}
_KEYS = (
    "The arrow keys move the group: along its edge, round the corner at its end, or across to the opposite edge and "
    "the next display. Ctrl with an arrow key undocks it."
)


@dataclass(frozen=True, slots=True)
class _Cell:
    identity: str
    name: str
    work: Rect
    at: QRect  # in the map


class GroupMap(QWidget):
    chosen = Signal(int)
    docked = Signal(int, str, object, float)  # a group, a display, an Edge, and the part of its free length before it
    floated = Signal(int, str, float, float)  # and which parts of the display's width and height lie before it
    steered = Signal(int, object, bool)  # by an arrow key to an Edge, and whether with Ctrl

    def __init__(self) -> None:
        super().__init__()
        self.setFixedHeight(_HEIGHT)
        self.setAccessibleName("Groups on the displays")
        # All there can be, as those that are made later would come last when Tab goes through the window.
        self._all = [_Block(self, n) for n in range(MAX_STRIPS)]
        for block in self._all:
            block.hide()
            block.toggled.connect(lambda on, n=block.number: on and self._choose(n))
        self.blocks: list[_Block] = []  # those of the groups there are
        self._strips: tuple[StripConfig, ...] = ()
        self._places: tuple[tuple[str, Rect] | None, ...] = ()
        self._displays: tuple[Display, ...] = ()
        self._near: tuple[_Cell, Edge] | None = None

    def show_groups(
        self,
        strips: tuple[StripConfig, ...],
        titles: Sequence[str],
        chosen: int,
        displays: tuple[Display, ...],
        places: tuple[tuple[str, Rect] | None, ...],
    ) -> None:
        """``places`` has where each is now, and ``None`` for one that is not shown."""
        self.blocks = self._all[: len(strips)]
        for block in self._all:
            block.setVisible(block.number < len(strips))
        known = places if len(places) == len(strips) else (None,) * len(strips)
        for n, (block, title) in enumerate(zip(self.blocks, titles, strict=True)):
            block.title = title
            block.setAccessibleName(title)
            with QSignalBlocker(block):
                block.setChecked(n == chosen)
            block.update()
            block.setToolTip(title if strips[n].visible else f"{title}, not shown now")
        self._strips, self._displays, self._places = strips, displays, known
        self._lay_out()

    def _choose(self, group: int) -> None:
        """No button group does this: with one, Tab would reach only the chosen block."""
        for block in self.blocks:
            if block.number != group:
                block.setChecked(False)
        self.chosen.emit(group)

    # --- places in the map --------------------------------------------------------------------

    def _cells(self) -> list[_Cell]:
        """The displays beside each other, from left to right, all equally large: it is only their edges that matter."""
        displays = sorted(self._displays, key=lambda d: (d.area.x, d.area.y))
        if not displays:
            return [_Cell("", "", placement.Rect(0, 0, 1920, 1080), self.rect())]
        width = (self.width() - _BETWEEN * (len(displays) - 1)) // len(displays)
        return [
            _Cell(d.identity, d.name or d.identity, d.work, QRect(n * (width + _BETWEEN), 0, width, self.height()))
            for n, d in enumerate(displays)
        ]

    def _cell_of(self, group: int, cells: list[_Cell]) -> _Cell:
        place = self._places[group]
        identity = place[0] if place else ""
        if not place and self._displays:
            identity = placement.find_display(self._displays, self._strips[group].display).identity
        return next((c for c in cells if c.identity == identity), cells[0])

    def _lay_out(self) -> None:
        if any(b.dragged for b in self.blocks):
            return
        cells = self._cells()
        there: dict[tuple[str, Edge], list[int]] = {}
        for n, strip in enumerate(self._strips):
            there.setdefault((self._cell_of(n, cells).identity, strip.edge), []).append(n)
        for cell in cells:
            inner = cell.at.adjusted(_INSET, _INSET, -_INSET, -_INSET)
            across = min(_ACROSS, inner.width() // 3)
            left, right = (across + _INSET if (cell.identity, e) in there else 0 for e in (Edge.LEFT, Edge.RIGHT))
            for edge in Edge:
                groups = there.get((cell.identity, edge), [])
                if edge is Edge.FLOAT:
                    for n in groups:
                        self.blocks[n].setGeometry(self._floating(n, cell, inner))
                elif placement.is_vertical(edge):
                    x = inner.left() if edge is Edge.LEFT else inner.right() + 1 - across
                    for n, at, length in self._row(groups, cell, inner.top(), inner.height(), upright=True):
                        self.blocks[n].setGeometry(x, at, across, length)
                else:
                    y = inner.top() if edge is Edge.TOP else inner.bottom() + 1 - _LEAST
                    room = inner.width() - left - right
                    for n, at, length in self._row(groups, cell, inner.left() + left, room, upright=False):
                        self.blocks[n].setGeometry(at, y, length, _LEAST)

    def _row(self, groups: list[int], cell: _Cell, start: int, room: int, upright: bool) -> list[tuple[int, int, int]]:
        """Which groups lie along an edge, where each begins and how long it is."""
        if not groups:
            return []
        whole = cell.work.height if upright else cell.work.width
        found = []
        for n in groups:
            place, strip = self._places[n], self._strips[n]
            if place and place[0] == cell.identity:
                rect = place[1]
                begin, length = (rect.y - cell.work.y, rect.height) if upright else (rect.x - cell.work.x, rect.width)
            else:
                length = whole // 5
                begin = placement.part_of(strip) * (whole - length)
            found.append((begin / whole, length / whole, n))
        found.sort()
        most = max((room - placement.GROUP_GAP * (len(found) - 1)) // len(found), 1)
        least = min(_LEAST if upright else _ACROSS, most)
        lengths = [max(round(length * room), least) for _, length, _ in found]
        while sum(lengths) + placement.GROUP_GAP * (len(lengths) - 1) > room and max(lengths) > least:
            lengths[lengths.index(max(lengths))] -= 1
        wishes = [(start + round(begin * room), length) for (begin, _, _), length in zip(found, lengths, strict=True)]
        begins = placement.spread(wishes, start, start + room)
        return [(n, at, length) for (_, _, n), at, length in zip(found, begins, lengths, strict=True)]

    def _floating(self, group: int, cell: _Cell, inner: QRect) -> QRect:
        """As thick as those at an edge, so that its name can be read, and as long as it is."""
        place = self._places[group]
        strip = self._strips[group]
        whole, room = (cell.work.height, inner.height()) if strip.upright else (cell.work.width, inner.width())
        length = (place[1].height if strip.upright else place[1].width) if place else whole // 5
        across = min(_ACROSS, inner.width() // 3)
        length = min(max(round(length / whole * room), _LEAST if strip.upright else across), room)
        width, height = (across, length) if strip.upright else (length, _LEAST)
        x, y = (place[1].x - cell.work.x, place[1].y - cell.work.y) if place else (strip.x, strip.y)
        left = inner.left() + round(min(max(x / cell.work.width, 0), 1) * inner.width())
        top = inner.top() + round(min(max(y / cell.work.height, 0), 1) * inner.height())
        return QRect(min(left, inner.right() + 1 - width), min(top, inner.bottom() + 1 - height), width, height)

    # --- dragging -----------------------------------------------------------------------------

    def _aim(self, pointer: QPoint) -> tuple[_Cell, Edge]:
        cell = min(self._cells(), key=lambda c: abs(c.at.center().x() - pointer.x()))
        x, y = ((pointer.x() - cell.at.x()) / cell.at.width(), (pointer.y() - cell.at.y()) / cell.at.height())
        near = {Edge.LEFT: x, Edge.RIGHT: 1 - x, Edge.TOP: y, Edge.BOTTOM: 1 - y}
        edge = min(near, key=near.__getitem__)
        return cell, edge if near[edge] < _NEAR else Edge.FLOAT

    def drag(self, pointer: QPoint) -> None:
        near = self._aim(pointer)
        if near != self._near:
            self._near = near
            self.update()

    def drop(self, block: _Block, pointer: QPoint) -> None:
        self._near = None
        self.update()
        cell, edge = self._aim(pointer)
        inner, at = cell.at.adjusted(_INSET, _INSET, -_INSET, -_INSET), block.geometry()

        def part(begin: int, length: int) -> float:
            return round(min(max(begin / max(length, 1), 0), 1), 5)

        across = part(at.x() - inner.x(), inner.width() - at.width())
        down = part(at.y() - inner.y(), inner.height() - at.height())
        if edge is Edge.FLOAT:
            # Of the whole display, as ``_floating`` shows it. At its far end is where the block can't go further.
            across = across if across == 1 else part(at.x() - inner.x(), inner.width())
            down = down if down == 1 else part(at.y() - inner.y(), inner.height())
            self.floated.emit(block.number, cell.identity, across, down)
        else:
            self.docked.emit(block.number, cell.identity, edge, down if placement.is_vertical(edge) else across)
        self._lay_out()  # also if nothing came of it

    @override
    def resizeEvent(self, _event) -> None:
        self._lay_out()

    @override
    def paintEvent(self, _event) -> None:
        look = self.window().look
        with painting(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            cells = self._cells()
            for cell in cells:
                p.setPen(QPen(look.edge, 1))
                p.setBrush(look.track)
                p.drawRoundedRect(QRectF(cell.at).adjusted(0.5, 0.5, -0.5, -0.5), 6, 6)
                if len(cells) > 1:
                    p.setPen(look.dim)
                    p.setFont(themes.font_for(cell.name, _FONT))
                    place = cell.at.adjusted(_ACROSS, 0, -_ACROSS, 0)
                    name = p.fontMetrics().elidedText(cell.name, Qt.TextElideMode.ElideRight, place.width())
                    p.drawText(place, Qt.AlignmentFlag.AlignCenter, name)
            if self._near is not None and self._near[1] is not Edge.FLOAT:
                cell, edge = self._near
                at = QRectF(cell.at).adjusted(1.5, 1.5, -1.5, -1.5)
                p.setPen(QPen(look.mark, 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                ends = {
                    Edge.LEFT: (at.topLeft(), at.bottomLeft()),
                    Edge.RIGHT: (at.topRight(), at.bottomRight()),
                    Edge.TOP: (at.topLeft(), at.topRight()),
                    Edge.BOTTOM: (at.bottomLeft(), at.bottomRight()),
                }
                p.drawLine(*ends[edge])


class _Block(QPushButton):
    """One group. A click or the keyboard chooses it, the mouse can also drag it and the arrow keys move it."""

    def __init__(self, parent: GroupMap, number: int) -> None:
        super().__init__(parent)
        self.number = number
        self.title = ""
        self.dragged = False
        self._pressed: QPoint | None = None
        self.setCheckable(True)
        self.setStyleSheet("min-height: 0; padding: 0; border: 0")  # it can be lower than other buttons
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setAccessibleDescription(_KEYS)

    @override
    def nextCheckState(self) -> None:
        self.setChecked(True)

    @override
    def keyPressEvent(self, e: QKeyEvent) -> None:
        way, held = _WAYS.get(e.key()), e.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
        ctrl = held == Qt.KeyboardModifier.ControlModifier
        if way is None or self._pressed is not None or not (ctrl or held == Qt.KeyboardModifier.NoModifier):
            super().keyPressEvent(e)
            return
        self.setChecked(True)
        self.parentWidget().steered.emit(self.number, way, ctrl)

    @override
    def mousePressEvent(self, e: QMouseEvent) -> None:
        super().mousePressEvent(e)
        if e.button() == Qt.MouseButton.LeftButton:
            self._pressed = e.position().toPoint()

    @override
    def mouseMoveEvent(self, e: QMouseEvent) -> None:
        if self._pressed is None:
            return
        moved = e.position().toPoint() - self._pressed
        if not self.dragged and moved.manhattanLength() < _DRAG:
            return
        if not self.dragged:
            self.dragged = True
            self.setChecked(True)
            self.raise_()
        self.move(self.pos() + moved)
        self.parentWidget().drag(self.mapToParent(self._pressed))

    @override
    def mouseReleaseEvent(self, e: QMouseEvent) -> None:
        dragged, pressed = self.dragged, self._pressed
        self.dragged, self._pressed = False, None
        super().mouseReleaseEvent(e)
        if dragged:
            self.parentWidget().drop(self, self.mapToParent(pressed))

    @override
    def paintEvent(self, _event) -> None:
        look, on = self.window().look, self.isChecked()
        with painting(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(Qt.PenStyle.NoPen if on else QPen(look.dim, 1))
            p.setBrush(look.chosen if on else look.track)
            p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 4, 4)
            if self.hasFocus():
                p.setPen(QPen(look.on_chosen if on else look.mark, 1))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRoundedRect(QRectF(self.rect()).adjusted(2.5, 2.5, -2.5, -2.5), 3, 3)
            p.setPen(look.on_chosen if on else look.ink)
            p.setFont(themes.font_for(self.title, _FONT))
            place = self.rect().adjusted(4, 0, -4, 0)
            if place.height() < _FONT:  # many at one edge; the tooltip has the name
                return
            p.drawText(
                place,
                Qt.AlignmentFlag.AlignCenter,
                p.fontMetrics().elidedText(self.title, Qt.TextElideMode.ElideRight, place.width()),
            )
