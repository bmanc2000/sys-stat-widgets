"""Events from Google Calendar, read-only. No Qt, and nothing but the standard library.

The user makes the OAuth client in their own Google account. Signing in happens on Google's page in the browser, which
sends its answer to an address on this PC (OAuth 2.0 for installed apps, with PKCE). As of December 2026:
https://developers.google.com/identity/protocols/oauth2/native-app and
https://developers.google.com/workspace/calendar/api/v3/reference

Nothing here logs or prints clients, tokens, codes, addresses or anything of an event.
"""

import base64
import contextlib
import hashlib
import hmac
import html
import json
import logging
import secrets
import socket
import threading
import time
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from datetime import time as clock_time
from typing import TYPE_CHECKING, override
from urllib.parse import parse_qs, quote, urlencode, urlsplit

from winfo import paths
from winfo.config import retry
from winfo.events import CalendarEvent, Events, State
from winfo.win32 import localtime, protect

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

log = logging.getLogger(__name__)

# The narrowest that let an app list the calendars and read their events.
SCOPES = (
    "https://www.googleapis.com/auth/calendar.calendarlist.readonly",
    "https://www.googleapis.com/auth/calendar.events.readonly",
)
_REQUEST_S = 15  # without an answer
_READ_S = 60  # for all requests of one read
_SIGN_IN_S = 10 * 60  # for the user, in the browser
_LARGEST_ANSWER = 20 * 1024 * 1024
_LARGEST_CLIENT_FILE = 64 * 1024
_PAGE = 2500  # events, the most Google gives at once
_MOST_PAGES = 4  # of one calendar
_LIST_AGAIN_S = 3600
_LONGEST_WAIT_S = 24 * 3600
_KINDS_OF_EVENT = ("default", "birthday", "focusTime", "fromGmail", "outOfOffice")  # not where somebody works
_EVENT_FIELDS = (
    "nextPageToken,items(status,summary,visibility,start(date,dateTime),end(date,dateTime),"
    "attendees(self,responseStatus))"
)


@dataclass(frozen=True, slots=True)
class Servers:
    """Google's addresses. They are never taken from the client file, which could name others."""

    sign_in: str = "https://accounts.google.com/o/oauth2/v2/auth"
    token: str = "https://oauth2.googleapis.com/token"
    revoke: str = "https://oauth2.googleapis.com/revoke"
    api: str = "https://www.googleapis.com/calendar/v3"


GOOGLE = Servers()


class GoogleError(Exception):
    """Something the user can be told, in ``str()``. Never holds anything secret or private."""


class SignInNeededError(GoogleError):
    """Google does not accept the sign-in any more."""


class CanceledError(GoogleError):
    """By the user, or because winfo ends."""


# --- what is kept -----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Client:
    """What Google calls an OAuth client: the identity of the user's own copy of winfo."""

    id: str = field(repr=False)
    secret: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class Calendar:
    id: str = field(repr=False)
    name: str = field(repr=False)
    chosen: bool = True


@dataclass(frozen=True, slots=True)
class Account:
    """All that is kept of the connection. Without a refresh token winfo is not signed in."""

    client: Client
    refresh_token: str = field(default="", repr=False)
    name: str = field(default="", repr=False)  # its address
    calendars: tuple[Calendar, ...] = ()

    @property
    def signed_in(self) -> bool:
        return bool(self.refresh_token)

    def signed_out(self) -> Account:
        return Account(self.client)


def read_client(data: bytes) -> Client:
    """The client in the file that Google gives to download. Raises ``GoogleError``."""
    try:
        content = json.loads(data.decode("utf-8-sig"))
        if "web" in content and "installed" not in content:
            raise GoogleError('This client is for a website. Make one of the type "Desktop app".')
        client = Client(content["installed"]["client_id"], content["installed"].get("client_secret", ""))
        good = isinstance(client.id, str) and isinstance(client.secret, str) and client.id.isascii()
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError) as e:
        raise GoogleError("This is not a client file from Google.") from e
    if not good or not client.id.endswith(".apps.googleusercontent.com"):
        raise GoogleError("This is not a client file from Google.")
    return client


