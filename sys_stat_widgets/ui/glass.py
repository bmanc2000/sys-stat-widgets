"""Windows made of glass: the strip, its toolbar and its flyout.

``Backing`` is the only place that uses Windows' blur or changes a window's layer. The blur is a second window that lies
directly beneath the content window and has to follow everything it does.
"""

from typing import TYPE_CHECKING, override

from PySide6.QtCore import QEvent, QPointF, Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QWidget

from sys_stat_widgets.config import Theme
from sys_stat_widgets.ui.designs.base import paint_pane
from sys_stat_widgets.ui.shadow import Shadow
from sys_stat_widgets.win32 import glass as native
from sys_stat_widgets.win32 import messages, zorder
from sys_stat_widgets.win32.glass import Shape
from sys_stat_widgets.win32.messages import Event

if TYPE_CHECKING:
    from PySide6.QtGui import QPainter

_RENEW_MS = 500  # an unlock or display change comes as a burst of messages
_REFRESH_MS = 400
_MOUSE_LOST_MS = 50


class Backing:
    """The blur behind one window, and the window's layer. Call ``follow`` after the window changed in any way."""

    def __init__(self, window: QWidget, ordinary: bool = False) -> None:
        """An ``ordinary`` window is stacked by Windows alone."""
        self._window, self._ordinary = window, ordinary
        self.panes: tuple[Shape, ...] = ()
        self.scale = 1.0
        self.wanted = True  # blur is on in the settings
        self.on_top = True  # False: like any other window
        self.concealed = False  # the window is there but fully transparent
        self._glass = native.Glass()
        self._refused = False  # Windows can't or may not blur now
        self._layer: object = None  # the one Windows was last asked for, and for which handle
        self._hidden = True
        self._shapes: object = None
        self._rect: object = None
        self._showing = False
        # When a glass is made, or put elsewhere in the stack, at the same moment as a window appears behind it, Windows
        # can go on showing blur of what was there before.
        self._refresh_timer = QTimer(window)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.setInterval(_REFRESH_MS)
        self._refresh_timer.timeout.connect(self.refresh)

    @property
    def active(self) -> bool:
        return bool(self._glass.hwnd)

    @property
    def missing(self) -> bool:
        """Blur is on in the settings, but Windows does not do it: Windows 10, or transparency effects are off."""
        return self.wanted and self._refused

    def handle(self) -> int:
        """The window's Windows handle, or 0 if it has none, as on Qt's offscreen platform."""
        return int(self._window.internalWinId()) if QGuiApplication.platformName() == "windows" else 0

    def follow(self) -> None:
        """Make the glass match the window's place, size, scaling, visibility and layer."""
        hwnd = self.handle()
        if not self._window.isVisible() or self._window.isMinimized() or not hwnd:
            self._hidden = True
            self._hide()
            return
        chosen, shown = self._layer != (hwnd, self.on_top), self._hidden
        self._layer, self._hidden = (hwnd, self.on_top), False
        if self.on_top:
            if chosen or shown:
                zorder.keep_on_top(hwnd)
        elif chosen and not self._ordinary:
            zorder.bring_forward(hwnd)
        if not self.wanted or self.concealed:
            self._hide()
            return
        if not self.active:
            if self._refused:
                return
            self._shapes = self._rect = None
            self._refused = not self._glass.create()
            if self._refused:
                self._window.update()  # with a stronger tint
                return
            self._refresh_timer.start()
        pixels = self.scale * self._window.devicePixelRatioF()
        shapes = tuple(Shape(*(v * pixels for v in pane)) for pane in self.panes)
        if shapes != self._shapes:
            self._shapes = shapes if self._glass.set_shapes(shapes) else None
        rect = native.window_rect(hwnd)
        if rect is not None and rect != self._rect:
            self._rect = rect if self._glass.move(*rect) else None
        self.restack()  # before it shows
        if not self._showing:
            self._showing = self._glass.show()

    def above(self) -> int:
        """While it is hidden: the window it belongs beneath when it shows again, or 0 if that does not matter.

        Windows puts a window that is shown before all others. For one that is like any other window that is only right
        if the user asked for it, not after a full-screen app has ended.
        """
        hwnd = self.handle()
        kept = not self.on_top and not self._ordinary and self._layer == (hwnd, False)
        return zorder.window_above(hwnd) if kept else 0

    def go_beneath(self, above: int) -> None:
        zorder.place_below(self.handle(), above)
        self.restack()

    def rise(self) -> None:
        """Before other windows, without making it the active one, if it is like any other window."""
        if not self.on_top and not self._ordinary and self._window.isVisible():
            zorder.bring_forward(self.handle())
            self.restack()

    def come_forward(self) -> None:
        """Bring it before other windows and make it the active one. Only as the answer to a click: Windows allows it
        then.
        """
        hwnd = self.handle()
        if not zorder.is_active(hwnd):
            self.rise()
            zorder.make_active(hwnd)

    def restack(self) -> None:
        """Go back directly beneath the window. Moving the glass sends the window no message, so this can't loop."""
        hwnd = self.handle()
        if self.active and self._window.isVisible() and hwnd and not self._glass.is_below(hwnd):
            self._glass.place_below(hwnd)
            if self._showing:
                self._refresh_timer.start()

    def _hide(self) -> None:
        self._refresh_timer.stop()
        self._glass.hide()
        self._showing = False

    def refresh(self) -> None:
        """Have the blur show what is behind now. Windows misses some changes, so this is called every second."""
        if self._showing:
            self._glass.refresh()

    def bottom(self) -> int:
        """The lower of the window and its glass."""
        return self._glass.hwnd if self._showing else self.handle()

    def move_to(self, x: int, y: int) -> bool:
        """Move window and glass in one step, in physical pixels."""
        hwnd = self.handle()
        rect = native.window_rect(hwnd)
        if rect is None:
            return False
        rect = (x, y, *rect[2:])
        places = [(hwnd, *rect)]
        if self.active:
            places.append((self._glass.hwnd, *rect))
            self._rect = rect
        return native.move_together(places)

    def renew(self) -> None:
        """Make the glass again, and find out again whether Windows allows it."""
        self.close()
        self._refused = False
        self.follow()
        self._window.update()

    def settings_changed(self) -> None:
        if self.wanted and native.available() != self.active:
            self.renew()

    def close(self) -> None:
        self._hide()
        self._glass.close()


