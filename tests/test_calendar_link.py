"""The link to a published calendar, against a pretend Outlook on this PC. No request leaves it."""

import contextlib
import http.client
import logging
import socket
import threading
import time
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from sys_stat_widgets import calendar_link, paths, vault
from sys_stat_widgets.calendar_link import GoneError, KeptLink, LinkError, LinkEvents, fetch, ics_address
from sys_stat_widgets.calendars import LinkState, MailApp, Opens, Outlooks
from sys_stat_widgets.config import CalendarApp, Config
from sys_stat_widgets.events import Kind, State
from sys_stat_widgets.service import CalendarLink, CalendarService

SECRET = "0123456789abcdef"
LINK = f"https://outlook.office365.com/owa/calendar/{SECRET}@example.com/{SECRET}9/calendar.html"
FILE = LINK.replace(".html", ".ics")
MONTHS = date(2026, 11, 1), date(2027, 2, 1)
LATER = date(2027, 2, 1), date(2027, 5, 1)
DAY = date(2026, 12, 24)
CLASSIC = Outlooks(classic=True, mail_app=MailApp.CLASSIC_OUTLOOK)


def calendar(*titles, name="Work"):
    events = "".join(
        f"BEGIN:VEVENT\r\nUID:{i}\r\nSUMMARY:{t}\r\nDTSTART;VALUE=DATE:20261224\r\nRRULE:FREQ=MONTHLY\r\nEND:VEVENT\r\n"
        for i, t in enumerate(titles)
    )
    return f"BEGIN:VCALENDAR\r\nX-WR-CALNAME:{name}\r\n{events}END:VCALENDAR\r\n".encode()


class PretendOutlook:
    def __init__(self):
        self.asked = []  # (path, headers)
        self.body, self.headers = calendar("Secret title"), {}
        self.answers = []  # to give first: status and headers
        self.gate = threading.Event()
        self.gate.set()
        me = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                me.asked.append((self.path, dict(self.headers)))
                me.gate.wait(10)
                status, headers = me.answers.pop(0) if me.answers else (200, me.headers)
                tag = me.headers.get("ETag")
                if status == 200 and tag and self.headers.get("If-None-Match") == tag:
                    status = 304
                self.send_response(status)
                body = me.body if status == 200 else b""
                for name, value in ({"Content-Length": str(len(body))} | headers).items():
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()

    def connect(self, _host, _port, timeout):
        return http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=timeout)

    def close(self):
        self.gate.set()
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def outlook(monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    server = PretendOutlook()
    monkeypatch.setattr(calendar_link, "_connect", server.connect)
    yield server
    server.close()
    for secret in (SECRET, "Secret title", "calendar.ics"):
        assert secret not in caplog.text


# --- the link ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("given", "address"),
    [
        (LINK, FILE),
        (FILE, FILE),
        (f"  <{FILE}>\n", FILE),
        (FILE.replace("https", "webcal"), FILE),
        (FILE.replace("https", "WEBCALS"), FILE),
        (FILE.removeprefix("https://"), FILE),
        (LINK.replace("/owa/calendar/", "/calendar/published/"), FILE),
        (LINK.replace("office365.com", "office.com"), FILE.replace("office365.com", "office.com")),
        (
            "https://outlook.live.com/owa/calendar/1-2/3-4/cid-5/index.html",
            "https://outlook.live.com/owa/calendar/1-2/3-4/cid-5/calendar.ics",
        ),
        (LINK.replace("calendar.html", "reachcalendar.html"), FILE.replace("calendar.ics", "reachcalendar.ics")),
        (
            "https://mail.example.com/owa/calendar/a/b/calendar.html#x",
            "https://mail.example.com/owa/calendar/a/b/calendar.ics",
        ),
        ("https://example.com/feed?key=1", "https://example.com/feed?key=1"),
    ],
)
def test_both_links_lead_to_the_file(given, address):
    assert ics_address(given) == address


@pytest.mark.parametrize(
    ("given", "said"),
    [
        ("", "Paste the link"),
        ("http://example.com/calendar.ics", "https://"),
        ("file:///C:/x.ics", "https://"),
        ("hello", "complete link"),
        ("https://", "complete link"),
        ("https://[x/calendar.ics", "complete link"),
        ("https://example.com:port/calendar.ics", "complete link"),
        ("https://me:secret@example.com/calendar.ics", "complete link"),
        (f"{FILE} {FILE}", "complete link"),
        ("https://example.com/\r\nX: y", "complete link"),
        ("https://example.com/" + "a" * 3000, "complete link"),
        ("https://outlook.office.com/calendar/view/month", "no calendar at this link"),
        ("https://outlook.live.com/calendar/0/", "no calendar at this link"),
    ],
)
def test_what_is_not_a_link(given, said):
    with pytest.raises(LinkError, match=said):
        ics_address(given)


