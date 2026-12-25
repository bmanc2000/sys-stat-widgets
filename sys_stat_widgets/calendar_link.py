"""Events of a calendar that is published on the web, by its link. Read-only. No Qt, and only the standard library.

Outlook on the web gives two links for a calendar: one to a page (HTML) and one to a file (ICS). They differ in how they
end, so either will do. As of December 2026: https://learn.microsoft.com/exchange/sharing/publish-subscribe-calendars

Whoever has the link can read the calendar. So nothing here logs or prints it, or an address or answer it leads to.
"""

import contextlib
import hashlib
import ipaddress
import logging
import re
import socket
import threading
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING
from urllib.parse import parse_qs, urljoin, urlsplit, urlunsplit

from sys_stat_widgets import paths, vault
from sys_stat_widgets.config import retry
from sys_stat_widgets.events import Events, State
from sys_stat_widgets.ics import NotACalendarError, parse
from sys_stat_widgets.win32.localtime import local_now

if TYPE_CHECKING:
    from datetime import date, datetime
    from http.client import HTTPResponse, HTTPSConnection
    from urllib.parse import SplitResult

    from sys_stat_widgets.ics import IcsCalendar

log = logging.getLogger(__name__)

REFRESH_S = 15 * 60
_RETRY_S = 60
_ANSWER_S = 15  # without an answer
_WHOLE_S = 60  # for one refresh
_LARGEST = 20 * 1024 * 1024
_LONGEST_LINK = 2000
_LONGEST_WAIT_S = 24 * 3600
_MOST_REDIRECTS = 5
_OUTLOOK = ("outlook.live.com", "outlook.office365.com", "outlook.office.com", "outlook.cloud.microsoft")
_SIGN_IN = ("login.live.com", "login.microsoftonline.com", "login.microsoft.com")
_NAT64 = ipaddress.ip_network("64:ff9b::/96")

BUSY_ONLY = (
    'This link only shows when you are busy, not what the events are. To see titles, choose "Can view titles and '
    'locations" for it in Outlook on the web.'
)
_NOT_PUBLISHED = (
    "This calendar is not published, or no longer. Publish it again in Outlook on the web and add the new link."
)
_NOT_A_CALENDAR = (
    "There is no calendar at this link. Copy the link again from Publish a calendar in Outlook on the web."
)
_UNREACHABLE = "The calendar can't be reached now. Check the internet connection."


class LinkError(Exception):
    """Something the user can be told, in ``str()``. Never holds the link or anything of an event."""

    def __init__(self, text: str, wait: float = 0) -> None:
        """``wait``: seconds the server wants to be left alone."""
        super().__init__(text)
        self.wait = wait


class GoneError(LinkError):
    """The server has no such calendar."""

    def __init__(self) -> None:
        super().__init__(_NOT_PUBLISHED)


# --- the link ---------------------------------------------------------------------------------


def ics_address(text: str) -> str:
    """Where the calendar's file is, from either link. Raises ``LinkError``."""
    text = text.strip().strip("<>\"'").strip()
    text = re.sub(r"^webcals?://", "https://", text, flags=re.IGNORECASE)
    if not text:
        raise LinkError("Paste the link first.")
    if "://" not in text:
        text = "https://" + text
    try:
        parts = urlsplit(text)
        host, _ = parts.hostname or "", parts.port
    except ValueError:
        raise LinkError("This is not a complete link.") from None
    if parts.scheme != "https":
        raise LinkError("The link has to start with https:// or webcal://.")
    if not re.fullmatch(r"[!-~]+", text) or "." not in host or len(text) > _LONGEST_LINK or "@" in parts.netloc:
        raise LinkError("This is not a complete link.")
    path, query = parts.path, parts.query
    if host in _OUTLOOK:
        # The address bar shows this form of the HTML link; the file is only at the other one.
        path = re.sub(r"^/calendar/published/", "/owa/calendar/", path)
        if not re.fullmatch(r"/owa/calendar/.+/[^/]+\.(html|ics)", path, re.IGNORECASE):
            raise LinkError(_NOT_A_CALENDAR)
    if page := re.fullmatch(r"(.*/)([^/]+)\.html?", path, re.IGNORECASE):
        # calendar.html at Microsoft 365, index.html at Outlook.com, reachcalendar.html for one that can be searched for
        name = "reachcalendar" if page[2].lower() == "reachcalendar" else "calendar"
        path, query = f"{page[1]}{name}.ics", ""
    return urlunsplit(("https", parts.netloc, path, query, ""))


@dataclass(frozen=True, slots=True)
class KeptLink:
    address: str = field(repr=False)
    name: str = field(default="", repr=False)  # of the calendar


def load() -> KeptLink | None:
    """Raises ``OSError`` or ``ValueError`` if there is one that can't be read."""
    path = paths.link_path()
    if not path.exists():
        return None
    raw = vault.load(path)
    try:
        return KeptLink(ics_address(raw["address"]), str(raw["name"]))
    except (KeyError, TypeError, AttributeError, LinkError) as e:
        raise ValueError(type(e).__name__) from None


