"""Blurred glass panes behind another window, drawn by Windows.UI.Composition through ctypes. No Qt here.

A separate window that never takes the focus or a click sits directly beneath the content window. It holds one blurred
visual per pane, each cut to a rounded rectangle with smooth edges, so one window serves any set of panes. The content
window paints the tint, the light edge and the gadgets itself; without glass its tint remains, which is the fallback.

All numbers are physical pixels. Use every ``Glass`` from the thread that made it, and pump messages there (Qt does).
Failures are logged and reported as ``False``, never raised. Interface ids and method slots were taken from the Windows
SDK 10.0.26100 headers (winrt/windows.ui.composition.h and neighbours).
"""

import ctypes
import logging
import sys
import uuid
from ctypes import POINTER, byref, c_float, c_int32, c_uint32, c_void_p, wintypes
from typing import TYPE_CHECKING, NamedTuple

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Sequence

log = logging.getLogger(__name__)

FIRST_BUILD = 22000  # Windows 11: the first with DWMWA_USE_HOSTBACKDROPBRUSH

HWND_TOPMOST = -1
HWND_NOTOPMOST = -2


class Shape(NamedTuple):
    """A rounded rectangle relative to the window. A circle has a radius of half its size."""

    x: float
    y: float
    width: float
    height: float
    radius: float = 0


class Glass:
    """One window of glass panes. ``create`` returns False where it is unavailable; the rest is then harmless."""

    def __init__(self) -> None:
        self.hwnd = 0
        self._target: _Com | None = None
        self._children: _Com | None = None
        self._brush: _Com | None = None
        self._panes: list[_Pane] = []
        self._nudged = False

    def create(self, saturation: float = 1.5) -> bool:
        """Make the hidden window. Call ``set_shapes``, ``move``, ``place_below`` and ``show`` next."""
        if self.hwnd:
            return True
        if not available():
            return False
        self._nudged = False  # a new window is at full opacity
        try:
            shared = _shared()
            self.hwnd = _create_window()
            self._target = shared.desktop.out(3, (wintypes.HWND, wintypes.BOOL), self.hwnd, False)
            with shared.compositor.out(9) as container, container.query(_IVISUAL) as root:
                self._children = container.out(6)
                with self._target.query(_ICOMPOSITION_TARGET) as target:
                    target.call(7, (c_void_p,), root.pointer)
            self._brush = _backdrop_brush(shared, saturation)
        except (OSError, AttributeError) as e:
            log.warning("Glass is not available (%s)", e)
            self.close()
            return False
        return True

    def set_shapes(self, shapes: Iterable[Shape]) -> bool:
        """Replace the panes. Positions are relative to the window's corner."""
        if not self.hwnd or self._children is None or self._brush is None:
            return False
        wanted = [s for s in shapes if s.width > 0 and s.height > 0]
        try:
            while len(self._panes) > len(wanted):
                pane = self._panes.pop()
                try:
                    self._children.call(11, (c_void_p,), pane.visual.pointer)
                finally:
                    pane.release()
            while len(self._panes) < len(wanted):
                pane = _Pane(_shared(), self._brush)
                try:
                    self._children.call(9, (c_void_p,), pane.visual.pointer)
                except OSError:
                    pane.release()
                    raise
                self._panes.append(pane)
            for pane, shape in zip(self._panes, wanted, strict=True):
                pane.place(shape)
        except OSError as e:
            log.warning("The glass panes could not be changed (%s)", e)
            return False
        return True

    def move(self, x: int, y: int, width: int, height: int) -> bool:
        """Place the window. While dragging, use ``move_together`` instead."""
        flags = _SWP_NOZORDER | _SWP_NOACTIVATE
        return bool(self.hwnd) and _checked(_user32().SetWindowPos(self.hwnd, None, x, y, width, height, flags), "move")

    def place_below(self, content: int) -> bool:
        """Go directly beneath the window ``content``, in its band (on top, normal or at the bottom).

        Call it after every change of the content window's place in the stack.
        """
        if not self.hwnd:
            return False
        user32 = _user32()
        flags = _SWP_NOMOVE | _SWP_NOSIZE | _SWP_NOACTIVATE | _SWP_NOOWNERZORDER
        # Windows does not take a window out of the topmost band by placing it behind a normal one.
        topmost = _is_topmost(user32, content)
        if topmost != _is_topmost(user32, self.hwnd):
            band = HWND_TOPMOST if topmost else HWND_NOTOPMOST
            user32.SetWindowPos(self.hwnd, band, 0, 0, 0, 0, flags)
        return _checked(user32.SetWindowPos(self.hwnd, content, 0, 0, 0, 0, flags), "stack")

    def is_below(self, content: int) -> bool:
        """Whether it is directly beneath the window ``content`` now."""
        return bool(self.hwnd) and _user32().GetWindow(content, _GW_HWNDNEXT) == self.hwnd

    def show(self) -> bool:
        if not self.hwnd:
            return False
        _user32().ShowWindow(self.hwnd, _SW_SHOWNOACTIVATE)
        return True

    def hide(self) -> bool:
        if not self.hwnd:
            return False
        _user32().ShowWindow(self.hwnd, _SW_HIDE)
        return True

    def refresh(self) -> bool:
        """Have Windows take a new look at what is behind.

        Windows keeps the blurred picture until something it considers a change, and misses some, such as a window that
        slid away. A change of the window's opacity by 1/255, which nobody sees, makes it look again.
        """
        if not self.hwnd:
            return False
        self._nudged = not self._nudged
        alpha = 254 if self._nudged else 255
        return _checked(_user32().SetLayeredWindowAttributes(self.hwnd, 0, alpha, _LWA_ALPHA), "refresh")

    def close(self) -> None:
        for pane in self._panes:
            pane.release()
        self._panes.clear()
        for thing in (self._brush, self._children, self._target):
            if thing is not None:
                thing.release()
        self._brush = self._children = self._target = None
        if self.hwnd:
            _user32().DestroyWindow(self.hwnd)
            self.hwnd = 0