def read_client_file(path: Path) -> Client:
    try:
        with path.open("rb") as f:
            data = f.read(_LARGEST_CLIENT_FILE + 1)
    except OSError as e:
        raise GoogleError("The file could not be opened.") from e
    if len(data) > _LARGEST_CLIENT_FILE:
        raise GoogleError("This is not a client file from Google.")
    return read_client(data)


class Vault:
    """Keeps the account in a file that only this Windows user can read."""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path or paths.google_path()

    def load(self) -> Account | None:
        try:
            raw = json.loads(protect.unprotect(retry(self._path.read_bytes)))
            return Account(
                Client(raw["client"]["id"], raw["client"]["secret"]),
                raw["refresh_token"],
                raw["name"],
                tuple(Calendar(c["id"], c["name"], c["chosen"]) for c in raw["calendars"]),
            )
        except FileNotFoundError:
            return None
        except (OSError, ValueError, KeyError, TypeError) as e:  # another user's, or damaged
            log.warning("The connection to Google can't be read (%s)", type(e).__name__)
            return None

    def save(self, account: Account) -> None:
        """Raises ``OSError``."""
        content = {
            "client": {"id": account.client.id, "secret": account.client.secret},
            "refresh_token": account.refresh_token,
            "name": account.name,
            "calendars": [{"id": c.id, "name": c.name, "chosen": c.chosen} for c in account.calendars],
        }
        temporary = self._path.with_name(self._path.name + ".tmp")
        try:
            temporary.write_bytes(protect.protect(json.dumps(content).encode()))
            temporary.replace(self._path)
        except OSError:
            with contextlib.suppress(OSError):
                temporary.unlink(missing_ok=True)
            raise


# --- requests ---------------------------------------------------------------------------------


class _HttpError(GoogleError):
    def __init__(self, status: int, reason: str, wait: float = 0) -> None:
        """``wait``: seconds Google wants to be left alone."""
        super().__init__(f"Google answered with an error ({status}).")
        self.status, self.reason, self.wait = status, reason, wait


class Web:
    """Requests to Google, with limits on time and size. ``close`` ends what is going on, from any thread."""

    def __init__(self) -> None:
        self.closed = threading.Event()

    def close(self) -> None:
        self.closed.set()

    def check(self) -> None:
        if self.closed.is_set():
            raise CanceledError("Canceled.")

    def get(self, url: str, token: str, until: float) -> dict:
        return self._ask(url, None, {"Authorization": f"Bearer {token}"}, until)

    def post(self, url: str, form: dict[str, str]) -> dict:
        kind = {"Content-Type": "application/x-www-form-urlencoded"}
        return self._ask(url, urlencode(form).encode(), kind, time.monotonic() + 2 * _REQUEST_S)

    def _ask(self, url: str, data: bytes | None, headers: dict[str, str], until: float) -> dict:
        # Imported when needed: they take some megabytes, which only those pay who connect Google.
        import http.client
        import urllib.error
        import urllib.request

        class NoRedirects(urllib.request.HTTPRedirectHandler):
            """They would take the token along to another address."""

            @override
            def redirect_request(self, *_: object) -> None:
                return None

        self.check()
        request = urllib.request.Request(url, data, {**headers, "User-Agent": "winfo"})
        try:
            limit = max(min(_REQUEST_S, until - time.monotonic()), 0.1)
            with urllib.request.build_opener(NoRedirects).open(request, timeout=limit) as answer:
                body = self._body(answer, until)
        except urllib.error.HTTPError as e:
            with e:
                reason = _reason(e)
            raise _HttpError(e.code, reason, _wait(e.headers.get("Retry-After"))) from None
        except (OSError, http.client.HTTPException) as e:  # URLError and timeouts are among them
            self.check()
            log.info("Google can't be reached (%s)", type(getattr(e, "reason", e)).__name__)
            raise GoogleError("Google can't be reached now.") from None
        try:
            content = json.loads(body) if body.strip() else {}
        except ValueError, RecursionError:
            content = None
        if not isinstance(content, dict):
            raise GoogleError("Google's answer could not be understood.")
        return content

    def _body(self, answer: object, until: float) -> bytes:
        parts, size = [], 0
        while part := answer.read1(65536):
            self.check()
            size += len(part)
            if size > _LARGEST_ANSWER or time.monotonic() > until:
                raise GoogleError("Google's answer took too long.")
            parts.append(part)
        return b"".join(parts)


