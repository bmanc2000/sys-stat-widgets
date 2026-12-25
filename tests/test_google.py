"""Google Calendar, against a pretend Google on this PC. No request leaves it."""

import base64
import email.utils
import hashlib
import json
import logging
import threading
import time
import urllib.error
import urllib.request
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlencode, urlsplit

import pytest

from sys_stat_widgets import google, paths
from sys_stat_widgets.calendars import Link, Outlooks
from sys_stat_widgets.events import Kind, State
from sys_stat_widgets.google import (
    SCOPES,
    Account,
    Calendar,
    Client,
    GoogleError,
    GoogleEvents,
    Servers,
    SignIn,
    Vault,
    read_client,
    revoke,
)
from sys_stat_widgets.service import CalendarService, GoogleAccount
from sys_stat_widgets.win32 import localtime, protect

ID = "123-abc.apps.googleusercontent.com"
CLIENT = Client(ID, "made-up-secret")
FILE = json.dumps({"installed": {"client_id": ID, "client_secret": "made-up-secret", "token_uri": "http://evil/"}})
CALENDARS = [
    {"id": "family@group", "summary": "Familie", "summaryOverride": "Family", "selected": True},
    {"id": "me@example.com", "summary": "me@example.com", "primary": True},
    {"id": "birthdays#contacts@group", "summary": "Birthdays"},
    {"id": "old@group", "summary": "Old", "deleted": True},
]
ACCOUNT = Account(CLIENT, "refresh-1", "me@example.com", (Calendar("me@example.com", "Me"),))
MONTHS = date(2026, 11, 1), date(2027, 2, 1)
SECRETS = ("made-up-secret", "refresh-1", "access-", "the-code", "Secret title", "me@example.com", ID)


class PretendGoogle:
    def __init__(self):
        self.asked = []  # (path, query or form)
        self.events = {}  # by calendar: pages of items
        self.calendars = [CALENDARS]
        self.scope = " ".join(SCOPES)
        self.valid = {"refresh-1"}
        self.revoked = []
        self.refused = {}  # by calendar: the answer instead of its events
        self.failures = []  # answers to give first to requests of the calendar
        self.token_failure = self.retry_after = None
        self.revoke_status = 200
        self.access = 0
        self.gate = threading.Event()
        self.gate.set()
        self.challenge = ""
        me = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                parts = urlsplit(self.path)
                me.gate.wait(10)
                me.asked.append((unquote(parts.path), parse_qs(parts.query)))
                self.reply(*me.answer(parts, self.headers.get("Authorization")))

            def do_POST(self):
                form = {
                    k: v[0] for k, v in parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode()).items()
                }
                me.asked.append((self.path, form))
                self.reply(*(me.give_token(form) if self.path == "/token" else me.take_back(form)))

            def reply(self, status, content):
                if status == 302:
                    self.send_response(302)
                    self.send_header("Location", content)
                    self.end_headers()
                    return
                body = json.dumps(content).encode()
                self.send_response(status)
                if me.retry_after and status == 429:
                    self.send_header("Retry-After", me.retry_after)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()
        base = f"http://127.0.0.1:{self.server.server_port}"
        self.servers = Servers(f"{base}/auth", f"{base}/token", f"{base}/revoke", f"{base}/calendar/v3")

    def close(self):
        self.gate.set()
        self.server.shutdown()
        self.server.server_close()

    def paths(self):
        return [path for path, _ in self.asked]

    def give_token(self, form):
        if self.token_failure:
            return self.token_failure
        assert form["client_id"] == ID
        assert form["client_secret"] == "made-up-secret"
        self.access += 1
        answer = {"access_token": f"access-{self.access}", "expires_in": 3600, "scope": self.scope}
        if form["grant_type"] == "refresh_token":
            return (200, answer) if form["refresh_token"] in self.valid else (400, {"error": "invalid_grant"})
        digest = hashlib.sha256(form["code_verifier"].encode()).digest()
        assert base64.urlsafe_b64encode(digest).rstrip(b"=").decode() == self.challenge
        assert form["code"] == "the-code"
        return 200, answer | {"refresh_token": "refresh-1"}

    def take_back(self, form):
        self.revoked.append(form["token"])
        return self.revoke_status, {} if self.revoke_status == 200 else {"error": "server_error"}

    def answer(self, parts, authorization):
        if self.failures:
            return self.failures.pop(0)
        if authorization != f"Bearer access-{self.access}":
            return 401, {"error": {"code": 401, "errors": [{"reason": "authError"}]}}
        query, path = parse_qs(parts.query), unquote(parts.path)
        if path.endswith("/users/me/calendarList"):
            pages = self.calendars
        else:
            calendar = path.removeprefix("/calendar/v3/calendars/").removesuffix("/events")
            if calendar in self.refused:
                return self.refused[calendar]
            pages = self.events.get(calendar, [[]])
        page = int(query.get("pageToken", ["0"])[0])
        answer = {"items": pages[page]}
        if page + 1 < len(pages):
            answer["nextPageToken"] = str(page + 1)
        return 200, answer