def test_link_is_not_printed():
    assert SECRET not in repr(KeptLink(FILE, "Work")) + repr(LinkEvents(FILE))


def test_kept_link():
    assert calendar_link.load() is None
    calendar_link.save(KeptLink(FILE, "Work"))
    raw = paths.link_path().read_bytes()
    assert SECRET.encode() not in raw
    assert b"Work" not in raw
    assert calendar_link.load() == KeptLink(FILE, "Work")
    for content in ([], {"address": "http://example.com/a.ics", "name": ""}, {"name": ""}, {"address": 5, "name": ""}):
        vault.save(paths.link_path(), content)
        with pytest.raises(ValueError, match="Error") as e:
            calendar_link.load()
        assert "example" not in str(e.value)
    calendar_link.delete()
    calendar_link.delete()
    assert calendar_link.load() is None


# --- requests ---------------------------------------------------------------------------------


def test_what_is_sent(outlook):
    fetch(FILE)
    ((path, headers),) = outlook.asked
    assert path == FILE.removeprefix("https://outlook.office365.com")
    assert headers["User-Agent"] == "sys-stat-widgets"
    assert not {"Cookie", "Referer", "Authorization", "If-None-Match", "If-Modified-Since"} & set(headers)


# What Outlook answered to made-up links on 2026-12-24.
OUTLOOKS_ERROR = 302, {"Location": "/owa/auth/errorFE.aspx?httpCode=404", "Set-Cookie": "ClientId=1"}


@pytest.mark.parametrize(
    ("answer", "error", "said"),
    [
        (OUTLOOKS_ERROR, GoneError, "not published"),
        ((404, {}), GoneError, "not published"),
        ((403, {}), GoneError, "not published"),
        ((302, {"Location": "https://login.microsoftonline.com/common"}), GoneError, "not published"),
        ((302, {"Location": "/owa/auth/logon.aspx?url=x"}), GoneError, "not published"),
        ((302, {"Location": "/owa/auth/errorFE.aspx?httpCode=503"}), LinkError, "tries again later"),
        ((503, {}), LinkError, "tries again later"),
        ((417, {}), LinkError, "no calendar at this link"),
        ((302, {"Location": "http://example.com/calendar.ics"}), LinkError, "no calendar at this link"),
        ((302, {"Location": "file:///C:/calendar.ics"}), LinkError, "no calendar at this link"),
        ((302, {}), LinkError, "no calendar at this link"),
        ((200, {"Content-Length": "9999"}), LinkError, "can't be reached"),
    ],
)
def test_answers(outlook, answer, error, said):
    outlook.answers = [answer] * 9
    with pytest.raises(error, match=said) as e:
        fetch(FILE)
    assert SECRET not in str(e.value)


def test_redirects(outlook):
    outlook.answers = [(301, {"Location": "https://example.com/other"}), (307, {"Location": "/third"})]
    assert b"VCALENDAR" in fetch(FILE).body
    assert [path for path, _ in outlook.asked][1:] == ["/other", "/third"]
    assert not any("Cookie" in headers for _, headers in outlook.asked)


@pytest.mark.parametrize(
    ("address", "public"),
    [
        ("52.96.0.1", True),
        ("2603:1036::1", True),
        ("127.0.0.1", False),
        ("10.0.0.1", False),
        ("192.168.1.1", False),
        ("169.254.169.254", False),
        ("100.64.0.1", False),
        ("0.0.0.0", False),
        ("224.0.0.1", False),
        ("::1", False),
        ("fe80::1%3", False),
        ("fd00::1", False),
        ("::ffff:10.0.0.1", False),
        ("64:ff9b::a00:1", False),
        ("2002:a00:1::", False),
    ],
)
def test_only_public_addresses(address, public):
    assert calendar_link._is_public(address) is public


def test_name_that_leads_into_the_users_network(monkeypatch):
    monkeypatch.setattr(calendar_link, "_proxy_for", lambda _host: None)
    entry = (socket.AF_INET, socket.SOCK_STREAM, 6, "")
    monkeypatch.setattr(
        socket, "getaddrinfo", lambda *_a, **_k: [(*entry, ("52.96.0.1", 443)), (*entry, ("192.168.1.1", 443))]
    )
    monkeypatch.setattr(socket, "create_connection", lambda *_: pytest.fail("connected"))
    for link in (FILE, "https://127.0.0.1/calendar.ics", "https://[::1]/calendar.ics"):
        with pytest.raises(LinkError, match="no calendar"):
            fetch(link)