def _reason(answer: object) -> str:
    """Google's word for what went wrong, such as ``invalid_grant``."""
    try:
        error = json.loads(answer.read(65536))["error"]
        if isinstance(error, dict):
            # The details are the more exact: "forbidden" can come with an API that is not turned on.
            details = [d.get("reason") for d in (*error.get("details", ()), *error.get("errors", ()))]
            error = next((d for d in details if d), error.get("status"))
    except OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError:
        return ""
    # Only a plain word: anything else could quote what was sent.
    return error if isinstance(error, str) and len(error) < 60 and error.replace("_", "").isalnum() else ""


def _wait(retry_after: str | None) -> float:
    """Seconds, from a number of them or a moment. No longer than a day, whatever is asked."""
    text = (retry_after or "").strip()
    if text.isascii() and text.isdigit():
        return min(int(text), _LONGEST_WAIT_S)
    from email.utils import parsedate_to_datetime

    try:
        moment = parsedate_to_datetime(text)
        return min(max((moment - datetime.now(moment.tzinfo or UTC)).total_seconds(), 0), _LONGEST_WAIT_S)
    except ValueError, TypeError, OverflowError:
        return 0


_CLIENT_GONE = {"invalid_client", "deleted_client", "unauthorized_client", "disabled_client", "org_internal"}
_NOT_ENABLED = {"accessNotConfigured", "SERVICE_DISABLED"}
_NO_PERMISSION = {"insufficientPermissions", "ACCESS_TOKEN_SCOPE_INSUFFICIENT"}
# A 403 about one calendar, such as one of which the user may only see when its owner is busy. Any other is about the
# whole connection, such as too many requests, also one with a reason that is not known here.
_CLOSED_CALENDAR = {"requiredAccessLevel", "forbidden", "PERMISSION_DENIED"}


def explained(error: GoogleError) -> GoogleError:
    """In words that help the user, where the cause is known."""
    if not isinstance(error, _HttpError):
        return error
    if error.reason in _CLIENT_GONE:
        return SignInNeededError("Google does not know this client any more. Make a new one and choose its file.")
    if error.reason == "invalid_grant" or error.reason in _NO_PERMISSION or error.status == 401:
        return SignInNeededError("Google needs you to sign in again.")
    if error.reason in _NOT_ENABLED:
        return GoogleError("The Google Calendar API is not turned on for this client. See the setup steps.")
    return error


# --- signing in -------------------------------------------------------------------------------


class SignIn:
    """One attempt. ``run`` takes as long as the user does; ``cancel`` ends it from another thread."""

    def __init__(self, client: Client, show_page: Callable[[str], object], servers: Servers = GOOGLE) -> None:
        self._client, self._show_page, self._servers = client, show_page, servers
        self._web = Web()

    def cancel(self) -> None:
        self._web.close()

    def run(self) -> Account:
        """Raises ``GoogleError``."""
        try:
            verifier = secrets.token_urlsafe(64)
            digest = hashlib.sha256(verifier.encode()).digest()
            with _Listener() as listener:
                query = {
                    "client_id": self._client.id,
                    "redirect_uri": listener.address,
                    "response_type": "code",
                    "scope": " ".join(SCOPES),
                    "code_challenge": base64.urlsafe_b64encode(digest).rstrip(b"=").decode(),
                    "code_challenge_method": "S256",
                    "state": listener.state,
                }
                self._show_page(f"{self._servers.sign_in}?{urlencode(query)}")
                code = listener.wait(self._web)
                address = listener.address
            return self._account(self._trade(code, verifier, address))
        except _HttpError as e:
            raise explained(e) from None

    def _trade(self, code: str, verifier: str, address: str) -> dict:
        form = {
            "client_id": self._client.id,
            "client_secret": self._client.secret,
            "code": code,
            "code_verifier": verifier,
            "grant_type": "authorization_code",
            "redirect_uri": address,
        }
        answer = self._web.post(self._servers.token, {k: v for k, v in form.items() if v})
        refresh, access = answer.get("refresh_token"), answer.get("access_token")
        if not isinstance(refresh, str) or not refresh or not isinstance(access, str) or not access:
            raise GoogleError("Google's answer could not be understood.")
        if not set(SCOPES) <= set(str(answer.get("scope", "")).split()):  # the user can leave out some
            revoke(refresh, self._servers)
            raise GoogleError("winfo needs both permissions. Connect again and tick both boxes on Google's page.")
        return answer

    def _account(self, answer: dict) -> Account:
        session = _Session(self._client, answer["refresh_token"], self._servers, self._web)
        session.accept(answer)
        try:
            name, calendars = session.calendars((), time.monotonic() + _READ_S)
        except GoogleError:
            revoke(answer["refresh_token"], self._servers)  # nobody would know of it
            raise
        return Account(self._client, answer["refresh_token"], name, calendars)


