"""An ordinary window of frosted glass, for the settings, and the controls that go with it.

Always frosted, whatever the strip looks like. In Windows' high contrast it is solid, in the colours chosen there.
"""

from dataclasses import dataclass
from typing import TYPE_CHECKING, override

import shiboken6
from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QCompleter,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QScrollArea,
    QSlider,
    QStyle,
    QStyledItemDelegate,
    QVBoxLayout,
    QWidget,
)

from sys_stat_widgets.config import Theme
from sys_stat_widgets.ui import theme as themes
from sys_stat_widgets.ui.glass import GlassWindow
from sys_stat_widgets.ui.painting import painting
from sys_stat_widgets.win32 import glass as native
from sys_stat_widgets.win32 import zorder
from sys_stat_widgets.win32.glass import Shape

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from PySide6.QtCore import QAbstractItemModel, QModelIndex
    from PySide6.QtGui import QMouseEvent, QWheelEvent
    from PySide6.QtWidgets import QStyleOptionViewItem

    from sys_stat_widgets.win32.messages import Event

# The lowest at which every text has a contrast of 4.5 over white and over black. The mockup's 66% gives quiet text 3.8.
OPACITY = 0.72
UNBLURRED_OPACITY = 0.97  # where Windows does not blur, what is behind would make the text hard to read
FONT_SIZE = 14
_RADIUS, _TITLE_HEIGHT = 10, 40
_LARGEST = 0.9  # of the display
_SMALLEST = QSize(740, 320)
_BORDER = 6  # how near an edge the pointer must be to change the size
_LATE = {Theme.DARK: "#ffc896", Theme.LIGHT: "#6b2e00"}  # the usual ones are for stronger tints
_LOOK_MS, _LOOKS_PER_REFRESH = 200, 5
_BOX, _GAP, _LINE = 16, 8, 26  # a check box, the space beside it, and the height of its row
_DISABLED = 0.45


@dataclass(frozen=True, slots=True)
class Look:
    tint: QColor  # solid; the window adds the transparency
    ink: QColor
    dim: QColor
    track: QColor
    edge: QColor
    mark: QColor
    on_mark: QColor
    chosen: QColor  # behind what is chosen, and its text
    on_chosen: QColor
    late: QColor  # for what went wrong


def look_of(theme: Theme) -> Look:
    def named(name: str) -> QColor:
        return QColor(themes.color(theme, name))

    # The light edge is for glass; round a button on light glass it can't be seen.
    edge = _with_opacity(named("ink"), 0.35) if theme is Theme.LIGHT else named("edge")
    names = ("tint", "ink", "dim", "track")
    late = QColor(_LATE[theme])
    return Look(*map(named, names), edge, named("mark"), named("on_mark"), named("ink"), named("tint"), late)


def high_contrast_look() -> Look:
    window, ink, chosen, on_chosen = (QColor(*c) for c in native.system_colors())
    return Look(window, ink, ink, window, ink, chosen, on_chosen, chosen, on_chosen, ink)


def _with_opacity(color: QColor, opacity: float) -> QColor:
    result = QColor(color)
    result.setAlphaF(opacity)
    return result


def _css(color: QColor) -> str:
    return f"rgba({color.red()},{color.green()},{color.blue()},{color.alphaF():.3f})"