def test_connects_to_the_address_that_was_checked(monkeypatch):
    monkeypatch.setattr(calendar_link, "_proxy_for", lambda _host: None)
    looked_up, connected = [], []

    def look_up(host, port, **_):
        looked_up.append(host)
        return [(0, 0, 0, "", ("52.96.0.1", port)), (0, 0, 0, "", ("52.96.0.2", port))]

    def refuse(address, _timeout):
        connected.append(address)
        raise ConnectionRefusedError

    monkeypatch.setattr(socket, "getaddrinfo", look_up)
    monkeypatch.setattr(socket, "create_connection", refuse)
    with pytest.raises(LinkError, match="can't be reached"):
        fetch(FILE)
    assert looked_up == ["outlook.office365.com"]
    assert connected == [("52.96.0.1", 443), ("52.96.0.2", 443)]


def test_proxy_of_the_pc(monkeypatch):
    monkeypatch.setattr("urllib.request.getproxies", lambda: {"https": "proxy.example.com:8080"})
    monkeypatch.setattr("urllib.request.proxy_bypass", lambda host: host == "direct.example.com")
    connection = calendar_link._connect("outlook.live.com", 443, 1)
    assert (connection.host, connection.port) == ("proxy.example.com", 8080)
    assert connection._tunnel_host == "outlook.live.com"
    assert calendar_link._proxy_for("direct.example.com") is None


def test_limits(outlook, monkeypatch):
    monkeypatch.setattr(calendar_link, "_LARGEST", 20)
    with pytest.raises(LinkError, match="too large"):
        fetch(FILE)
    monkeypatch.setattr(calendar_link, "_ANSWER_S", 0.2)
    outlook.gate.clear()
    began = time.monotonic()
    with pytest.raises(LinkError, match="can't be reached"):
        fetch(FILE)
    assert time.monotonic() - began < 5


# --- the source -------------------------------------------------------------------------------


def test_months_come_from_memory_until_it_is_time_to_ask_again(outlook, monkeypatch):
    outlook.headers = {"ETag": '"1"', "Last-Modified": "Thu, 24 Dec 2026 10:00:00 GMT"}
    source = LinkEvents(FILE)
    events = source.read(*MONTHS)
    assert (events.state, [e.title for e in events.on(DAY)], source.name) == (State.READY, ["Secret title"], "Work")
    assert source.read(*LATER).on(date(2027, 3, 24))
    assert len(outlook.asked) == 1
    now = time.monotonic()
    monkeypatch.setattr(calendar_link.time, "monotonic", lambda: now + 16 * 60)
    source.updated -= timedelta(minutes=16)
    before = source.updated
    assert source.read(*MONTHS).on(DAY)
    assert outlook.asked[1][1]["If-None-Match"] == '"1"'
    assert outlook.asked[1][1]["If-Modified-Since"] == "Thu, 24 Dec 2026 10:00:00 GMT"
    assert source.updated > before  # it was found to be the same


def test_offline_keeps_what_is_known(outlook, monkeypatch):
    source = LinkEvents(FILE)
    updated = source.read(*MONTHS).as_of
    now = time.monotonic()
    monkeypatch.setattr(calendar_link.time, "monotonic", lambda: now + 16 * 60)
    outlook.answers = [(503, {"Retry-After": "7200"})]
    events = source.read(*LATER)
    assert (events.state, events.as_of) == (State.FAILED, updated)
    assert events.on(date(2027, 3, 24))
    monkeypatch.setattr(calendar_link.time, "monotonic", lambda: now + 60 * 60)
    source.read(*MONTHS)
    assert len(outlook.asked) == 2  # as it was told to wait
    monkeypatch.setattr(calendar_link.time, "monotonic", lambda: now + 3 * 60 * 60)
    outlook.answers = [OUTLOOKS_ERROR]
    assert source.read(*MONTHS).state is State.GONE
    monkeypatch.setattr(calendar_link.time, "monotonic", lambda: now + 4 * 60 * 60)
    assert source.read(*MONTHS).state is State.READY
    assert source.problem == ""


def test_calendar_that_turns_into_something_else(outlook, monkeypatch):
    source = LinkEvents(FILE)
    source.read(*MONTHS)
    now = time.monotonic()
    monkeypatch.setattr(calendar_link.time, "monotonic", lambda: now + 16 * 60)
    outlook.body = b"<html>"
    events = source.read(*MONTHS)
    assert (events.state, len(events.on(DAY))) == (State.FAILED, 1)