def available() -> bool:
    """Whether this PC can and may show glass now: Windows 11, and transparency effects not turned off."""
    if sys.platform != "win32" or sys.getwindowsversion().build < FIRST_BUILD:
        return False
    try:
        return effects_enabled()
    except (OSError, AttributeError) as e:
        log.warning("Could not ask whether transparency effects are on (%s)", e)
        return False


def effects_enabled() -> bool:
    """Windows' own answer: False when transparency effects are off, whatever turned them off."""
    _initialize_com()
    with _activate("Windows.UI.ViewManagement.UISettings", _IUISETTINGS4) as settings:
        value = ctypes.c_ubyte()
        settings.call(6, (POINTER(ctypes.c_ubyte),), byref(value))
        return bool(value.value)


class _HighContrast(ctypes.Structure):
    _fields_ = (("cbSize", wintypes.UINT), ("dwFlags", wintypes.DWORD), ("lpszDefaultScheme", wintypes.LPWSTR))


def high_contrast() -> bool:
    """Whether the user has turned on one of Windows' contrast themes."""
    state = _HighContrast(cbSize=ctypes.sizeof(_HighContrast))
    try:
        ask = ctypes.WinDLL("user32", use_last_error=True).SystemParametersInfoW
    except (OSError, AttributeError) as e:
        log.warning("Could not ask whether high contrast is on (%s)", e)
        return False
    ask.argtypes = (wintypes.UINT, wintypes.UINT, c_void_p, wintypes.UINT)
    ask.restype = wintypes.BOOL
    return bool(ask(_SPI_GET_HIGH_CONTRAST, state.cbSize, byref(state), 0)) and bool(state.dwFlags & _HIGH_CONTRAST_ON)


_SPI_GET_HIGH_CONTRAST, _HIGH_CONTRAST_ON = 0x42, 0x1


class SystemColors(NamedTuple):
    """Red, green and blue of each, as a contrast theme sets them."""

    window: tuple[int, int, int]
    text: tuple[int, int, int]
    chosen: tuple[int, int, int]
    on_chosen: tuple[int, int, int]