class GlassWindow(QWidget):
    """A frameless window without a taskbar entry that a click does not make the active one, unless it is an ordinary
    one. A strip that is not kept on top asks for that itself.
    """

    watches_display = False  # whether it wants to know when the display goes off or on

    def __init__(self, title: str, shadow: bool = False, ordinary: bool = False) -> None:
        super().__init__()
        self.shadow = Shadow(on_top=not ordinary) if shadow else None
        self.setWindowTitle(title)
        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.NoDropShadowWindowHint
        if ordinary:
            flags |= Qt.WindowType.Window | Qt.WindowType.WindowSystemMenuHint | Qt.WindowType.WindowMinimizeButtonHint
        else:
            flags |= Qt.WindowType.Tool | Qt.WindowType.WindowDoesNotAcceptFocus
            self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
            self.setAttribute(Qt.WidgetAttribute.WA_AlwaysShowToolTips)
            self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.setMouseTracking(True)
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.theme = Theme.DARK
        self.opacity = 1.0
        self.ordinary = ordinary
        self.backing = Backing(self, ordinary)
        self._session_watched = 0  # the handle Windows reports locking and unlocking to
        self._display_watch = 0
        self._renew_timer = QTimer(self)
        self._renew_timer.setSingleShot(True)
        self._renew_timer.setInterval(_RENEW_MS)
        self._renew_timer.timeout.connect(self.backing.renew)

    def set_appearance(self, theme: Theme, opacity: float, blurred: bool, on_top: bool = True) -> None:
        self.theme, self.opacity = theme, opacity
        self.backing.wanted, self.backing.on_top = blurred, on_top
        self.follow()
        self.update()

    def set_panes(self, panes: tuple[Shape, ...], scale: float = 1) -> None:
        self.backing.panes, self.backing.scale = panes, scale
        self.follow()

    def follow(self) -> None:
        """Bring glass and shadow to where the window is."""
        self.backing.follow()
        if self.shadow is None:
            return
        if self.isVisible() and not self.isMinimized() and not self.backing.concealed:
            self.shadow.follow(self.geometry(), self._tint())
            self.shadow.show_below(self.backing.bottom())
        else:
            self.shadow.hide()

    def _tint(self) -> float:
        if self.backing.missing:  # nothing softens what is behind, so let less of it through
            return 1 - (1 - self.opacity) * 0.6
        return self.opacity

    def conceal(self, concealed: bool) -> None:
        """Make the window invisible while it keeps the mouse."""
        self.setWindowOpacity(0 if concealed else 1)
        self.backing.concealed = concealed
        self.follow()

    def paint_glass(self, p: QPainter) -> None:
        for pane in self.backing.panes:
            paint_pane(p, pane, self.theme, self._tint())

    def drag_to(self, pointer: QPointF, grab: QPointF) -> None:
        """Move so that the point ``grab`` of the window is under the pointer."""
        screen = QGuiApplication.screenAt(pointer.toPoint()) or self.screen()
        rect = native.window_rect(self.backing.handle())
        if rect is not None:
            # In physical pixels, so that it also works between displays with different scaling.
            corner = QPointF(screen.geometry().topLeft())
            at = corner + (pointer - corner) * screen.devicePixelRatio()
            x = at.x() - grab.x() / self.width() * rect[2]
            y = at.y() - grab.y() / self.height() * rect[3]
            if self.backing.move_to(round(x), round(y)):
                return
        self.move((pointer - grab).toPoint())

    @override
    def setVisible(self, visible: bool) -> None:
        # Qt sends its event before Windows shows the window, so its place can only be put right afterwards.
        above = self.backing.above() if visible and not self.isVisible() else 0
        super().setVisible(visible)
        if above:
            self.backing.go_beneath(above)

    @override
    def event(self, e: QEvent) -> bool:
        handled = super().event(e)
        if e.type() in _FOLLOWED:
            if self.isVisible():  # not when hidden by closing: that has just ended the watch
                self._watch_session()
            self.follow()
        return handled

    @override
    def nativeEvent(self, event_type, message):
        event = messages.read_event(int(message))
        match event:
            case Event.STACKED:
                self.backing.restack()
                if self.shadow is not None and self.shadow.isVisible():
                    self.shadow.show_below(self.backing.bottom())
            case Event.SETTINGS:
                self.backing.settings_changed()
            case Event.SPACE:
                self.space_changed()
            case Event.RENEW | Event.UNLOCKED | Event.AWAKE:
                self._renew_timer.start()
            case Event.MOUSE_LOST:
                # A little later, when the release of the button that usually causes this has been handled.
                QTimer.singleShot(_MOUSE_LOST_MS, self, self._check_mouse)
        if event is not None:
            self.noticed(event)
        # Only an ordinary window can be closed by the user. A strip that was clicked would get Alt+F4 too.
        return event is Event.CLOSE and not self.ordinary, 0

    def noticed(self, event: Event) -> None:
        """Windows told this window about something. Called while Windows waits, so be quick."""

    def _check_mouse(self) -> None:
        if not messages.has_mouse():
            self.mouse_lost()

    def mouse_lost(self) -> None:
        """The mouse went elsewhere, such as to the lock screen, so the release of a button was perhaps never seen."""

    def space_changed(self) -> None:
        """The taskbar or another window that reserves space moved. Only sent to a window that does so itself."""

    def _watch_session(self) -> None:
        hwnd = self.backing.handle()
        if hwnd and hwnd != self._session_watched:
            messages.watch_session(hwnd)
            self._session_watched = hwnd
            if self.watches_display:
                messages.unwatch_display(self._display_watch)
                self._display_watch = messages.watch_display(hwnd)

    def discard(self) -> None:
        """Close it for good. It has no parent that would delete it, and neither has its shadow."""
        self.close()
        if self.shadow is not None:
            self.shadow.deleteLater()
        self.deleteLater()

    @override
    def closeEvent(self, e) -> None:
        self._renew_timer.stop()
        if self._session_watched:
            messages.watch_session(self._session_watched, on=False)
            self._session_watched = 0
            messages.unwatch_display(self._display_watch)
            self._display_watch = 0
        self.backing.close()
        if self.shadow is not None:
            self.shadow.close()
        super().closeEvent(e)


_FOLLOWED = {
    QEvent.Type.Show,
    QEvent.Type.Hide,
    QEvent.Type.WindowStateChange,
    QEvent.Type.Move,
    QEvent.Type.Resize,
    QEvent.Type.WinIdChange,
    QEvent.Type.DevicePixelRatioChange,
}