# --- in the app -------------------------------------------------------------------------------


@pytest.fixture
def opened():
    return []


@pytest.fixture
def calendars(qtbot, opened):
    class Classic:
        def read(self, *_):
            raise AssertionError("the link is not used")

        def close(self):
            pass

    s = CalendarService(opened.append, lambda: CLASSIC, Classic, lambda _day: True)
    s.set_config(Config(calendar=CalendarApp.OUTLOOK))
    yield s
    s.close()


def add(qtbot, link, text=LINK):
    link.add(text)
    qtbot.waitUntil(lambda: link.status().state is not LinkState.CHECKING)
    return link.status()


def test_adding_and_removing(outlook, calendars, qtbot):
    classic = calendars.feeds[Kind.OUTLOOK]
    link = CalendarLink(calendars)
    assert link.status().state is LinkState.NONE
    status = add(qtbot, link)
    assert (status.state, status.name, status.problem) == (LinkState.CONNECTED, "Work", "")
    assert status.updated is not None
    assert SECRET not in repr(status)
    assert calendars.feeds[Kind.OUTLOOK] is not classic
    calendars.look()  # as each time the pop-up opens
    calendars.set_config(Config(calendar=CalendarApp.GOOGLE))
    calendars.want(*MONTHS)
    qtbot.waitUntil(lambda: calendars.want(*MONTHS)[0].on(DAY) != ())
    assert [c.kind for c in calendars.want(*MONTHS)] == [Kind.OUTLOOK]  # once, and also when dates open at Google
    assert len(outlook.asked) == 1

    again = CalendarLink(calendars)  # after a restart
    assert (again.status().state, again.status().name) == (LinkState.CONNECTED, "Work")
    assert len(outlook.asked) == 1  # nothing until somebody looks

    calendars.set_config(Config(calendar=CalendarApp.OUTLOOK))
    again.remove()
    assert again.status().state is LinkState.NONE
    assert not paths.link_path().exists()
    assert not isinstance(calendars.feeds[Kind.OUTLOOK]._source, LinkEvents)  # classic Outlook again


def test_what_is_wrong_is_said(outlook, calendars, qtbot, monkeypatch):
    link = CalendarLink(calendars)
    assert "https://" in add(qtbot, link, "http://example.com").problem
    outlook.answers = [OUTLOOKS_ERROR]
    assert "not published" in add(qtbot, link).problem
    outlook.body = b"<html>"
    assert "no calendar" in add(qtbot, link).problem
    outlook.body = calendar("Busy", "Free")
    assert not paths.link_path().exists()
    status = add(qtbot, link)
    assert status.state is LinkState.CONNECTED
    assert "only shows when you are busy" in status.problem
    link.remove()

    def fail(*_, **__):
        raise PermissionError(FILE)

    monkeypatch.setattr("sys_stat_widgets.config._RETRY_S", 0)
    with monkeypatch.context() as m:
        m.setattr(vault, "save", fail)
        status = add(qtbot, link)
    assert (status.state, "could not be saved" in status.problem) == (LinkState.NONE, True)
    add(qtbot, link)
    with monkeypatch.context() as m:
        m.setattr(Path, "unlink", fail)
        link.remove()
    assert (link.status().state, "could not be deleted" in link.status().problem) == (LinkState.CONNECTED, True)
    paths.link_path().write_bytes(b"damaged")
    assert "can't be read" in CalendarLink(calendars).status().problem


def test_unexpected_error_does_not_tell_the_link(outlook, calendars, qtbot, monkeypatch):
    def fail(*_):
        raise RuntimeError(FILE)

    monkeypatch.setattr(calendar_link, "fetch", fail)
    assert add(qtbot, CalendarLink(calendars)).problem == "The link could not be checked."


def test_cancel(outlook, calendars, qtbot):
    outlook.gate.clear()
    link = CalendarLink(calendars)
    link.add(LINK)
    assert link.status().state is LinkState.CHECKING
    link.cancel()
    assert link.status().state is LinkState.NONE
    outlook.gate.set()
    qtbot.wait(200)
    assert link.status().state is LinkState.NONE
    assert not paths.link_path().exists()