def save(link: KeptLink) -> None:
    """Raises ``OSError``."""
    retry(lambda: vault.save(paths.link_path(), {"address": link.address, "name": link.name}))


def delete() -> None:
    """Raises ``OSError``."""
    retry(lambda: paths.link_path().unlink(missing_ok=True))


# --- requests ---------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Answer:
    body: bytes = field(repr=False)
    tag: str = field(default="", repr=False)
    changed: str = field(default="", repr=False)


def _is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address.partition("%")[0])
    if ip.version == 6:
        inside = ip.ipv4_mapped or ip.sixtofour or (ip.teredo and ip.teredo[1])
        if ip in _NAT64:
            inside = ipaddress.ip_address(int(ip) & 0xFFFFFFFF)
        if inside:
            return _is_public(str(inside))
    return ip.is_global and not ip.is_multicast


def _proxy_for(host: str) -> SplitResult | None:
    import urllib.request

    proxy = urllib.request.getproxies().get("https")
    if not proxy or urllib.request.proxy_bypass(host):
        return None
    return urlsplit(proxy if "://" in proxy else "http://" + proxy)


def _first_that_answers(addresses: list[str], port: int, timeout: float) -> socket.socket:
    for address in addresses[:-1]:
        with contextlib.suppress(OSError):
            sock = socket.create_connection((address, port), timeout / 2)
            sock.settimeout(timeout)  # half of it was only for connecting
            return sock
    return socket.create_connection((addresses[-1], port), timeout)


def _connect(host: str, port: int, timeout: float) -> HTTPSConnection:
    """To a public address only, so that a link can't make sys-stat-widgets ask something in the user's own network."""
    import http.client

    class Connection(http.client.HTTPSConnection):
        """Connects to the address that was checked, rather than looking the name up a second time."""

        def connect(self) -> None:
            if found:
                self.sock = _first_that_answers(found, port, timeout)
            else:  # by the proxy, which looks up the name
                http.client.HTTPConnection.connect(self)
            # In two steps, so that ``_Deadline`` finds the socket when a server is slow in agreeing on a key.
            self.sock = self._context.wrap_socket(self.sock, server_hostname=host, do_handshake_on_connect=False)
            self.sock.do_handshake()

    found: list[str] = []

    with contextlib.suppress(ValueError):
        if not _is_public(host):
            raise LinkError(_NOT_A_CALENDAR)
    if proxy := _proxy_for(host):
        connection = Connection(proxy.hostname or "", proxy.port or 80, timeout=timeout)
        connection.set_tunnel(host, port)
        return connection
    found = [entry[4][0] for entry in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]
    if not all(map(_is_public, found)):
        raise LinkError(_NOT_A_CALENDAR)
    return Connection(host, port, timeout=timeout)


class _Deadline:
    """Ends a request that takes too long in all. The time limit of a socket begins again with every byte."""

    def __init__(self, connection: HTTPSConnection, seconds: float) -> None:
        self._connection = connection
        self._sock: socket.socket | None = None
        self._timer = threading.Timer(seconds, self._end)
        self._timer.daemon = True

    def __enter__(self) -> _Deadline:
        self._timer.start()
        return self

    def __exit__(self, *_: object) -> None:
        self._timer.cancel()

    def answer(self) -> HTTPResponse:
        self._sock = self._connection.sock  # the connection forgets it when the answer is its last
        return self._connection.getresponse()

    def _end(self) -> None:
        sock = self._sock or self._connection.sock
        if sock is not None:
            with contextlib.suppress(OSError):
                socket.socket.shutdown(sock, socket.SHUT_RDWR)  # past TLS, which another thread is using


def fetch(address: str, known: _Answer | None = None, stop: threading.Event | None = None) -> _Answer | None:
    """The calendar's file, or ``None`` if it is still the ``known`` one. Raises ``LinkError``."""
    # Imported when needed, as in google.py.
    import http.client

    until = time.monotonic() + _WHOLE_S
    stop = stop or threading.Event()
    try:
        for _ in range(_MOST_REDIRECTS + 1):
            left = until - time.monotonic()
            if stop.is_set() or left <= 0:
                raise LinkError(_UNREACHABLE)
            parts = urlsplit(address)
            if parts.scheme != "https" or not parts.hostname:
                raise LinkError(_NOT_A_CALENDAR)
            connection = _connect(parts.hostname, parts.port or 443, min(_ANSWER_S, left))
            with contextlib.closing(connection), _Deadline(connection, left) as deadline:
                connection.request(
                    "GET", urlunsplit(("", "", parts.path or "/", parts.query, "")), headers=_headers(known)
                )
                answer = deadline.answer()
                if answer.status not in (301, 302, 303, 307, 308):
                    return _read(answer, until, stop)
                address = _redirected(address, answer.headers.get("Location", ""))
    except (OSError, http.client.HTTPException, ValueError) as e:  # timeouts and what TLS finds are among them
        log.info("The calendar link can't be reached (%s)", type(e).__name__)
        raise LinkError(_UNREACHABLE) from None
    raise LinkError(_NOT_A_CALENDAR)


