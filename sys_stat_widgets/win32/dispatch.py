"""Just enough of COM automation (``IDispatch``) to talk to classic Outlook through ctypes. No Qt here.

Used in a helper process only, see ``cli_tools/outlook_helper.py``: a mistake or a hanging call can't harm the strip.
"""

import ctypes
import uuid
from ctypes import POINTER, byref, c_int32, c_uint16, c_uint32, c_void_p, wintypes
from datetime import date, datetime, time, timedelta

type Value = bool | int | float | str | datetime | Object | None

_PROPERTY_GET, _METHOD, _PROPERTY_PUT = 2, 1, 4
_NAMED_PUT = -3  # DISPID_PROPERTYPUT
_EMPTY, _NULL, _I2, _I4, _R4, _R8, _DATE, _BSTR, _DISPATCH, _ERROR, _BOOL = 0, 1, 2, 3, 4, 5, 7, 8, 9, 10, 11
_LOCAL_SERVER = 4
_APARTMENT = 2
_EXCEPTION = 0x80020009 - (1 << 32)  # DISP_E_EXCEPTION: the real code is in EXCEPINFO
_DAY_ZERO = datetime(1899, 12, 30)  # noqa: DTZ001 - automation dates are local time


class ComError(OSError):
    """``code`` is the HRESULT as Windows' documentation writes it. Its text never comes from the other program."""

    def __init__(self, code: int, what: str) -> None:
        self.code = code & 0xFFFFFFFF
        super().__init__(f"{what}: 0x{self.code:08X}")


class _Guid(ctypes.Structure):
    _fields_ = (("bytes", ctypes.c_ubyte * 16),)

    @classmethod
    def of(cls, text: str) -> _Guid:
        return cls.from_buffer_copy(uuid.UUID(text).bytes_le)


class _Content(ctypes.Union):
    _fields_ = (
        ("i2", ctypes.c_int16),
        ("i4", c_int32),
        ("r4", ctypes.c_float),
        ("r8", ctypes.c_double),
        ("pointer", c_void_p),
        ("record", c_void_p * 2),  # as large as the largest kind
    )


class _Variant(ctypes.Structure):
    _fields_ = (("kind", c_uint16), ("reserved", c_uint16 * 3), ("content", _Content))


class _Parameters(ctypes.Structure):
    _fields_ = (
        ("arguments", POINTER(_Variant)),
        ("names", POINTER(c_int32)),
        ("argument_count", c_uint32),
        ("name_count", c_uint32),
    )


class _Exception(ctypes.Structure):  # EXCEPINFO
    _fields_ = (
        ("code", c_uint16),
        ("reserved", c_uint16),
        *((name, c_void_p) for name in ("source", "description", "help_file")),
        ("help_context", c_uint32),
        ("private", c_void_p),
        ("fill_in", c_void_p),
        ("result", c_int32),
    )


_IDISPATCH = _Guid.of("00020400-0000-0000-C000-000000000046")
_NOBODY = _Guid()
_ole32, _oleaut32 = ctypes.WinDLL("ole32"), ctypes.WinDLL("oleaut32")
for _dll, _name, _result, *_arguments in (
    (_ole32, "CoInitializeEx", c_int32, c_void_p, c_uint32),
    (_ole32, "CoCreateInstance", c_int32, POINTER(_Guid), c_void_p, c_uint32, POINTER(_Guid), POINTER(c_void_p)),
    (_ole32, "CLSIDFromProgID", c_int32, wintypes.LPCWSTR, POINTER(_Guid)),
    (_oleaut32, "GetActiveObject", c_int32, POINTER(_Guid), c_void_p, POINTER(c_void_p)),
    (_oleaut32, "SysAllocStringLen", c_void_p, wintypes.LPCWSTR, c_uint32),
    (_oleaut32, "SysStringLen", c_uint32, c_void_p),
    (_oleaut32, "SysFreeString", None, c_void_p),
    (_oleaut32, "VariantClear", c_int32, POINTER(_Variant)),
):
    _function = getattr(_dll, _name)
    _function.restype, _function.argtypes = _result, _arguments


def initialize() -> None:
    """Once per thread, before anything else here."""
    code = _ole32.CoInitializeEx(None, _APARTMENT)
    if code < 0:
        raise ComError(code, "CoInitializeEx")


def running(program: str) -> Object:
    """The program's object if it runs and lets itself be found. Never starts it."""
    unknown = c_void_p()
    _check(_oleaut32.GetActiveObject(byref(_class_id(program)), None, byref(unknown)), "GetActiveObject")
    try:
        found = c_void_p()
        query = _method(unknown, 0, c_int32, POINTER(_Guid), POINTER(c_void_p))
        _check(query(unknown, byref(_IDISPATCH), byref(found)), "QueryInterface")
        return Object(found.value)
    finally:
        _method(unknown, 2, c_uint32)(unknown)


def start(program: str, where: int = _LOCAL_SERVER) -> Object:
    """The program's object, after starting the program if it does not run."""
    found = c_void_p()
    code = _ole32.CoCreateInstance(byref(_class_id(program)), None, where, byref(_IDISPATCH), byref(found))
    _check(code, "CoCreateInstance")
    return Object(found.value)