def test_pop_up_says_how_old_events_are(outlook, calendars, qtbot):
    link = CalendarLink(calendars)
    add(qtbot, link)
    source = calendars.feeds[Kind.OUTLOOK]._source
    source.updated = datetime.now() - timedelta(hours=3, minutes=1)  # noqa: DTZ005
    source._next = 0
    outlook.answers = [(503, {}), (404, {})]
    calendars.want(*MONTHS)
    qtbot.waitUntil(lambda: calendars.want(*MONTHS)[0].state is State.FAILED)
    (column,) = calendars.want(*MONTHS)
    assert (column.late, len(column.on(DAY))) == ("Offline, updated 3 hours ago", 1)
    # Other months are in memory too, and do not wait for the next try.
    qtbot.waitUntil(lambda: calendars.want(*LATER)[0].covers(date(2027, 3, 24)))
    assert calendars.want(*LATER)[0].late == "Offline, updated 3 hours ago"
    source._next = 0
    calendars.feeds[Kind.OUTLOOK]._asked_at = 0
    qtbot.waitUntil(lambda: calendars.want(*MONTHS)[0].state is State.GONE)
    assert calendars.want(*MONTHS)[0].late == "Link no longer works"


def test_event_opens_outlook_where_there_is_no_classic_one(outlook, opened):
    s = CalendarService(opened.append, Outlooks)
    s.use_link(LinkEvents(FILE))
    s.open(DAY, kind=Kind.OUTLOOK)
    s.open(DAY)
    assert s.opens is Opens.GOOGLE
    assert [url.split("/")[2] for url in opened] == ["outlook.office.com", "calendar.google.com"]
    s.close()


# --- servers that take their time -------------------------------------------------------------


@pytest.fixture
def dripping():
    """A server that sends the beginning it is given, and then a byte now and then. Gives its port and the beginning."""
    server = socket.create_server(("127.0.0.1", 0))
    begins_with = [b""]
    done = threading.Event()

    def serve():
        with contextlib.suppress(OSError):
            while True:
                sock, _ = server.accept()
                threading.Thread(target=drip, args=(sock,), daemon=True).start()

    def drip(sock):
        with contextlib.suppress(OSError), sock:
            sock.sendall(begins_with[0])
            while not done.wait(0.05):
                sock.sendall(b"x")

    threading.Thread(target=serve, daemon=True).start()
    yield server.getsockname()[1], begins_with
    done.set()
    server.close()


@pytest.mark.parametrize(
    "begins_with",
    [b"HTTP/1.1 200 OK\r\nX-Slow: ", b"HTTP/1.1 200 OK\r\nContent-Length: 99999\r\n\r\n", b"HTTP/1.1 200 OK\r\n\r\n"],
)
def test_a_server_that_never_ends_its_answer(dripping, monkeypatch, begins_with):
    port, beginning = dripping
    beginning[0] = begins_with
    monkeypatch.setattr(
        calendar_link,
        "_connect",
        lambda _h, _p, timeout: http.client.HTTPConnection("127.0.0.1", port, timeout=timeout),
    )
    monkeypatch.setattr(calendar_link, "_WHOLE_S", 0.5)
    began = time.monotonic()
    with pytest.raises(LinkError, match="can't be reached"):
        fetch(FILE)
    assert time.monotonic() - began < 5


@pytest.mark.parametrize("by_proxy", [False, True])
def test_a_server_that_never_agrees_on_a_key(dripping, monkeypatch, by_proxy):
    port, beginning = dripping
    beginning[0] = (b"HTTP/1.1 200 OK\r\n\r\n" if by_proxy else b"") + b"\x16\x03\x03\x40\x00"
    proxy = calendar_link.urlsplit(f"http://127.0.0.1:{port}") if by_proxy else None
    monkeypatch.setattr(calendar_link, "_proxy_for", lambda _host: proxy)
    monkeypatch.setattr(calendar_link, "_is_public", lambda _address: True)
    monkeypatch.setattr(calendar_link, "_WHOLE_S", 0.5)
    began = time.monotonic()
    with pytest.raises(LinkError, match="can't be reached"):
        fetch(f"https://127.0.0.1:{port}/calendar.ics")
    assert time.monotonic() - began < 5


def test_the_whole_time_limit_counts_after_connecting(dripping):
    port, _ = dripping
    with calendar_link._first_that_answers(["127.0.0.1", "127.0.0.2"], port, 4.0) as sock:
        assert sock.gettimeout() == 4.0


def test_what_is_left_out_is_logged_once(outlook, monkeypatch, caplog):
    outlook.body = outlook.body.replace(b"20261224", b"16011224").replace(b"FREQ=MONTHLY", b"FREQ=DAILY;COUNT=400000")
    source = LinkEvents(FILE)
    for days in (MONTHS, LATER, MONTHS):
        assert source.read(*days).count == 0
    assert caplog.text.count("1 events of the calendar link repeat too often") == 1
