"""Which calendar a clicked day opens in, and the links to it. No Qt.

Three things can be called Outlook. Classic Outlook (``outlook.exe``) can be told to show a day and to list events. The
new Outlook (``olk.exe``) can do neither for another program, and Microsoft documents no link to a day in it. Outlook on
the web has no documented link to a day either; the one used here is what its own address bar shows.
"""

import contextlib
import ctypes
import winreg
from ctypes import wintypes
from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING

from sys_stat_widgets.config import CalendarApp

if TYPE_CHECKING:
    from datetime import date, datetime

    from sys_stat_widgets.google import Calendar

PROGRAM = "Outlook.Application"  # classic Outlook, to other programs
_GOOGLE = "https://calendar.google.com/calendar/r"
_OUTLOOK_WEB = "https://outlook.office.com/calendar/view"  # sends personal accounts on to outlook.live.com

_MAIL_CHOICE = r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\mailto\UserChoice"
_PACKAGES = r"Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel\Repository\Packages"
_NEW_OUTLOOK = "microsoft.outlookforwindows_"
_NEW_OUTLOOK_MAIL = "AppXbx2ce4vcxjdhff3d1ms66qqzk12zn827"  # what it registers for mailto, seen in version 1.2026.1103
_ASSOCSTR_PROGID = 20


class Opens(StrEnum):
    """Where a day really opens."""

    GOOGLE = "google"
    CLASSIC_OUTLOOK = "classic outlook"
    OUTLOOK_WEB = "outlook web"


class MailApp(StrEnum):
    CLASSIC_OUTLOOK = "classic outlook"
    NEW_OUTLOOK = "new outlook"
    OTHER = "other"


@dataclass(frozen=True, slots=True)
class Outlooks:
    """What there is of Outlook on this PC."""

    classic: bool = False  # installed
    new: bool = False
    mail_app: MailApp = MailApp.OTHER


class Link(StrEnum):
    """How far sys-stat-widgets is connected to Google Calendar."""

    NO_CLIENT = "no client"  # the user has not chosen the file from Google yet
    READY = "ready"  # to sign in
    SIGNING_IN = "signing in"
    CONNECTED = "connected"
    EXPIRED = "expired"  # sign in again


@dataclass(frozen=True, slots=True)
class GoogleStatus:
    """The connection to Google, as the settings window shows it."""

    link: Link = Link.NO_CLIENT
    name: str = field(default="", repr=False)  # of the account
    calendars: tuple[Calendar, ...] = field(default=(), repr=False)
    problem: str = ""
    updated: datetime | None = None  # when events were last read


class LinkState(StrEnum):
    """How far sys-stat-widgets is with the link to a published calendar."""

    NONE = "none"
    CHECKING = "checking"
    CONNECTED = "connected"


@dataclass(frozen=True, slots=True)
class LinkStatus:
    """The published calendar, as the settings window shows it. Never holds the link."""

    state: LinkState = LinkState.NONE
    name: str = field(default="", repr=False)  # of the calendar
    problem: str = ""
    updated: datetime | None = None


def opens(setting: CalendarApp, outlooks: Outlooks) -> Opens:
    outlook = Opens.CLASSIC_OUTLOOK if outlooks.classic else Opens.OUTLOOK_WEB
    match setting:
        case CalendarApp.GOOGLE:
            return Opens.GOOGLE
        case CalendarApp.OUTLOOK:
            return outlook
        case CalendarApp.OUTLOOK_WEB:
            return Opens.OUTLOOK_WEB
    match outlooks.mail_app:
        case MailApp.CLASSIC_OUTLOOK:
            return outlook
        case MailApp.NEW_OUTLOOK:
            return Opens.OUTLOOK_WEB
    return Opens.GOOGLE


def events_possible(where: Opens, outlooks: Outlooks) -> bool:
    return where is not Opens.GOOGLE and outlooks.classic