@pytest.fixture
def pretend(monkeypatch, caplog):
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    caplog.set_level(logging.DEBUG)
    server = PretendGoogle()
    yield server
    server.close()
    for secret in SECRETS:
        assert secret not in caplog.text


def timed(title, start, end, **more):
    return {"summary": title, "start": {"dateTime": start}, "end": {"dateTime": end}, **more}


def read(pretend, *items, account=ACCOUNT):
    pretend.events = {"me@example.com": [list(items)]}
    return GoogleEvents(account, pretend.servers).read(*MONTHS)


# --- reading ----------------------------------------------------------------------------------


def test_what_is_asked(pretend):
    pretend.calendars = [CALENDARS[:1], CALENDARS[1:]]  # two pages
    pretend.events = {"me@example.com": [[timed("a", "2026-12-24T09:00:00Z", "2026-12-24T10:00:00Z")]] * 2}
    source = GoogleEvents(ACCOUNT, pretend.servers)
    events = source.read(*MONTHS)
    assert events.state is State.READY
    assert events.count == 2
    assert [c.name for c in source.account.calendars] == ["me@example.com", "Birthdays", "Family"]
    # New ones as they are shown at Google; the one that was chosen stays so.
    assert [c.chosen for c in source.account.calendars] == [True, False, True]
    query = next(q for p, q in pretend.asked if p.endswith("me@example.com/events"))
    assert query["singleEvents"] == ["true"]
    assert query["showDeleted"] == ["false"]
    assert query["timeMin"] == [localtime.to_utc(datetime(2026, 11, 1)).strftime("%Y-%m-%dT%H:%M:%SZ")]  # noqa: DTZ001
    assert "workingLocation" not in query["eventTypes"]
    assert not any("Birthdays" in p or "birthdays" in p for p in pretend.paths())  # not chosen, not asked
    before = len(pretend.asked)
    source.read(*MONTHS)
    assert len(pretend.asked) == before + 3  # neither the token nor the list again


def test_kinds_of_events(pretend):
    day = date(2026, 12, 24)
    events = read(
        pretend,
        {"summary": "All day", "start": {"date": "2026-12-24"}, "end": {"date": "2026-12-25"}},
        {"summary": "Trip", "start": {"date": "2026-12-22"}, "end": {"date": "2026-12-26"}},
        timed("Zoned", "2026-12-24T12:00:00+05:30", "2026-12-24T13:00:00+05:30"),
        timed("Secret title", "2026-12-24T18:00:00Z", "2026-12-24T18:30:00Z", visibility="private"),
        {"start": {"dateTime": "2026-12-24T19:00:00Z"}, "end": {"dateTime": "2026-12-24T19:30:00Z"}},
        timed("gone", "2026-12-24T19:00:00Z", "2026-12-24T19:30:00Z", status="cancelled"),
        timed(
            "no",
            "2026-12-24T19:00:00Z",
            "2026-12-24T19:30:00Z",
            attendees=[{"self": True, "responseStatus": "declined"}],
        ),
        timed("bad", "yesterday", "2026-12-24T19:30:00Z"),
        {"id": "nothing else"},
        {"summary": 5, "start": "x", "end": None},
    )
    found = {e.title: e for e in events.on(day)}
    zoned = localtime.from_utc(datetime(2026, 12, 24, 6, 30))  # noqa: DTZ001
    if zoned.date() == day:
        assert found.pop("Zoned").start == zoned
    assert set(found) == {"All day", "Trip", "Private", "(No title)"}
    assert events.on(date(2026, 12, 25))[0].title == "Trip"
    assert [e.title for e in events.on(date(2026, 12, 26)) if e.all_day] == []  # the end is not part of it
    assert found["Private"].start == localtime.from_utc(datetime(2026, 12, 24, 18))  # noqa: DTZ001