class _Listener:
    """Waits on this PC, and only for this PC, for the browser to come back from Google's page."""

    def __init__(self) -> None:
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        self.state = secrets.token_urlsafe(32)
        self._found = threading.Event()
        self._code = self._refused = ""
        listener = self

        class Server(ThreadingHTTPServer):
            allow_reuse_address = False  # on Windows that would let another program take the port over
            daemon_threads = True

            @override
            def server_bind(self) -> None:
                self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                socket_name = self.server_address
                self.socket.bind(socket_name)
                self.server_address = self.socket.getsockname()
                self.server_name, self.server_port = self.server_address[:2]

            @override
            def handle_error(self, *_: object) -> None:
                """A browser that hangs up is nothing to print."""

        class Handler(BaseHTTPRequestHandler):
            timeout = 10

            def do_GET(self) -> None:
                listener.answer(self)

            @override
            def log_message(self, *_: object) -> None:
                """The address holds the code."""

        self._server = Server(("127.0.0.1", 0), Handler)
        self._server.timeout = 0.2
        self.address = f"http://127.0.0.1:{self._server.server_port}"

    def __enter__(self) -> _Listener:
        return self

    def __exit__(self, *_: object) -> None:
        self._server.server_close()

    def wait(self, web: Web) -> str:
        until = time.monotonic() + _SIGN_IN_S
        while not self._found.is_set():
            web.check()
            if time.monotonic() > until:
                raise GoogleError("Nobody signed in for ten minutes. Try again.")
            self._server.handle_request()
        time.sleep(0.1)  # for the page that says so to reach the browser
        if self._refused == "access_denied":
            raise GoogleError("The sign-in was canceled on Google's page.")
        if self._refused:
            raise GoogleError("Google did not allow the sign-in.")
        return self._code

    def answer(self, request: object) -> None:
        """Only what Google sends counts, which knows the state. Another program or page can't end the wait."""
        parts = urlsplit(request.path)
        query = parse_qs(parts.query)
        state, code, error = (query.get(k, [""])[0] for k in ("state", "code", "error"))
        right = hmac.compare_digest(state.encode(), self.state.encode())
        if parts.path != "/" or not right or not (code or error) or self._found.is_set():
            _send(request, 404, "Nothing here", "This page is only used while winfo signs in.")
            return
        if code:
            _send(request, 200, "winfo is signing in", "You can close this page and go back to winfo.")
        else:
            _send(request, 200, "Not connected", "winfo was not given access. You can close this page.")
        self._code, self._refused = code, "" if code else error
        self._found.set()


def _send(request: object, status: int, title: str, text: str) -> None:
    page = (
        f"<!DOCTYPE html><html lang=en><meta charset=utf-8><title>{html.escape(title)}</title>"
        "<style>body{font:16px 'Segoe UI',sans-serif;color-scheme:light dark;margin:15vh auto;max-width:30em}</style>"
        f"<h1>{html.escape(title)}</h1><p>{html.escape(text)}</p></html>"
    ).encode()
    request.send_response(status)
    for name, value in (
        ("Content-Type", "text/html; charset=utf-8"),
        ("Content-Length", str(len(page))),
        ("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'"),
        ("Referrer-Policy", "no-referrer"),
        ("Cache-Control", "no-store"),
        ("Connection", "close"),
    ):
        request.send_header(name, value)
    request.end_headers()
    request.wfile.write(page)