def system_colors() -> SystemColors:
    """Asked of Windows itself, as Qt's palette follows a moment later."""
    ask = ctypes.WinDLL("user32").GetSysColor
    ask.argtypes, ask.restype = (ctypes.c_int,), wintypes.DWORD
    found = (ask(n) for n in (5, 8, 13, 14))  # COLOR_WINDOW, _WINDOWTEXT, _HIGHLIGHT, _HIGHLIGHTTEXT
    return SystemColors(*((c & 0xFF, c >> 8 & 0xFF, c >> 16 & 0xFF) for c in found))


def window_rect(hwnd: int) -> tuple[int, int, int, int] | None:
    """Position and size of any window."""
    r = wintypes.RECT()
    if not hwnd or not _user32().GetWindowRect(hwnd, byref(r)):
        return None
    return r.left, r.top, r.right - r.left, r.bottom - r.top


def move_together(places: Sequence[tuple[int, int, int, int, int]]) -> bool:
    """Move several windows in one step: (window, x, y, width, height) each."""
    user32 = _user32()
    batch = user32.BeginDeferWindowPos(len(places))
    for hwnd, x, y, width, height in places:
        if not batch:
            break
        batch = user32.DeferWindowPos(batch, hwnd, None, x, y, width, height, _SWP_NOZORDER | _SWP_NOACTIVATE)
    return bool(batch) and _checked(user32.EndDeferWindowPos(batch), "move together")


# --- Panes -----------------------------------------------------------------------------------------------------------


class _Pane:
    """A blurred visual with a rounded clip."""

    def __init__(self, shared: _Shared, brush: _Com) -> None:
        self._owned: list[_Com] = []
        try:
            self._make(shared, brush)
        except OSError:
            self.release()
            raise

    def _make(self, shared: _Shared, brush: _Com) -> None:
        with shared.compositor.out(22) as sprite:
            sprite.call(7, (c_void_p,), brush.pointer)
            self.visual = sprite.query(_IVISUAL)
        self._owned.append(self.visual)
        self._geometry = shared.compositor5.out(20)
        self._owned.append(self._geometry)
        with (
            self._geometry.query(_ICOMPOSITION_GEOMETRY) as geometry,
            shared.compositor6.out(7, (c_void_p,), geometry.pointer) as rounded,
            rounded.query(_ICOMPOSITION_CLIP) as clip,
        ):
            self.visual.call(15, (c_void_p,), clip.pointer)
        self.visual.call(11, (c_int32,), _BORDER_MODE_SOFT)

    def place(self, s: Shape) -> None:
        radius = min(s.radius, s.width / 2, s.height / 2)
        self.visual.call(21, (_Vector3,), _Vector3(s.x, s.y, 0))
        self.visual.call(36, (_Vector2,), _Vector2(s.width, s.height))
        self._geometry.call(7, (_Vector2,), _Vector2(radius, radius))
        self._geometry.call(11, (_Vector2,), _Vector2(s.width, s.height))

    def release(self) -> None:
        while self._owned:
            self._owned.pop().release()


def _backdrop_brush(shared: _Shared, saturation: float) -> _Com:
    """What is behind the window, blurred by Windows, with stronger colours if that works."""
    backdrop = shared.compositor3.out(6)
    if saturation == 1:
        return backdrop
    with backdrop:
        try:
            return _saturated(shared, backdrop, saturation)
        except OSError as e:
            log.warning("Glass without stronger colours (%s)", e)
            return backdrop.query(_ICOMPOSITION_BRUSH)


def _saturated(shared: _Shared, backdrop: _Com, saturation: float) -> _Com:
    if saturation not in shared.effects:
        effect = _SaturationEffect("backdrop", saturation)
        shared.effects[saturation] = effect, shared.compositor.out(11, (c_void_p,), effect.pointer)
    _, factory = shared.effects[saturation]
    with (
        factory.out(6) as brush,
        backdrop.query(_ICOMPOSITION_BRUSH) as source,
        _String("backdrop") as name,
    ):
        brush.call(7, (c_void_p, c_void_p), name, source.pointer)
        return brush.query(_ICOMPOSITION_BRUSH)