def _style_sheet(look: Look) -> str:
    ink, dim, track, edge = _css(look.ink), _css(look.dim), _css(look.track), _css(look.edge)
    mark, chosen, on_chosen = _css(look.mark), _css(look.chosen), _css(look.on_chosen)
    faint = _css(_with_opacity(look.ink, _DISABLED))
    return f"""
        QLabel {{ color: {ink}; background: transparent; }}
        QLabel[quiet="true"] {{ color: {dim}; }}
        QLabel[quiet="late"] {{ color: {_css(look.late)}; }}
        #card {{ background: transparent; border: 1px solid {edge}; border-radius: 8px; }}
        QScrollArea, #page {{ background: transparent; border: 0; }}
        #pages {{ background: transparent; border: 0; border-left: 1px solid {edge}; }}
        QPushButton {{ color: {ink}; background: transparent; border: 1px solid {edge}; border-radius: 6px;
            min-height: 30px; padding: 0 10px; }}
        QPushButton:hover {{ background: {track}; }}
        QPushButton:checked, QPushButton[main="true"] {{ color: {on_chosen}; background: {chosen}; }}
        QPushButton[tab="true"] {{ border: 0; text-align: left; }}
        QPushButton:disabled {{ color: {faint}; background: transparent; }}
        QPushButton:checked:disabled {{ background: {track}; }}
        QLineEdit {{ color: {ink}; background: transparent; border: 1px solid {edge}; border-radius: 6px;
            min-height: 30px; padding: 0 10px; placeholder-text-color: {dim};
            selection-color: {on_chosen}; selection-background-color: {chosen}; }}
        QLineEdit:disabled {{ color: {faint}; }}
        QListWidget {{ color: {ink}; background: transparent; border: 1px solid {edge}; border-radius: 6px;
            padding: 3px; outline: 0; }}
        QSlider {{ min-height: 24px; background: transparent; }}
        QSlider::groove:horizontal {{ height: 4px; border-radius: 2px; background: {track}; border: 0; }}
        QSlider::sub-page:horizontal {{ border-radius: 2px; background: {mark}; }}
        QSlider::handle:horizontal {{ width: 16px; margin: -6px 0; border-radius: 8px; background: {mark}; }}
        QSlider::sub-page:horizontal:disabled, QSlider::handle:horizontal:disabled {{ background: {faint}; }}
        QScrollBar:vertical {{ width: 10px; background: transparent; border: 0; margin: 0; }}
        QScrollBar::handle:vertical {{ background: {track}; border-radius: 3px; margin: 2px; min-height: 30px; }}
        QScrollBar::handle:vertical:hover {{ background: {dim}; }}
        QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
        QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
    """ + _list_style(look, "QComboBox QAbstractItemView", 6)


def _list_style(look: Look, name: str, radius: int) -> str:
    """Of a list that opens below a control."""
    return f"""
        {name} {{ color: {_css(look.ink)}; background: {_css(look.tint)}; border: 1px solid {_css(look.edge)};
            border-radius: {radius}px; padding: 3px; outline: 0; }}
        {name}::item {{ min-height: 28px; padding: 0 8px; border-radius: 4px; }}
        {name}::item:selected {{ color: {_css(look.on_chosen)}; background: {_css(look.chosen)}; }}
    """


class Page(QScrollArea):
    """A page of the window, that scrolls when the window is lower than what is in ``body``."""

    def __init__(self) -> None:
        super().__init__()
        self.body = QWidget()
        self.body.setObjectName("page")
        self.setWidget(self.body)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.viewport().setAutoFillBackground(False)
        self.body.setAutoFillBackground(False)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.verticalScrollBar().valueChanged.connect(lambda _: self.window().update())