def revoke(token: str, servers: Servers = GOOGLE) -> bool:
    """Have Google forget the sign-in. Whether it did, or had already."""
    try:
        Web().post(servers.revoke, {"token": token})
    except _HttpError as e:
        return e.reason in {"invalid_token", "invalid_grant"}
    except GoogleError:
        return False
    return True


# --- reading ----------------------------------------------------------------------------------


class _Session:
    """Signed-in requests. The access token lasts an hour and lives in memory only."""

    def __init__(self, client: Client, refresh_token: str, servers: Servers, web: Web) -> None:
        self._client, self._servers, self._web = client, servers, web
        self.refresh_token = refresh_token
        self._token, self._good_until = "", 0.0

    def accept(self, answer: dict) -> None:
        token, seconds = answer.get("access_token"), answer.get("expires_in", 0)
        if not isinstance(token, str) or not token:
            raise GoogleError("Google's answer could not be understood.")
        self._token = token
        self._good_until = time.monotonic() + (seconds if isinstance(seconds, int | float) else 0) - 60

    def _refresh(self) -> None:
        form = {
            "client_id": self._client.id,
            "client_secret": self._client.secret,
            "grant_type": "refresh_token",
            "refresh_token": self.refresh_token,
        }
        self.accept(self._web.post(self._servers.token, {k: v for k, v in form.items() if v}))

    def _get(self, path: str, query: dict[str, object], until: float) -> dict:
        url = f"{self._servers.api}/{path}?{urlencode(query, doseq=True)}"
        if not self._token or time.monotonic() > self._good_until:
            self._refresh()
        try:
            return self._web.get(url, self._token, until)
        except _HttpError as e:
            if e.status != 401:
                raise
        self._refresh()  # once: the token was taken back before its time
        return self._web.get(url, self._token, until)

    def _pages(self, path: str, query: dict[str, object], until: float, most: int) -> tuple[list[dict], bool]:
        """The items of all pages, and whether there were more than ``most`` pages."""
        items: list[dict] = []
        page = ""
        for _ in range(most):
            answer = self._get(path, {**query, **({"pageToken": page} if page else {})}, until)
            items += [i for i in answer.get("items", ()) if isinstance(i, dict)]
            page = answer.get("nextPageToken", "")
            if not page:
                return items, False
        return items, True

    def calendars(self, before: tuple[Calendar, ...], until: float) -> tuple[str, tuple[Calendar, ...]]:
        """The account's name and calendars. New ones are chosen if they are shown on Google's own page."""
        fields = "nextPageToken,items(id,summary,summaryOverride,primary,selected,deleted)"
        items, _ = self._pages("users/me/calendarList", {"maxResults": 250, "fields": fields}, until, 10)
        items = [i for i in items if isinstance(i.get("id"), str) and not i.get("deleted")]
        items.sort(key=lambda i: (not i.get("primary"), _name(i).casefold()))
        chosen = {c.id: c.chosen for c in before}
        name = next((i["id"] for i in items if i.get("primary")), "")
        return name, tuple(
            Calendar(i["id"], _name(i), chosen.get(i["id"], bool(i.get("primary") or i.get("selected")))) for i in items
        )

    def events(self, calendar: Calendar, first: date, after: date, until: float) -> tuple[list[CalendarEvent], bool]:
        query = {
            "singleEvents": "true",  # recurring ones one by one
            "orderBy": "startTime",
            "showDeleted": "false",
            "timeMin": _midnight(first),
            "timeMax": _midnight(after),
            "maxResults": _PAGE,
            "maxAttendees": 1,  # which is the user, if invited
            "eventTypes": _KINDS_OF_EVENT,
            "fields": _EVENT_FIELDS,
        }
        items, more = self._pages(f"calendars/{quote(calendar.id, safe='')}/events", query, until, _MOST_PAGES)
        return [e for e in (_event(i, calendar.name) for i in items) if e is not None], more


def _name(item: dict) -> str:
    return str(item.get("summaryOverride") or item.get("summary") or item["id"])


def _midnight(day: date) -> str:
    return localtime.to_utc(datetime.combine(day, clock_time())).strftime("%Y-%m-%dT%H:%M:%SZ")