def test_local_time_follows_the_rules_of_the_day():
    for month in (1, 7):
        utc = datetime(2026, month, 1, 12)  # noqa: DTZ001
        assert localtime.to_utc(localtime.from_utc(utc)) == utc


def test_far_too_many_events_say_until_when(pretend):
    item = timed("x", "2026-12-05T12:00:00Z", "2026-12-05T13:00:00Z")
    pretend.events = {"me@example.com": [[item]] * 9}
    events = GoogleEvents(ACCOUNT, pretend.servers).read(*MONTHS)
    assert events.count == 4
    assert events.covers(date(2026, 12, 1))
    assert not events.covers(date(2026, 12, 24))


def test_token_that_ran_out_early_is_renewed_once(pretend):
    pretend.failures = [(401, {"error": {"code": 401}})]
    assert read(pretend).state is State.READY
    assert pretend.access == 2
    pretend.failures = [(401, {}), (401, {})]
    assert read(pretend).state is State.SIGN_IN


@pytest.mark.parametrize(
    ("failure", "state", "said"),
    [
        ((403, {"error": {"errors": [{"reason": "rateLimitExceeded"}]}}), State.FAILED, "403"),
        ((429, {}), State.FAILED, "429"),
        ((500, "oops"), State.FAILED, "500"),
        ((200, ["not", "a", "dict"]), State.FAILED, "understood"),
        ((302, "http://127.0.0.1:1/elsewhere"), State.FAILED, "302"),  # never followed with the token
        ((403, {"error": {"errors": [{"reason": "accessNotConfigured"}]}}), State.FAILED, "not turned on"),
        ((403, {"error": {"errors": [{"reason": "insufficientPermissions"}]}}), State.SIGN_IN, "sign in again"),
    ],
)
def test_failures(pretend, failure, state, said):
    pretend.failures = [failure]
    source = GoogleEvents(ACCOUNT, pretend.servers)
    assert source.read(*MONTHS).state is state
    assert said in source.problem
    assert source.read(*MONTHS).state is State.READY
    assert source.problem == ""


@pytest.mark.parametrize(
    ("header", "low", "high"),
    [("90", 90, 90), ("soon", 0, 0), ("-5", 0, 0), ("9" * 30, 86400, 86400), (None, 0, 0), ("date", 50, 61)],
)
def test_how_long_google_wants_to_be_left_alone(pretend, header, low, high):
    pretend.retry_after = email.utils.formatdate(time.time() + 60, usegmt=True) if header == "date" else header
    pretend.failures = [(429, {})]
    assert low <= read(pretend).wait <= high


@pytest.mark.parametrize(("error", "said"), [("invalid_grant", "sign in again"), ("deleted_client", "Make a new one")])
def test_sign_in_that_ran_out(pretend, error, said):
    pretend.token_failure = 400, {"error": error, "error_description": "Secret title"}
    source = GoogleEvents(ACCOUNT, pretend.servers)
    assert source.read(*MONTHS).state is State.SIGN_IN
    assert said in source.problem


def test_calendar_that_is_gone_is_skipped(pretend):
    source = GoogleEvents(ACCOUNT, pretend.servers)
    source.read(*MONTHS)
    pretend.failures = [(404, {})]
    pretend.events = {"family@group": [[timed("b", "2026-12-24T09:00:00Z", "2026-12-24T10:00:00Z")]]}
    assert source.read(*MONTHS).count == 1


def refusal(reason, **more):
    return 403, {"error": {"code": 403, "errors": [{"reason": reason}], **more}}


@pytest.mark.parametrize(
    "answer",
    [refusal("requiredAccessLevel"), refusal("forbidden"), (403, {"error": {"status": "PERMISSION_DENIED"}})],
)
def test_calendar_that_shows_only_when_one_is_busy_is_skipped(pretend, answer):
    pretend.refused = {"family@group": answer}
    events = read(pretend, timed("a", "2026-12-24T09:00:00Z", "2026-12-24T10:00:00Z"))
    assert events.state is State.READY
    assert events.count == 1


def test_it_is_told_which_calendar_is_skipped(pretend):
    pretend.refused = {"family@group": refusal("requiredAccessLevel")}
    source = GoogleEvents(ACCOUNT, pretend.servers)
    source.read(*MONTHS)
    assert source.problem == "Google does not let sys-stat-widgets read the events of Family."
    pretend.refused["me@example.com"] = refusal("requiredAccessLevel")
    assert source.read(*MONTHS).state is State.FAILED  # rather than a day without events
    pretend.refused = {}
    assert source.read(*MONTHS).state is State.READY
    assert source.problem == ""