class FrostedWindow(GlassWindow):
    """Moved by its title row, resized at its edges, closed by its button, Alt+F4 or Esc. ``content`` holds the rest."""

    def __init__(self, title: str, width: int, height: int) -> None:
        super().__init__(title, shadow=True, ordinary=True)
        self.look = look_of(self.theme)
        self.opacity = OPACITY
        self._contrast: bool | None = None
        self._placed = False
        self._wanted = QSize(width, height)  # what the user chose, on a display with room for it
        self.content = QWidget()
        self.title = _TitleRow(title)
        whole = QVBoxLayout(self)
        whole.setContentsMargins(0, 0, 0, 6)
        whole.setSpacing(0)
        whole.addWidget(self.title)
        whole.addWidget(self.content, 1)
        self.setMinimumSize(_SMALLEST)
        self.resize(self._wanted)
        self.borders = [_Border(self, edges) for edges in _BORDERS]
        self.ring = _FocusRing(self)
        self._looks = 0
        self._look_timer = QTimer(self)
        self._look_timer.setInterval(_LOOK_MS)
        self._look_timer.timeout.connect(self._look_around)
        self.set_theme(self.theme)

    def set_theme(self, theme: Theme) -> None:
        contrast = native.high_contrast()
        look = high_contrast_look() if contrast else look_of(theme)
        if (theme, contrast, look) == (self.theme, self._contrast, self.look):  # one contrast theme can follow another
            return
        self._contrast, self.look = contrast, look
        self.setStyleSheet(_style_sheet(self.look))
        self.set_appearance(theme, 1 if contrast else OPACITY, blurred=not contrast, on_top=False)

    def _tint(self) -> float:
        return UNBLURRED_OPACITY if self.backing.missing else self.opacity

    # --- place and size -----------------------------------------------------------------------

    def fit(self) -> None:
        """On the display, and no larger than that."""
        room = self.screen().availableGeometry()
        width = min(self._wanted.width(), round(room.width() * _LARGEST))
        self.resize(width, min(self._wanted.height(), round(room.height() * _LARGEST)))
        at = self.pos()
        if not self._placed:
            self._placed = True
            at = room.center() - self.rect().center()
        x = min(max(at.x(), room.left() - self.width() + 120), room.right() - 120)  # some of the title row
        y = min(max(at.y(), room.top()), room.bottom() - _TITLE_HEIGHT)
        self.move(x, y)

    def resize_by_hand(self, before: QRect, edges: Qt.Edge, by: QPoint) -> None:
        """The user has pulled these edges of the window, which was at ``before``, this far."""
        least = self.minimumSize()
        left, top, right, bottom = before.left(), before.top(), before.right(), before.bottom()
        if Qt.Edge.LeftEdge in edges:
            left = min(left + by.x(), right + 1 - least.width())
        if Qt.Edge.RightEdge in edges:
            right = max(right + by.x(), left - 1 + least.width())
        if Qt.Edge.TopEdge in edges:
            top = min(top + by.y(), bottom + 1 - least.height())
        if Qt.Edge.BottomEdge in edges:
            bottom = max(bottom + by.y(), top - 1 + least.height())
        self.setGeometry(QRect(QPoint(left, top), QPoint(right, bottom)))
        self._wanted = self.size()

    @override
    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self.set_panes((Shape(0, 0, self.width(), self.height(), _RADIUS),))
        self.ring.setGeometry(self.rect())
        for border in self.borders:
            border.follow()

    @override
    def showEvent(self, e) -> None:
        self.fit()
        self._look_timer.start()
        super().showEvent(e)

    @override
    def hideEvent(self, e) -> None:
        self._look_timer.stop()
        super().hideEvent(e)

    def _look_around(self) -> None:
        """Windows says nothing when the user goes to another virtual desktop, where the glass would stay."""
        away = zorder.is_cloaked(self.backing.handle())
        if away != self.backing.concealed:
            self.backing.concealed = away
            self.follow()
        self._looks += 1
        if self._looks % _LOOKS_PER_REFRESH == 0:
            self.backing.refresh()

    @override
    def noticed(self, event: Event) -> None:
        if event is event.SETTINGS:  # maybe high contrast
            QTimer.singleShot(0, self, lambda: self.set_theme(self.theme))
        elif event is event.RENEW:  # maybe its display is gone
            QTimer.singleShot(1000, self, lambda: self.isVisible() and not self.isMinimized() and self.fit())

    # --- keyboard and painting ----------------------------------------------------------------

    @override
    def keyPressEvent(self, e) -> None:
        if e.key() == Qt.Key.Key_Escape:
            self.close()
        else:
            super().keyPressEvent(e)

    @override
    def paintEvent(self, _event) -> None:
        with painting(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            edge = self.look.edge if self._contrast else themes.color(self.theme, "edge")
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(_with_opacity(self.look.tint, self._tint()))
            p.drawRoundedRect(QRectF(self.rect()), _RADIUS, _RADIUS)
            p.setPen(QPen(edge, 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), _RADIUS - 0.5, _RADIUS - 0.5)


class _TitleRow(QWidget):
    def __init__(self, title: str) -> None:
        super().__init__()
        self._grab: QPointF | None = None
        self.setFixedHeight(_TITLE_HEIGHT)
        line = QHBoxLayout(self)
        line.setContentsMargins(20, 0, 0, 0)
        line.setSpacing(0)
        label = QLabel(title)
        label.setFont(themes.font(FONT_SIZE, 600))
        line.addWidget(label, 1)
        self.minimize, self.close_button = _TitleButton("Minimize"), _TitleButton("Close")
        self.minimize.clicked.connect(lambda: self.window().showMinimized())
        self.close_button.clicked.connect(lambda: self.window().close())
        line.addWidget(self.minimize)
        line.addWidget(self.close_button)

    @override
    def mousePressEvent(self, e: QMouseEvent) -> None:
        if e.button() == Qt.MouseButton.LeftButton:
            self._grab = e.globalPosition() - QPointF(self.window().pos())

    @override
    def mouseMoveEvent(self, e: QMouseEvent) -> None:
        if self._grab is not None:
            self.window().drag_to(e.globalPosition(), self._grab)

    @override
    def mouseReleaseEvent(self, _event: QMouseEvent) -> None:
        if self._grab is not None:
            self._grab = None
            self.window().fit()  # perhaps on a display of another height


_LEFT, _TOP, _RIGHT, _BOTTOM = Qt.Edge.LeftEdge, Qt.Edge.TopEdge, Qt.Edge.RightEdge, Qt.Edge.BottomEdge
_BORDERS = (_LEFT, _TOP, _RIGHT, _BOTTOM, _LEFT | _TOP, _RIGHT | _TOP, _LEFT | _BOTTOM, _RIGHT | _BOTTOM)


class _Border(QWidget):
    """An edge or corner of the window that can be pulled. A window without Windows' own frame has none."""

    def __init__(self, window: FrostedWindow, edges: Qt.Edge) -> None:
        super().__init__(window)
        self._edges = edges
        self._pressed: tuple[QPoint, QRect] | None = None
        across, down = bool(edges & (_LEFT | _RIGHT)), bool(edges & (_TOP | _BOTTOM))
        if across and down:
            falling = edges in (_LEFT | _TOP, _RIGHT | _BOTTOM)
            self.setCursor(Qt.CursorShape.SizeFDiagCursor if falling else Qt.CursorShape.SizeBDiagCursor)
        else:
            self.setCursor(Qt.CursorShape.SizeHorCursor if across else Qt.CursorShape.SizeVerCursor)

    def follow(self) -> None:
        whole = self.parentWidget().rect()
        place = QRect(whole)
        if _LEFT in self._edges:
            place.setWidth(_BORDER)
        if _RIGHT in self._edges:
            place.setLeft(whole.right() + 1 - _BORDER)
        if _TOP in self._edges:
            place.setHeight(_BORDER)
        if _BOTTOM in self._edges:
            place.setTop(whole.bottom() + 1 - _BORDER)
        self.setGeometry(place)
        self.raise_()

    @override
    def mousePressEvent(self, e: QMouseEvent) -> None:
        if e.button() == Qt.MouseButton.LeftButton:
            self._pressed = e.globalPosition().toPoint(), self.window().geometry()

    @override
    def mouseMoveEvent(self, e: QMouseEvent) -> None:
        if self._pressed is not None:
            start, before = self._pressed
            self.window().resize_by_hand(before, self._edges, e.globalPosition().toPoint() - start)

    @override
    def mouseReleaseEvent(self, _event: QMouseEvent) -> None:
        self._pressed = None


class _TitleButton(QPushButton):
    def __init__(self, name: str) -> None:
        super().__init__()
        self.setAccessibleName(name)
        self.setToolTip(name)
        self.setFixedSize(46, _TITLE_HEIGHT)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # as in other windows; the keyboard has Alt+F4 and Esc

    @override
    def paintEvent(self, _event) -> None:
        with painting(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            if self.underMouse():
                p.fillRect(self.rect().adjusted(0, 1, -1, 0), self.window().look.track)
            p.setPen(QPen(self.window().look.ink, 1.2))
            c = QRectF(self.rect()).center()
            if self.accessibleName() == "Close":
                p.drawLine(c + QPointF(-5, -5), c + QPointF(5, 5))
                p.drawLine(c + QPointF(-5, 5), c + QPointF(5, -5))
            else:
                p.drawLine(c + QPointF(-5, 0), c + QPointF(5, 0))


class _FocusRing(QWidget):
    """Shows where the keyboard is, in all controls alike, once the user goes there with the keyboard."""

    def __init__(self, window: FrostedWindow) -> None:
        super().__init__(window)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.on: QWidget | None = None
        self._by_keyboard = False
        QApplication.instance().focusChanged.connect(self._focus_changed)
        self.hide()

    def _focus_changed(self, before: QWidget | None, now: QWidget | None) -> None:
        if self.on is not None:
            if shiboken6.isValid(self.on):  # not when it is being destroyed, as at the end
                self.on.removeEventFilter(self)
            self.on = None
        if before is not None:  # not when the window itself comes to the front
            self._by_keyboard = not QGuiApplication.mouseButtons()
        if now is not None and now.window() is self.window():
            self.on = now
            now.installEventFilter(self)
        self.setVisible(self._by_keyboard and self.on is not None)
        self.raise_()
        self.update()

    @override
    def eventFilter(self, watched: QObject, e: QEvent) -> bool:
        if watched is self.on:
            if e.type() in (QEvent.Type.Move, QEvent.Type.Resize):
                self.update()
            elif e.type() is QEvent.Type.Destroy:
                self.on = None
        return False

    @override
    def paintEvent(self, _event) -> None:
        if self.on is None:
            return
        with painting(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            window = self.window()
            page = self.on.parentWidget()
            while page is not None and not isinstance(page, Page):
                page = page.parentWidget()
            if page is not None:
                p.setClipRect(QRect(page.mapTo(window, QPoint()), page.size()))
            at = QRectF(self.on.mapTo(window, self.on.rect().topLeft()), self.on.size()).adjusted(-3, -3, 3, 3)
            at = at.intersected(QRectF(self.rect()).adjusted(1, 1, -1, -1))
            p.setPen(QPen(window.look.mark, 2))
            p.drawRoundedRect(at.adjusted(1, 1, -1, -1), 8, 8)


# --- controls ---------------------------------------------------------------------------------


def paint_check(p: QPainter, box: QRectF, on: bool, fill: QColor, tick: QColor, border: QColor) -> None:
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    if not on:
        p.setPen(QPen(border, 1.5))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(box.adjusted(0.75, 0.75, -0.75, -0.75), 3.5, 3.5)
        return
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(fill)
    p.drawRoundedRect(box, 4, 4)
    pen = QPen(tick, 2)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    x, y = box.x(), box.y()
    p.drawPolyline(QPolygonF([QPointF(x + 4, y + 8.5), QPointF(x + 7, y + 11.5), QPointF(x + 12, y + 5)]))


class CheckBox(QCheckBox):
    def __init__(self, text: str) -> None:
        super().__init__(text.replace("&", "&&"))  # or Qt would take what follows as a shortcut
        self.words = text
        self.setAccessibleName(text)
        self.setFont(themes.font_for(text, FONT_SIZE))

    @override
    def sizeHint(self) -> QSize:
        return QSize(_BOX + _GAP + self.fontMetrics().horizontalAdvance(self.words) + 2, _LINE)

    @override
    def minimumSizeHint(self) -> QSize:
        return QSize(_BOX + _GAP + 40, _LINE)  # a long name is cut off

    @override
    def hitButton(self, pos) -> bool:
        return self.rect().contains(pos)

    @override
    def paintEvent(self, _event) -> None:
        look = self.window().look
        with painting(self) as p:
            p.setOpacity(1 if self.isEnabled() else _DISABLED)
            box = QRectF(0, (self.height() - _BOX) / 2, _BOX, _BOX)
            paint_check(p, box, self.isChecked(), look.mark, look.on_mark, look.dim)
            _write(p, self.rect().adjusted(_BOX + _GAP, 0, 0, 0), self.words, look.ink)


def _write(p: QPainter, place: QRect, text: str, color: QColor) -> None:
    p.setPen(color)
    text = p.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, place.width())
    p.drawText(place, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)


class ComboBox(QComboBox):
    """Leaves the wheel to the page, unless the user is working with it."""

    def __init__(self) -> None:
        super().__init__()
        self.setFont(themes.font(FONT_SIZE))
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)  # not by the wheel
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setItemDelegate(QStyledItemDelegate(self))  # the usual one ignores the style sheet
        popup = self.view().window()
        popup.setWindowFlags(
            Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint | Qt.WindowType.NoDropShadowWindowHint
        )
        popup.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

    @override
    def sizeHint(self) -> QSize:
        return QSize(super().sizeHint().width(), 32)

    @override
    def minimumSizeHint(self) -> QSize:
        return QSize(super().minimumSizeHint().width(), 32)

    @override
    def wheelEvent(self, e: QWheelEvent) -> None:
        if self.hasFocus():
            super().wheelEvent(e)
        else:
            e.ignore()

    @override
    def paintEvent(self, _event) -> None:
        with painting(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setOpacity(1 if self.isEnabled() else _DISABLED)
            look = self.window().look
            p.setPen(QPen(look.edge, 1))
            p.setBrush(look.track if self.underMouse() and self.isEnabled() else Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 6, 6)
            p.setPen(QPen(look.ink, 1.4))
            x, y = self.width() - 18, self.height() / 2
            p.drawPolyline(QPolygonF([QPointF(x - 4, y - 2), QPointF(x, y + 2), QPointF(x + 4, y - 2)]))
            _write(p, self.rect().adjusted(10, 0, -30, 0), self.currentText(), look.ink)


class Slider(QSlider):
    """Leaves the wheel to the page too."""

    def __init__(self) -> None:
        super().__init__(Qt.Orientation.Horizontal)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    @override
    def wheelEvent(self, e: QWheelEvent) -> None:
        if self.hasFocus():
            super().wheelEvent(e)
        else:
            e.ignore()


class Button(QPushButton):
    def __init__(self, text: str, main: bool = False) -> None:
        super().__init__(text)
        self.setFont(themes.font(FONT_SIZE))
        self.setProperty("main", "true" if main else "false")


class Field(QLineEdit):
    """A line to type or paste in."""

    def __init__(self, name: str, example: str = "") -> None:
        super().__init__()
        self.setAccessibleName(name)
        self.setPlaceholderText(example)
        self.setFont(themes.font(FONT_SIZE))


class SearchField(Field):
    """A line to type a part of a name in, which lists those that have it."""

    picked = Signal(str)

    def __init__(self, name: str, example: str, names: Sequence[str]) -> None:
        super().__init__(name, example)
        completer = QCompleter(names, self)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.activated[str].connect(self.picked)
        self.list = completer.popup()
        self.list.setFont(self.font())
        self.list.setItemDelegate(QStyledItemDelegate(self.list))  # as for ``ComboBox``
        self.setCompleter(completer)
        self.textEdited.connect(self._dress_list)

    def _dress_list(self) -> None:
        """It is a window of its own, which does not get the style sheet of this one."""
        style = _list_style(self.window().look, "QAbstractItemView", 0)
        if style != self.list.styleSheet():
            self.list.setStyleSheet(style)


class Choices(QWidget):
    """Buttons beside each other, of which one is pressed."""

    chosen = Signal(object)

    def __init__(self, names: dict) -> None:
        super().__init__()
        line = QHBoxLayout(self)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(4)
        self._group = QButtonGroup(self)
        self.buttons: dict[object, QPushButton] = {}
        for value, name in names.items():
            button = Button(name)
            button.setCheckable(True)
            button.clicked.connect(lambda _on, v=value: self.chosen.emit(v))
            self._group.addButton(button)
            line.addWidget(button, 1)
            self.buttons[value] = button

    def set_value(self, value: object) -> None:
        """A value without a button leaves none of them pressed."""
        self._group.setExclusive(False)
        for each, button in self.buttons.items():
            button.setChecked(each == value)
        self._group.setExclusive(True)


class CheckList(QListWidget):
    """Rows with a check box, whose order is changed by dragging."""

    def __init__(self) -> None:
        super().__init__()
        self.setFont(themes.font(FONT_SIZE))
        self.setItemDelegate(_CheckRow(self))
        self.setMouseTracking(True)
        self.viewport().setAutoFillBackground(False)


class _CheckRow(QStyledItemDelegate):
    @override
    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:
        return QSize(120, 28)

    @override
    def paint(self, p: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        look = self.parent().window().look
        at = QRectF(option.rect)
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        if selected or option.state & QStyle.StateFlag.State_MouseOver:
            p.setBrush(look.chosen if selected else look.track)
            p.drawRoundedRect(at, 4, 4)
        on = Qt.CheckState(index.data(Qt.ItemDataRole.CheckStateRole)) == Qt.CheckState.Checked
        # On an inverted row the check box is inverted too, or it could not be seen.
        colors = (look.on_chosen, look.chosen, look.on_chosen) if selected else (look.mark, look.on_mark, look.dim)
        paint_check(p, _check_place(option.rect), on, *colors)
        p.setFont(self.parent().font())
        _write(
            p, option.rect.adjusted(8 + _BOX + _GAP, 0, -8, 0), index.data(), look.on_chosen if selected else look.ink
        )
        p.restore()

    @override
    def editorEvent(
        self, e: QEvent, model: QAbstractItemModel, option: QStyleOptionViewItem, index: QModelIndex
    ) -> bool:
        if e.type() in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick, QEvent.Type.MouseButtonRelease):
            hit = _check_place(option.rect).adjusted(-6, -6, 4, 6).contains(e.position())
            if hit and e.type() is QEvent.Type.MouseButtonRelease and e.button() is Qt.MouseButton.LeftButton:
                on = Qt.CheckState(index.data(Qt.ItemDataRole.CheckStateRole)) == Qt.CheckState.Checked
                new = Qt.CheckState.Unchecked if on else Qt.CheckState.Checked
                return model.setData(index, new, Qt.ItemDataRole.CheckStateRole)
            return False
        return super().editorEvent(e, model, option, index)  # the space bar


def _check_place(row: QRect) -> QRectF:
    return QRectF(row.x() + 8, row.y() + (row.height() - _BOX) / 2, _BOX, _BOX)


class Tabs(QWidget):
    """The names of the pages, one below another. The arrow keys go from one to the next."""

    chosen = Signal(object)

    def __init__(self, names: dict) -> None:
        super().__init__()
        column = QVBoxLayout(self)
        column.setContentsMargins(8, 4, 8, 8)
        column.setSpacing(2)
        self._group = QButtonGroup(self)
        self.buttons: dict[object, QPushButton] = {}
        for value, name in names.items():
            button = Button(name)
            button.setProperty("tab", "true")
            button.setCheckable(True)
            button.toggled.connect(lambda on, v=value: on and self.chosen.emit(v))
            self._group.addButton(button)
            column.addWidget(button)
            self.buttons[value] = button
        column.addStretch()


class Notice(QFrame):
    """Says something in the window itself, and can ask for a yes. Hidden while there is nothing to say."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("card")
        self._action: Callable[[], None] | None = None
        line = QHBoxLayout(self)
        line.setContentsMargins(12, 8, 8, 8)
        line.setSpacing(8)
        self.text = label("")
        self.text.setWordWrap(True)
        self.yes, self.no = Button("", main=True), Button("")
        line.addWidget(self.text, 1)
        line.addWidget(self.yes)
        line.addWidget(self.no)
        self.yes.clicked.connect(self._do)
        self.no.clicked.connect(self.clear)
        self.hide()

    def tell(self, text: str, button: str = "", action: Callable[[], None] | None = None, no: str = "Close") -> None:
        """With ``button`` the user can have ``action`` done."""
        self.text.setTextFormat(Qt.TextFormat.PlainText)
        self.text.setFont(themes.font_for(text, FONT_SIZE))
        self.text.setText(text)
        self._action = action
        self.yes.setText(button)
        self.yes.setVisible(bool(button))
        self.no.setText(no)
        self.show()

    def _do(self) -> None:
        action = self._action
        self.clear()
        if action is not None:
            action()

    def clear(self) -> None:
        self._action = None
        self.hide()


def page_title(text: str) -> QLabel:
    result = QLabel(text)
    result.setFont(themes.font(18, 600))
    return result


def label(text: str) -> QLabel:
    result = QLabel(text)
    result.setFont(themes.font(FONT_SIZE))
    return result


def note(text: str) -> QLabel:
    result = label(text)
    result.setWordWrap(True)
    result.setProperty("quiet", "true")
    return result


def heading(text: str) -> QLabel:
    result = QLabel(text)
    result.setFont(themes.font(FONT_SIZE, 600))
    return result