_NAMES = {
    Opens.GOOGLE: "Google Calendar",
    Opens.CLASSIC_OUTLOOK: "Outlook",
    Opens.OUTLOOK_WEB: "Outlook on the web",
}


def explain(
    setting: CalendarApp, outlooks: Outlooks, events_on: bool = True, refused: bool = False, linked: bool = False
) -> str:
    """What the settings mean on this PC, for the settings window."""
    where = opens(setting, outlooks)
    said = []
    if setting is CalendarApp.AUTOMATIC:
        said.append(f"Dates open in {_NAMES[where]} now, because of this PC's mail app.")
    elif setting is CalendarApp.OUTLOOK and not outlooks.classic:
        said.append("Dates open in Outlook on the web, as the new Outlook can't be told to show a day.")
    if linked:
        said.append("Outlook events come from the calendar link. While it is set, classic Outlook is not read.")
    elif where is Opens.GOOGLE:
        said.append("Outlook events are shown only when dates open in Outlook.")
    elif not outlooks.classic:
        said.append("Outlook events need classic Outlook on this PC.")
        if outlooks.new:
            said.append("The new Outlook does not share them with other programs.")
    elif events_on and refused:
        said.append("Outlook does not let sys-stat-widgets read events. To ask again, turn events off and on.")
    elif events_on:
        said.append("Outlook events are read from classic Outlook while it is open. They stay on this PC.")
    return " ".join(said)


def url(where: Opens, day: date, whole_month: bool = False) -> str:
    """A link that holds nothing but the date."""
    base = _GOOGLE if where is Opens.GOOGLE else _OUTLOOK_WEB
    return f"{base}/{'month' if whole_month else 'day'}/{day.year}/{day.month}/{day.day}"


# --- what is on this PC -----------------------------------------------------------------------


def find_outlooks() -> Outlooks:
    """Read from the registry; nothing is started."""
    return Outlooks(
        classic=bool(_value(winreg.HKEY_CLASSES_ROOT, rf"{PROGRAM}\CLSID")),
        new=_new_outlook_installed(),
        mail_app=identify_mail_app(_mail_program()),
    )


def identify_mail_app(program: str) -> MailApp:
    """``program`` is the name under which the app for mail links is registered."""
    if program.casefold().startswith("outlook."):  # Outlook.URL.mailto.15
        return MailApp.CLASSIC_OUTLOOK
    package = _value(winreg.HKEY_CLASSES_ROOT, rf"{program}\Application", "AppUserModelID") if program else ""
    if program == _NEW_OUTLOOK_MAIL or package.casefold().startswith(_NEW_OUTLOOK):
        return MailApp.NEW_OUTLOOK
    return MailApp.OTHER


def _mail_program() -> str:
    """As Windows itself would choose now, or else as the user's choice is stored."""
    with contextlib.suppress(OSError, AttributeError):
        ask = ctypes.WinDLL("shlwapi").AssocQueryStringW
        ask.argtypes = (
            *(ctypes.c_uint32, ctypes.c_int, wintypes.LPCWSTR, wintypes.LPCWSTR),
            *(wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)),
        )
        ask.restype = ctypes.c_int32
        text = ctypes.create_unicode_buffer(260)
        if ask(0, _ASSOCSTR_PROGID, "mailto", None, text, wintypes.DWORD(len(text))) == 0 and text.value:
            return text.value
    return _value(winreg.HKEY_CURRENT_USER, _MAIL_CHOICE, "ProgId")


def _new_outlook_installed() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _PACKAGES) as key:
            names = [winreg.EnumKey(key, i) for i in range(winreg.QueryInfoKey(key)[0])]
    except OSError:
        return False
    return any(name.casefold().startswith(_NEW_OUTLOOK) for name in names)


def _value(root: int, path: str, name: str = "") -> str:
    try:
        with winreg.OpenKey(root, path) as key:
            value = winreg.QueryValueEx(key, name)[0]
    except OSError:
        return ""
    return value if isinstance(value, str) else ""