@pytest.mark.parametrize(
    ("answer", "state"),
    [
        *((refusal(r), State.FAILED) for r in ("rateLimitExceeded", "userRateLimitExceeded", "quotaExceeded", "new")),
        (refusal("forbidden", details=[{"reason": "RATE_LIMIT_EXCEEDED"}]), State.FAILED),
        (refusal("forbidden", details=[{"reason": "SERVICE_DISABLED"}]), State.FAILED),
        ((403, "not from the calendar"), State.FAILED),
        (refusal("insufficientPermissions"), State.SIGN_IN),
        (refusal("forbidden", details=[{"reason": "ACCESS_TOKEN_SCOPE_INSUFFICIENT"}]), State.SIGN_IN),
    ],
)
def test_other_refusals_are_not_about_one_calendar(pretend, answer, state):
    pretend.refused = {"family@group": answer}
    assert read(pretend).state is state


def test_no_connection(monkeypatch):
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    nowhere = Servers(*["http://127.0.0.1:1/x"] * 4)
    source = GoogleEvents(ACCOUNT, nowhere)
    assert source.read(*MONTHS).state is State.FAILED
    assert "can't be reached" in source.problem
    assert not revoke("refresh-1", nowhere)


def test_time_limits_and_closing(pretend, monkeypatch):
    pretend.gate.clear()
    monkeypatch.setattr(google, "_REQUEST_S", 0.3)
    source = GoogleEvents(ACCOUNT, pretend.servers)
    began = time.monotonic()
    assert source.read(*MONTHS).state is State.FAILED
    assert time.monotonic() - began < 5
    source.close()
    asked = len(pretend.asked)
    assert source.read(*MONTHS).state is State.FAILED
    assert len(pretend.asked) == asked


# --- the client file, and what is kept --------------------------------------------------------


def test_client_file():
    client = read_client(b"\xef\xbb\xbf" + FILE.encode())
    assert client == CLIENT  # and none of the addresses in it
    assert "123" not in repr(client)
    assert "made-up" not in repr(ACCOUNT) + repr(CLIENT)
    with pytest.raises(GoogleError, match="Desktop app"):
        read_client(json.dumps({"web": {"client_id": ID}}).encode())


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"{",
        b"[]",
        b"3",
        b"\xff\xfe",
        b"{}",
        b'{"installed": 3}',
        b'{"installed": {"client_id": "x"}}',
        b"[" * 100_000,
    ],
)
def test_other_files_are_refused(data):
    with pytest.raises(GoogleError, match="not a client file"):
        read_client(data)


def test_what_is_kept_can_only_be_read_by_this_user():
    vault = Vault()
    assert vault.load() is None
    vault.save(ACCOUNT)
    raw = paths.google_path().read_bytes()
    assert not any(s.encode() in raw for s in SECRETS)
    assert vault.load() == ACCOUNT
    assert [p.name for p in paths.data_dir().iterdir()] == ["google.dat"]
    paths.google_path().write_bytes(raw[:-9])
    assert vault.load() is None
    assert protect.unprotect(protect.protect(b"")) == b""


# --- signing in -------------------------------------------------------------------------------


class Browser:
    """Goes to the page it is shown and comes back with an answer."""

    def __init__(self, pretend, **answer):
        self.pretend, self.given = pretend, answer or {"code": "the-code"}
        self.pages, self.query = [], {}

    def __call__(self, url):
        self.query = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
        self.pretend.challenge = self.query["code_challenge"]
        threading.Thread(target=self.come_back, daemon=True).start()

    def come_back(self):
        self.go("/favicon.ico")
        self.go("/?" + urlencode({"code": "wrong", "state": "guessed"}))
        self.go("/?" + urlencode({"error": "access_denied"}))
        self.go("/?" + urlencode(self.given | {"state": self.query["state"]}))

    def go(self, path):
        try:
            with urllib.request.urlopen(self.query["redirect_uri"] + path, timeout=5) as answer:
                self.pages.append((answer.status, answer.read().decode()))
        except urllib.error.HTTPError as e:
            self.pages.append((e.code, ""))
            e.close()