# --- Shared by all glass windows -------------------------------------------------------------------------------------


class _Shared:
    """The compositor and the queue it needs, made once and kept until the process ends."""

    def __init__(self) -> None:
        _initialize_com()
        self.queue = _dispatcher_queue()
        self.compositor = _activate("Windows.UI.Composition.Compositor", _ICOMPOSITOR)
        self.compositor3 = self.compositor.query(_ICOMPOSITOR3)
        self.compositor5 = self.compositor.query(_ICOMPOSITOR5)
        self.compositor6 = self.compositor.query(_ICOMPOSITOR6)
        self.desktop = self.compositor.query(_ICOMPOSITOR_DESKTOP_INTEROP)
        # Compiled effects by saturation, with their descriptions, which Windows may still call.
        self.effects: dict[float, tuple[_SaturationEffect, _Com]] = {}


_shared_now: _Shared | None = None


def _shared() -> _Shared:
    global _shared_now
    if _shared_now is None:
        _shared_now = _Shared()
    return _shared_now


def _dispatcher_queue() -> _Com | None:
    """Give this thread the message queue a compositor needs, unless it has one already."""
    with _factory("Windows.System.DispatcherQueue", _IDISPATCHER_QUEUE_STATICS) as statics:
        existing = c_void_p()
        statics.call(6, (POINTER(c_void_p),), byref(existing))
    if existing.value:
        return _Com(existing.value)
    create = ctypes.WinDLL("CoreMessaging").CreateDispatcherQueueController
    create.argtypes = (_DispatcherQueueOptions, POINTER(c_void_p))
    create.restype = c_int32
    controller = c_void_p()
    options = _DispatcherQueueOptions(ctypes.sizeof(_DispatcherQueueOptions), _DQTYPE_THREAD_CURRENT, _DQTAT_COM_NONE)
    _check(create(options, byref(controller)), "CreateDispatcherQueueController")
    return _Com(controller.value)


# --- Window ----------------------------------------------------------------------------------------------------------

_CLASS_NAME = "sys-stat-widgets-glass"
_WS_POPUP = 0x80000000
_WS_EX_TRANSPARENT = 0x00000020
_WS_EX_TOPMOST = 0x00000008
_WS_EX_TOOLWINDOW = 0x00000080
_WS_EX_LAYERED = 0x00080000
_WS_EX_NOREDIRECTIONBITMAP = 0x00200000
_WS_EX_NOACTIVATE = 0x08000000
_GWL_EXSTYLE = -20
_GW_HWNDNEXT = 2
_SW_HIDE = 0
_SW_SHOWNOACTIVATE = 4
_SWP_NOSIZE = 0x0001
_SWP_NOMOVE = 0x0002
_SWP_NOZORDER = 0x0004
_SWP_NOACTIVATE = 0x0010
_SWP_NOOWNERZORDER = 0x0200
_LWA_ALPHA = 2
_DWMWA_USE_HOSTBACKDROPBRUSH = 17
_ERROR_CLASS_ALREADY_EXISTS = 1410


class _WindowClass(ctypes.Structure):
    _fields_ = (
        ("style", wintypes.UINT),
        ("lpfnWndProc", c_void_p),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wintypes.HINSTANCE),
        ("hIcon", wintypes.HANDLE),
        ("hCursor", wintypes.HANDLE),
        ("hbrBackground", wintypes.HANDLE),
        ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR),
    )