def _event(item: dict, calendar: str) -> CalendarEvent | None:
    """One that is canceled, declined or not understood is left out."""
    try:
        if item.get("status") == "cancelled":
            return None
        if any(a.get("self") and a.get("responseStatus") == "declined" for a in item.get("attendees", ())):
            return None
        all_day = "date" in item["start"]
        start, end = _moment(item["start"]), _moment(item["end"])
    except KeyError, ValueError, TypeError, AttributeError, OSError:
        return None
    title = str(item.get("summary") or "").strip() or "(No title)"
    if item.get("visibility") in ("private", "confidential"):
        title = "Private"
    return CalendarEvent(title, start, max(start, end), all_day, calendar)


def _moment(at: dict) -> datetime:
    if "date" in at:  # the day itself, wherever one is
        return datetime.combine(date.fromisoformat(at["date"]), clock_time())
    moment = datetime.fromisoformat(at["dateTime"])
    if moment.tzinfo is None:
        raise ValueError("no time zone")
    return localtime.from_utc(moment.astimezone(UTC).replace(tzinfo=None))


def _closed(names: list[str]) -> str:
    return f"Google does not let winfo read the events of {', '.join(names)}."


class GoogleEvents:
    """The chosen calendars of one account, as an ``EventSource``."""

    def __init__(self, account: Account, servers: Servers = GOOGLE) -> None:
        self._lock = threading.Lock()
        self._account = account
        self._web = Web()
        self._session = _Session(account.client, account.refresh_token, servers, self._web)
        self._listed_at: float | None = None
        self.problem = ""  # why the last read failed

    @property
    def account(self) -> Account:
        """With the calendars as they were found last."""
        with self._lock:
            return self._account

    def choose(self, calendar_id: str, on: bool) -> Account:
        with self._lock:
            calendars = tuple(replace(c, chosen=on) if c.id == calendar_id else c for c in self._account.calendars)
            self._account = replace(self._account, calendars=calendars)
            return self._account

    def read(self, first: date, after: date) -> Events:
        until = time.monotonic() + _READ_S
        try:
            result, refused = self._read_all(first, after, until)
        except GoogleError as e:
            problem = explained(e)
            self.problem = str(problem)
            if not isinstance(e, CanceledError):
                log.info("Reading from Google failed (%s)", getattr(e, "status", type(e).__name__))
            state = State.SIGN_IN if isinstance(problem, SignInNeededError) else State.FAILED
            return Events(state, first, after, wait=getattr(e, "wait", 0))
        self.problem = _closed(refused) if refused else ""
        return result

    def _read_all(self, first: date, after: date, until: float) -> tuple[Events, list[str]]:
        """The events, and the names of the chosen calendars that Google does not show."""
        if self._listed_at is None or time.monotonic() - self._listed_at > _LIST_AGAIN_S:
            name, calendars = self._session.calendars(self.account.calendars, until)
            with self._lock:  # one could have been turned off or on meanwhile
                chosen = {c.id: c.chosen for c in self._account.calendars}
                calendars = tuple(replace(c, chosen=chosen.get(c.id, c.chosen)) for c in calendars)
                self._account = replace(self._account, name=name, calendars=calendars)
            self._listed_at = time.monotonic()
        found: list[CalendarEvent] = []
        ends: list[datetime] = []
        refused: list[str] = []
        answered = False
        for calendar in self.account.calendars:
            if not calendar.chosen:
                continue
            if time.monotonic() > until:
                raise GoogleError("Google's answer took too long.")
            try:
                events, more = self._session.events(calendar, first, after, until)
            except _HttpError as e:
                if e.status == 403 and e.reason in _CLOSED_CALENDAR:
                    refused.append(calendar.name)
                    continue
                if e.status not in (404, 410):
                    raise
                self._listed_at = None  # it is gone, so look again next time
                continue
            answered = True
            found += events
            if more and events:
                ends.append(events[-1].start)
        if refused and not answered:
            raise GoogleError(_closed(refused))
        return Events(State.READY, first, after, tuple(found), until=min(ends, default=None)), refused

    def close(self) -> None:
        self._web.close()