def test_signing_in(pretend):
    browser = Browser(pretend)
    account = SignIn(CLIENT, browser, pretend.servers).run()
    assert account.refresh_token == "refresh-1"
    assert account.name == "me@example.com"
    assert [(c.name, c.chosen) for c in account.calendars] == [
        ("me@example.com", True),
        ("Birthdays", False),
        ("Family", True),
    ]
    assert browser.query["scope"].split() == list(SCOPES)
    assert all(scope.endswith(".readonly") for scope in SCOPES)
    assert browser.query["code_challenge_method"] == "S256"
    assert browser.query["redirect_uri"].startswith("http://127.0.0.1:")
    assert "made-up-secret" not in str(browser.query)
    assert [status for status, _ in browser.pages] == [404, 404, 404, 200]
    with pytest.raises(OSError, match="refused"):  # nobody listens any more
        urllib.request.urlopen(browser.query["redirect_uri"], timeout=5)


def test_signing_in_refused(pretend):
    with pytest.raises(GoogleError, match="canceled on Google's page"):
        SignIn(CLIENT, Browser(pretend, error="access_denied"), pretend.servers).run()
    assert "/token" not in pretend.paths()


def test_leaving_out_a_permission(pretend):
    pretend.scope = SCOPES[0]
    with pytest.raises(GoogleError, match="tick both boxes"):
        SignIn(CLIENT, Browser(pretend), pretend.servers).run()
    assert pretend.revoked == ["refresh-1"]


def test_api_that_is_not_turned_on(pretend):
    pretend.failures = [(403, {"error": {"status": "PERMISSION_DENIED", "details": [{"reason": "SERVICE_DISABLED"}]}})]
    with pytest.raises(GoogleError, match="not turned on"):
        SignIn(CLIENT, Browser(pretend), pretend.servers).run()
    assert pretend.revoked == ["refresh-1"]


def test_waiting_ends(pretend, monkeypatch):
    monkeypatch.setattr(google, "_SIGN_IN_S", 0.1)
    with pytest.raises(GoogleError, match="Nobody signed in"):
        SignIn(CLIENT, lambda _url: None, pretend.servers).run()


# --- the account in the app -------------------------------------------------------------------


@pytest.fixture
def service(qtbot):
    s = CalendarService(lambda _url: None, Outlooks)
    yield s
    s.close()


@pytest.fixture
def make(pretend, service):
    made = []

    def make(browser=None):
        made.append(GoogleAccount(service, browser or Browser(pretend), pretend.servers))
        return made[-1]

    yield make
    for account in made:
        account.close()


@pytest.fixture
def client_file(tmp_path):
    path = tmp_path / "client_secret_x.json"
    path.write_text(FILE)
    return path


def test_from_the_file_to_events_and_back(make, pretend, service, qtbot, client_file):
    account = make()
    assert account.status().link is Link.NO_CLIENT
    account.choose_client(client_file)
    assert account.status().link is Link.READY
    assert pretend.asked == []
    account.sign_in()
    assert account.status().link is Link.SIGNING_IN
    qtbot.waitUntil(lambda: account.status().link is Link.CONNECTED)
    assert list(service.feeds) == [Kind.GOOGLE]
    pretend.events = {"me@example.com": [[timed("a", "2026-12-24T18:00:00Z", "2026-12-24T19:00:00Z")]]}
    service.want(*MONTHS)
    qtbot.waitUntil(lambda: account.status().updated is not None)
    assert service.want(*MONTHS)[0].most == 1

    account.choose_calendar("me@example.com", False)
    assert service.feeds[Kind.GOOGLE].state is State.READING  # what was known is forgotten
    assert not Vault().load().calendars[0].chosen

    account.sign_out()
    assert account.status().link is Link.READY
    assert service.feeds == {}
    assert Vault().load() == Account(CLIENT)
    qtbot.waitUntil(lambda: pretend.revoked == ["refresh-1"])


def test_connection_lasts_and_asks_nothing_by_itself(make, pretend, service, qtbot):
    Vault().save(ACCOUNT)
    account = make()
    assert account.status().link is Link.CONNECTED
    qtbot.wait(400)
    assert pretend.asked == []
    service.want(*MONTHS)
    qtbot.waitUntil(lambda: account.status().updated is not None)
    qtbot.waitUntil(lambda: len(Vault().load().calendars) == 3)  # the list is kept up to date


def test_without_a_connection_nothing_is_asked(make, pretend, service, qtbot):
    make()
    service.want(*MONTHS)
    qtbot.wait(400)
    assert pretend.asked == []
    assert not paths.google_path().exists()