def _user32() -> ctypes.WinDLL:
    global _user32_now
    if _user32_now is None:
        dll = ctypes.WinDLL("user32", use_last_error=True)
        dll.RegisterClassW.argtypes = (POINTER(_WindowClass),)
        dll.RegisterClassW.restype = wintypes.ATOM
        dll.CreateWindowExW.argtypes = (
            *(wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD),
            *(ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int),
            *(wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID),
        )
        dll.CreateWindowExW.restype = wintypes.HWND
        dll.DestroyWindow.argtypes = (wintypes.HWND,)
        dll.DestroyWindow.restype = wintypes.BOOL
        dll.ShowWindow.argtypes = (wintypes.HWND, ctypes.c_int)
        dll.ShowWindow.restype = wintypes.BOOL
        numbers = (ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT)
        dll.SetWindowPos.argtypes = (wintypes.HWND, wintypes.HWND, *numbers)
        dll.SetWindowPos.restype = wintypes.BOOL
        dll.BeginDeferWindowPos.argtypes = (ctypes.c_int,)
        dll.BeginDeferWindowPos.restype = wintypes.HANDLE
        dll.DeferWindowPos.argtypes = (wintypes.HANDLE, wintypes.HWND, wintypes.HWND, *numbers)
        dll.DeferWindowPos.restype = wintypes.HANDLE
        dll.EndDeferWindowPos.argtypes = (wintypes.HANDLE,)
        dll.EndDeferWindowPos.restype = wintypes.BOOL
        dll.SetLayeredWindowAttributes.argtypes = (wintypes.HWND, wintypes.COLORREF, wintypes.BYTE, wintypes.DWORD)
        dll.SetLayeredWindowAttributes.restype = wintypes.BOOL
        dll.GetWindow.argtypes = (wintypes.HWND, wintypes.UINT)
        dll.GetWindow.restype = wintypes.HWND
        dll.GetWindowRect.argtypes = (wintypes.HWND, POINTER(wintypes.RECT))
        dll.GetWindowRect.restype = wintypes.BOOL
        dll.GetWindowLongW.argtypes = (wintypes.HWND, ctypes.c_int)
        dll.GetWindowLongW.restype = ctypes.c_long
        _user32_now = dll
    return _user32_now


_user32_now: ctypes.WinDLL | None = None


def _create_window() -> int:
    user32 = _user32()
    get_module = ctypes.WinDLL("kernel32").GetModuleHandleW
    get_module.argtypes = (wintypes.LPCWSTR,)
    get_module.restype = wintypes.HMODULE
    module = get_module(None)
    # Windows' own default procedure is enough, so no Python runs when messages arrive.
    window_class = _WindowClass(lpfnWndProc=ctypes.cast(user32.DefWindowProcW, c_void_p), hInstance=module)
    window_class.lpszClassName = _CLASS_NAME
    if not user32.RegisterClassW(window_class) and ctypes.get_last_error() != _ERROR_CLASS_ALREADY_EXISTS:
        raise ctypes.WinError(ctypes.get_last_error())
    # Layered together with transparent is what lets clicks reach other programs.
    style = _WS_EX_NOREDIRECTIONBITMAP | _WS_EX_LAYERED | _WS_EX_TRANSPARENT | _WS_EX_NOACTIVATE | _WS_EX_TOOLWINDOW
    hwnd = user32.CreateWindowExW(style, _CLASS_NAME, "", _WS_POPUP, 0, 0, 1, 1, None, None, module, None)
    if not hwnd:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        set_attribute = ctypes.WinDLL("dwmapi").DwmSetWindowAttribute
        set_attribute.argtypes = (wintypes.HWND, wintypes.DWORD, c_void_p, wintypes.DWORD)
        set_attribute.restype = c_int32
        on = wintypes.BOOL(True)
        _check(set_attribute(hwnd, _DWMWA_USE_HOSTBACKDROPBRUSH, byref(on), ctypes.sizeof(on)), "host backdrop")
    except OSError, AttributeError:
        user32.DestroyWindow(hwnd)
        raise
    return hwnd


def _is_topmost(user32: ctypes.WinDLL, hwnd: int) -> bool:
    return bool(user32.GetWindowLongW(hwnd, _GWL_EXSTYLE) & _WS_EX_TOPMOST)


def _checked(done: int, what: str) -> bool:
    if not done:
        log.warning("Glass: %s failed (%s)", what, ctypes.WinError(ctypes.get_last_error()))
    return bool(done)


# --- COM -------------------------------------------------------------------------------------------------------------