def _headers(known: _Answer | None) -> dict[str, str]:
    headers = {"User-Agent": "sys-stat-widgets", "Accept": "text/calendar, */*;q=0.1"}
    if known and known.tag:
        headers["If-None-Match"] = known.tag
    if known and known.changed:
        headers["If-Modified-Since"] = known.changed
    return headers


def _redirected(address: str, location: str) -> str:
    """Outlook sends whoever has a wrong or old link on to a page that says so, with the status in its address."""
    target = urlsplit(urljoin(address, location))
    status = parse_qs(target.query).get("httpCode", [""])[0]
    if status.isdecimal():
        _refuse(int(status), 0)
    if (target.hostname or "") in _SIGN_IN or "/auth/logon" in target.path.lower():
        raise GoneError
    return urlunsplit(target)


def _refuse(status: int, wait: float) -> None:
    log.info("The calendar link was answered with %d", status)
    if status in (401, 403, 404, 410):
        raise GoneError
    if status in (408, 429) or status >= 500:
        raise LinkError("Outlook can't show the calendar now. sys-stat-widgets tries again later.", wait)
    raise LinkError(_NOT_A_CALENDAR)


def _read(answer: HTTPResponse, until: float, stop: threading.Event) -> _Answer | None:
    if answer.status == 304:
        return None
    if answer.status != 200:
        after = answer.headers.get("Retry-After", "").strip()
        _refuse(answer.status, min(int(after), _LONGEST_WAIT_S) if re.fullmatch(r"[0-9]{1,9}", after) else 0)
    parts, size = [], 0
    while part := answer.read1(65536):
        size += len(part)
        if size > _LARGEST:
            raise LinkError("This calendar is too large for sys-stat-widgets.")
        if stop.is_set() or time.monotonic() > until:
            raise LinkError(_UNREACHABLE)
        parts.append(part)
    if answer.length or time.monotonic() > until:  # it ended before all of it had come
        raise LinkError(_UNREACHABLE)
    return _Answer(b"".join(parts), answer.headers.get("ETag", ""), answer.headers.get("Last-Modified", ""))


# --- the source -------------------------------------------------------------------------------


class LinkEvents:
    """An ``EventSource``. Keeps the whole calendar in memory, so that other months need no request."""

    def __init__(self, address: str, name: str = "") -> None:
        self._address = address
        self._name = name
        self._stop = threading.Event()
        self._calendar: IcsCalendar | None = None
        self._known: _Answer | None = None  # without its body
        self._digest = b""
        self._left_out = 0  # as the log has it
        self._next = 0.0  # when to ask again
        self._gone = False
        self.updated: datetime | None = None  # when the calendar was last found to be as it is here
        self.problem = ""  # why the last request failed

    @property
    def name(self) -> str:
        return (self._calendar.name if self._calendar else "") or self._name

    @property
    def busy_only(self) -> bool:
        return self._calendar is not None and self._calendar.busy_only

    @property
    def kept(self) -> KeptLink:
        return KeptLink(self._address, self.name)

    def refresh(self) -> None:
        """Raises ``LinkError``."""
        try:
            self._refresh()
        except LinkError as e:
            self.problem, self._gone = str(e), isinstance(e, GoneError)
            self._next = time.monotonic() + max(e.wait, REFRESH_S if self._gone else _RETRY_S)
            raise
        self.problem, self._gone, self.updated = "", False, local_now()
        self._next = time.monotonic() + REFRESH_S

    def _refresh(self) -> None:
        answer = fetch(self._address, self._known, self._stop)
        if answer is None:
            return
        digest = hashlib.sha256(answer.body).digest()
        if digest != self._digest:
            try:
                calendar = parse(answer.body)
            except NotACalendarError:
                raise LinkError(_NOT_A_CALENDAR) from None
            if calendar.skipped:
                log.info("%d events of the calendar link are not understood", calendar.skipped)
            self._calendar, self._digest = calendar, digest
        self._known = _Answer(b"", answer.tag, answer.changed)

    def read(self, first: date, after: date) -> Events:
        if not self._stop.is_set() and time.monotonic() >= self._next:
            with contextlib.suppress(LinkError):
                self.refresh()
        state = State.GONE if self._gone else State.FAILED if self.problem else State.READY
        if self._calendar is None:
            return Events(state if self.problem else State.FAILED, first, after)
        items, until = self._calendar.between(first, after)
        if self._calendar.left_out != self._left_out:
            self._left_out = self._calendar.left_out
            log.info("%d events of the calendar link repeat too often to be worked out", self._left_out)
        return Events(state, first, after, items, until, as_of=self.updated)

    def close(self) -> None:
        self._stop.set()