class Object:
    """An automation object. Released when Python lets go of it."""

    def __init__(self, pointer: int) -> None:
        self._pointer = c_void_p(pointer)
        self._ids: dict[str, int] = {}

    def __del__(self) -> None:
        if self._pointer:
            _method(self._pointer, 2, c_uint32)(self._pointer)
            self._pointer = c_void_p()

    def same_kind(self, other: Object) -> Object:
        """Take over what was looked up for another object of the same class, which saves a call for each name."""
        self._ids = other._ids
        return self

    def get(self, name: str, *arguments: Value | date) -> Value:
        return self._invoke(name, _PROPERTY_GET, arguments)

    def call(self, name: str, *arguments: Value | date) -> Value:
        return self._invoke(name, _METHOD | _PROPERTY_GET, arguments)

    def put(self, name: str, value: Value | date) -> None:
        self._invoke(name, _PROPERTY_PUT, (value,))

    def _id(self, name: str) -> int:
        if name not in self._ids:
            names, found = (wintypes.LPCWSTR * 1)(name), c_int32()
            look_up = _method(
                self._pointer,
                5,
                *(c_int32, POINTER(_Guid), POINTER(wintypes.LPCWSTR), c_uint32, c_uint32, POINTER(c_int32)),
            )
            _check(look_up(self._pointer, byref(_NOBODY), names, 1, 0, byref(found)), name)
            self._ids[name] = found.value
        return self._ids[name]

    def _invoke(self, name: str, how: int, arguments: tuple[Value | date, ...]) -> Value:
        number = self._id(name)
        variants = (_Variant * max(len(arguments), 1))()
        result, problem = _Variant(), _Exception()
        named = c_int32(_NAMED_PUT)
        put = how == _PROPERTY_PUT
        invoke = _method(
            self._pointer,
            6,
            *(c_int32, c_int32, POINTER(_Guid), c_uint32, c_uint16, POINTER(_Parameters)),
            *(POINTER(_Variant), POINTER(_Exception), POINTER(c_uint32)),
        )
        try:
            for variant, argument in zip(variants, reversed(arguments), strict=False):  # the last one comes first
                _fill(variant, argument)
            parameters = _Parameters(variants, ctypes.pointer(named) if put else None, len(arguments), int(put))
            wrong = c_uint32()
            code = invoke(
                self._pointer,
                *(number, byref(_NOBODY), 0, how, byref(parameters)),
                *(None if put else byref(result), byref(problem), byref(wrong)),
            )
            if code == _EXCEPTION:
                for text in (problem.source, problem.description, problem.help_file):
                    _oleaut32.SysFreeString(text)
                code = problem.result or code
            _check(code, name)
            return _read(result)
        finally:
            for variant in variants:
                _oleaut32.VariantClear(byref(variant))
            _oleaut32.VariantClear(byref(result))


def _method(pointer: c_void_p, slot: int, result: type | None, *arguments: type):
    table = ctypes.cast(pointer, POINTER(POINTER(c_void_p))).contents
    return ctypes.WINFUNCTYPE(result, c_void_p, *arguments)(table[slot])


def _check(code: int, what: str) -> None:
    if code < 0:
        raise ComError(code, what)


def _class_id(program: str) -> _Guid:
    found = _Guid()
    _check(_ole32.CLSIDFromProgID(program, byref(found)), "CLSIDFromProgID")
    return found


def _fill(variant: _Variant, value: Value | date) -> None:
    match value:
        case bool():  # before int, which it is as well
            variant.kind, variant.content.i2 = _BOOL, -1 if value else 0
        case int():
            variant.kind, variant.content.i4 = _I4, value
        case str():
            # Length in UTF-16 units, as an emoji takes two.
            text = _oleaut32.SysAllocStringLen(value, len(value.encode("utf-16-le")) // 2)
            variant.kind, variant.content.pointer = _BSTR, text
        case date():
            moment = value if isinstance(value, datetime) else datetime.combine(value, time())
            variant.kind, variant.content.r8 = _DATE, (moment - _DAY_ZERO) / timedelta(days=1)
        case _:
            raise TypeError(type(value))


def _read(variant: _Variant) -> Value:
    content = variant.content
    match variant.kind:
        case 0 | 1:
            return None
        case 2:
            return content.i2
        case 3 | 10:
            return content.i4
        case 4:
            return content.r4
        case 5:
            return content.r8
        case 7:
            # Whole seconds: a fraction of a day can't hold most times exactly.
            return _DAY_ZERO + timedelta(seconds=round(content.r8 * 86_400))
        case 8:
            if not content.pointer:
                return ""
            size = _oleaut32.SysStringLen(content.pointer) * 2
            return ctypes.string_at(content.pointer, size).decode("utf-16-le", "replace")
        case 11:
            return content.i2 != 0
        case 9:
            if not content.pointer:
                return None
            variant.kind = _EMPTY  # the reference is passed on, not given back
            return Object(content.pointer)
    raise TypeError(f"variant of kind {variant.kind}")