class _Guid(ctypes.Structure):
    _fields_ = (("data", ctypes.c_ubyte * 16),)

    def __init__(self, text: str) -> None:
        super().__init__((ctypes.c_ubyte * 16)(*uuid.UUID(text).bytes_le))


class _Vector2(ctypes.Structure):
    _fields_ = (("x", c_float), ("y", c_float))


class _Vector3(ctypes.Structure):
    _fields_ = (("x", c_float), ("y", c_float), ("z", c_float))


class _DispatcherQueueOptions(ctypes.Structure):
    _fields_ = (("dwSize", wintypes.DWORD), ("threadType", ctypes.c_int), ("apartmentType", ctypes.c_int))


_DQTYPE_THREAD_CURRENT = 2
_DQTAT_COM_NONE = 0
_BORDER_MODE_SOFT = 1  # CompositionBorderMode: smooth edges
_RO_INIT_SINGLETHREADED = 0
_RPC_E_CHANGED_MODE = 0x80010106 - (1 << 32)
_E_NOINTERFACE = 0x80004002 - (1 << 32)
_E_INVALIDARG = 0x80070057 - (1 << 32)
_E_NOTIMPL = 0x80004001 - (1 << 32)

_IUNKNOWN = _Guid("00000000-0000-0000-c000-000000000046")
_IINSPECTABLE = _Guid("af86e2e0-b12d-4c6a-9c5a-d7aa65101e90")
_ICOMPOSITOR = _Guid("b403ca50-7f8c-4e83-985f-cc45060036d8")
_ICOMPOSITOR3 = _Guid("c9dd8ef0-6eb1-4e3c-a658-675d9c64d4ab")
_ICOMPOSITOR5 = _Guid("48ea31ad-7fcd-4076-a79c-90cc4b852c9b")
_ICOMPOSITOR6 = _Guid("7a38b2bd-cec8-4eeb-830f-d8d07aedebc3")
_ICOMPOSITOR_DESKTOP_INTEROP = _Guid("29e691fa-4567-4dca-b319-d0f207eb6807")
_ICOMPOSITION_TARGET = _Guid("a1bea8ba-d726-4663-8129-6b5e7927ffa6")
_ICOMPOSITION_GEOMETRY = _Guid("e985217c-6a17-4207-abd8-5fd3dd612a9d")
_ICOMPOSITION_CLIP = _Guid("1ccd2a52-cfc7-4ace-9983-146bb8eb6a3c")
_ICOMPOSITION_BRUSH = _Guid("ab0d7608-30c0-40e9-b568-b60a6bd1fb46")
_IVISUAL = _Guid("117e202d-a859-4c89-873b-c2aa566788e3")
_IDISPATCHER_QUEUE_STATICS = _Guid("a96d83d7-9371-4517-9245-d0824ac12c74")
_IUISETTINGS4 = _Guid("52bb3002-919b-4d6b-9b78-8dd66ff4b93b")
_IPROPERTY_VALUE_STATICS = _Guid("629bdbc8-d932-4ff4-96b9-8d96c5c1e858")
_IEFFECT_SOURCE_PARAMETER_FACTORY = _Guid("b3d9f276-aba3-4724-acf3-d0397464db1c")
_IGRAPHICS_EFFECT = _Guid("cb51c0ce-8fe6-4636-b202-861faa07d8f3")
_IGRAPHICS_EFFECT_SOURCE = _Guid("2d8f9ddc-4339-4eb9-9216-f9deb75658a2")
_IGRAPHICS_EFFECT_D2D1_INTEROP = _Guid("2fc57384-a068-44d7-a331-30982fcf7177")
_CLSID_D2D1_SATURATION = _Guid("5cb2d9cf-327d-459f-a0ce-40c0b2086bf7")