def test_expired_and_signed_in_again(make, pretend, service, qtbot):
    Vault().save(ACCOUNT)
    pretend.valid = set()
    account = make()
    service.want(*MONTHS)
    qtbot.waitUntil(lambda: account.status().link is Link.EXPIRED)
    asked = len(pretend.asked)
    service.want(*MONTHS, opened=True)
    qtbot.wait(400)
    assert len(pretend.asked) == asked  # not until the user has done something
    pretend.valid = {"refresh-1"}
    account.choose_calendar("me@example.com", False)
    account.sign_in()
    qtbot.waitUntil(lambda: account.status().link is Link.CONNECTED)
    assert not account.status().calendars[0].chosen  # as before


def test_cancel(make, pretend, qtbot, client_file):
    account = make(lambda _url: None)
    account.choose_client(client_file)
    account.sign_in()
    account.sign_in()  # once is enough
    account.cancel()
    assert account.status().link is Link.READY
    account = make(lambda _url: False)
    account.sign_in()
    qtbot.waitUntil(lambda: "browser" in account.status().problem)
    assert account.status().link is Link.READY


def test_google_that_was_not_told(make, pretend, qtbot):
    Vault().save(ACCOUNT)
    pretend.revoke_status = 503
    account = make()
    account.sign_out()
    qtbot.waitUntil(lambda: "could not tell Google" in account.status().problem)
    assert Vault().load() == Account(CLIENT)


def test_problems_with_files(make, tmp_path, client_file, monkeypatch):
    account = make()
    account.choose_client(tmp_path / "missing.json")
    assert "could not be opened" in account.status().problem
    account.choose_client(client_file)
    assert account.status().problem == ""
    paths.google_path().write_bytes(b"damaged")
    assert "can't be read" in make().status().problem

    def fail(_data):
        raise OSError("no")

    monkeypatch.setattr(protect, "protect", fail)
    monkeypatch.setattr("sys_stat_widgets.config._RETRY_S", 0)
    account.choose_client(client_file)
    assert "could not be saved" in account.status().problem


@pytest.fixture
def disk(monkeypatch):
    """Refuses to save as many times as it is told."""

    class Disk:
        refuses = 0

    save = Vault.save

    def once(vault, account):
        if Disk.refuses:
            Disk.refuses -= 1
            raise PermissionError("held by another program")
        save(vault, account)

    monkeypatch.setattr(Vault, "save", once)
    monkeypatch.setattr("sys_stat_widgets.config._RETRY_S", 0)
    return Disk


def test_file_that_is_held_for_a_moment(make, disk):
    Vault().save(ACCOUNT)
    account = make()
    disk.refuses = 2
    account.choose_calendar("me@example.com", False)
    assert not Vault().load().calendars[0].chosen
    assert account.status().problem == ""


def test_connection_that_still_holds_is_never_deleted(make, disk, qtbot, monkeypatch):
    monkeypatch.setattr("sys_stat_widgets.service._SAVE_AGAIN_MS", 50, raising=False)
    Vault().save(ACCOUNT)
    account = make()
    disk.refuses = 1000
    account.choose_calendar("me@example.com", False)
    assert Vault().load() == ACCOUNT  # as it was
    assert "could not be saved" in account.status().problem
    disk.refuses = 0
    qtbot.waitUntil(lambda: not Vault().load().calendars[0].chosen)  # by itself, later
    assert account.status().problem == ""


def test_unsaved_change_is_saved_at_the_end(make, disk):
    Vault().save(ACCOUNT)
    account = make()
    disk.refuses = 1000
    account.choose_calendar("me@example.com", False)
    disk.refuses = 0
    account.close()
    assert not Vault().load().calendars[0].chosen


def test_connection_that_ended_does_not_stay_on_disk(make, pretend, disk):
    Vault().save(ACCOUNT)
    account = make()
    disk.refuses = 1000
    account.sign_out()
    assert not paths.google_path().exists()
    disk.refuses = 0
    account.close()
    assert Vault().load() == Account(CLIENT)


def test_connection_that_can_not_be_opened_for_a_moment(make, monkeypatch):
    Vault().save(ACCOUNT)
    monkeypatch.setattr("sys_stat_widgets.config._RETRY_S", 0)
    read_bytes, refused = Path.read_bytes, []

    def held(path):
        if path == paths.google_path() and len(refused) < 2:
            refused.append(path)
            raise PermissionError("held by another program")
        return read_bytes(path)

    monkeypatch.setattr(Path, "read_bytes", held)
    assert make().status().link is Link.CONNECTED