class _Com:
    """One reference to a COM object, given back by ``release`` or at the end of a ``with``."""

    def __init__(self, pointer: int | None) -> None:
        if not pointer:
            raise OSError("Windows returned no object")
        self.pointer: int = pointer

    def __enter__(self) -> _Com:
        return self

    def __exit__(self, *_: object) -> None:
        self.release()

    def call(self, slot: int, types: tuple[type, ...] = (), *arguments: object) -> None:
        """Call the method in ``slot`` of this interface's method table."""
        table = ctypes.cast(self.pointer, POINTER(POINTER(c_void_p))).contents
        method = ctypes.WINFUNCTYPE(c_int32, c_void_p, *types)(table[slot])
        _check(method(self.pointer, *arguments), f"method {slot}")

    def out(self, slot: int, types: tuple[type, ...] = (), *arguments: object) -> _Com:
        """Call a method whose last parameter returns an object."""
        result = c_void_p()
        self.call(slot, (*types, POINTER(c_void_p)), *arguments, byref(result))
        return _Com(result.value)

    def query(self, interface: _Guid) -> _Com:
        return self.out(0, (POINTER(_Guid),), byref(interface))

    def add_reference(self) -> int:
        self._count(1)
        return self.pointer

    def release(self) -> None:
        if self.pointer:
            self._count(2)
            self.pointer = 0

    def _count(self, slot: int) -> None:
        table = ctypes.cast(self.pointer, POINTER(POINTER(c_void_p))).contents
        ctypes.WINFUNCTYPE(c_uint32, c_void_p)(table[slot])(self.pointer)


class _String:
    """A Windows Runtime string for the length of a ``with``."""

    def __init__(self, text: str) -> None:
        self._text = text
        self._handle = c_void_p()

    def __enter__(self) -> c_void_p:
        create = _combase().WindowsCreateString
        _check(create(self._text, len(self._text), byref(self._handle)), "WindowsCreateString")
        return self._handle

    def __exit__(self, *_: object) -> None:
        _combase().WindowsDeleteString(self._handle)


def _combase() -> ctypes.WinDLL:
    global _combase_now
    if _combase_now is None:
        dll = ctypes.WinDLL("combase")
        dll.RoInitialize.argtypes = (ctypes.c_int,)
        dll.RoInitialize.restype = c_int32
        dll.RoActivateInstance.argtypes = (c_void_p, POINTER(c_void_p))
        dll.RoActivateInstance.restype = c_int32
        dll.RoGetActivationFactory.argtypes = (c_void_p, POINTER(_Guid), POINTER(c_void_p))
        dll.RoGetActivationFactory.restype = c_int32
        dll.WindowsCreateString.argtypes = (wintypes.LPCWSTR, c_uint32, POINTER(c_void_p))
        dll.WindowsCreateString.restype = c_int32
        dll.WindowsDeleteString.argtypes = (c_void_p,)
        dll.WindowsDeleteString.restype = c_int32
        _combase_now = dll
    return _combase_now


_combase_now: ctypes.WinDLL | None = None
_com_ready = False


def _initialize_com() -> None:
    """Join the thread to COM. Qt has already done so on its main thread, which is fine."""
    global _com_ready
    if not _com_ready:
        result = _combase().RoInitialize(_RO_INIT_SINGLETHREADED)
        if result != _RPC_E_CHANGED_MODE:
            _check(result, "RoInitialize")
        _com_ready = True


def _activate(name: str, interface: _Guid) -> _Com:
    instance = c_void_p()
    with _String(name) as class_name:
        _check(_combase().RoActivateInstance(class_name, byref(instance)), name)
    with _Com(instance.value) as made:
        return made.query(interface)


def _factory(name: str, interface: _Guid) -> _Com:
    factory = c_void_p()
    with _String(name) as class_name:
        _check(_combase().RoGetActivationFactory(class_name, byref(interface), byref(factory)), name)
    return _Com(factory.value)


def _check(result: int, what: str) -> None:
    if result < 0:
        raise OSError(f"{what}: 0x{result & 0xFFFFFFFF:08X}")


class _SaturationEffect:
    """The description of a colour-saturation effect that a compositor reads: a COM object written in Python.

    It has two method tables, IGraphicsEffect (also serving IGraphicsEffectSource, which has no methods of its own) and
    IGraphicsEffectD2D1Interop. Reference counts are not kept: the object must be kept alive by its maker.
    """

    def __init__(self, source_name: str, saturation: float) -> None:
        with (
            _factory("Windows.UI.Composition.CompositionEffectSourceParameter", _IEFFECT_SOURCE_PARAMETER_FACTORY) as f,
            _String(source_name) as name,
            f.out(6, (c_void_p,), name) as parameter,
        ):
            self._source = parameter.query(_IGRAPHICS_EFFECT_SOURCE)
        with _factory("Windows.Foundation.PropertyValue", _IPROPERTY_VALUE_STATICS) as f:
            self._value = f.out(14, (c_float,), saturation)
        p, u32, address = c_void_p, POINTER(c_uint32), POINTER(c_void_p)
        unknown: list[tuple[Callable[..., int], type, tuple[type, ...]]] = [
            (self._query, c_int32, (POINTER(_Guid), address)),
            (self._one, c_uint32, ()),
            (self._one, c_uint32, ()),
        ]
        inspectable = [
            (self._no_ids, c_int32, (u32, address)),
            (self._empty, c_int32, (address,)),  # GetRuntimeClassName
            (self._zero, c_int32, (u32,)),  # GetTrustLevel: base trust
        ]
        effect = [
            (self._empty, c_int32, (address,)),  # get_Name
            (self._ignore, c_int32, (p,)),  # put_Name
        ]
        interop = [
            (self._effect_id, c_int32, (POINTER(_Guid),)),
            (self._no_mapping, c_int32, (p, u32, u32)),
            (self._count_one, c_int32, (u32,)),  # GetPropertyCount
            (self._property, c_int32, (c_uint32, address)),
            (self._input, c_int32, (c_uint32, address)),
            (self._count_one, c_int32, (u32,)),  # GetSourceCount
        ]
        self._functions: list[object] = []
        self._tables = (self._table(unknown + inspectable + effect), self._table(unknown + interop))
        self._objects = (c_void_p * 2)(*(ctypes.addressof(table) for table in self._tables))
        self.pointer = ctypes.addressof(self._objects)
        self._interop = self.pointer + ctypes.sizeof(c_void_p)

    def _table(self, methods: list[tuple[Callable[..., int], type, tuple[type, ...]]]) -> ctypes.Array:
        functions = [ctypes.WINFUNCTYPE(result, c_void_p, *types)(method) for method, result, types in methods]
        self._functions += functions
        return (c_void_p * len(functions))(*(ctypes.cast(f, c_void_p).value for f in functions))

    def _query(self, _this, interface, result) -> int:
        wanted = bytes(interface.contents.data)
        if wanted == bytes(_IGRAPHICS_EFFECT_D2D1_INTEROP.data):
            result[0] = self._interop
        elif wanted in (bytes(i.data) for i in (_IUNKNOWN, _IINSPECTABLE, _IGRAPHICS_EFFECT, _IGRAPHICS_EFFECT_SOURCE)):
            result[0] = self.pointer
        else:
            result[0] = None
            return _E_NOINTERFACE
        return 0

    def _one(self, _this) -> int:
        return 1

    def _no_ids(self, _this, count, ids) -> int:
        count[0] = 0
        ids[0] = None
        return 0

    def _empty(self, _this, text) -> int:
        text[0] = None  # an empty Windows Runtime string
        return 0

    def _zero(self, _this, value) -> int:
        value[0] = 0
        return 0

    def _ignore(self, _this, _value) -> int:
        return 0

    def _effect_id(self, _this, result) -> int:
        result[0] = _CLSID_D2D1_SATURATION
        return 0

    def _no_mapping(self, _this, _name, _index, _mapping) -> int:
        return _E_NOTIMPL

    def _count_one(self, _this, count) -> int:
        count[0] = 1
        return 0

    def _property(self, _this, index: int, result) -> int:
        return self._give(self._value, index, result)

    def _input(self, _this, index: int, result) -> int:
        return self._give(self._source, index, result)

    @staticmethod
    def _give(thing: _Com, index: int, result) -> int:
        if index:
            result[0] = None
            return _E_INVALIDARG
        result[0] = thing.add_reference()
        return 0
