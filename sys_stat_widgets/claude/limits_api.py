"""The backup source for plan limits, and the only code that knows about the undocumented usage endpoint.

Imported only when it is needed, as it brings Python's encryption along.

The OAuth access token is only read, and only sent to ``USAGE_URL``. It never appears in a log
record or an exception message, so errors here are never logged with their original text.
"""

import http.client
import json
import logging
import math
import urllib.request
from datetime import UTC, datetime
from typing import TYPE_CHECKING
from urllib.error import HTTPError

from sys_stat_widgets.claude import store
from sys_stat_widgets.claude.models import LimitSnapshot

if TYPE_CHECKING:
    import sqlite3
    from collections.abc import Callable
    from pathlib import Path

USAGE_URL = "https://api.anthropic.com/api/oauth/usage"
BETA_HEADER = "oauth-2025-04-20"
USER_AGENT = "sys-stat-widgets"

_HOST = "https://api.anthropic.com/"
_NO_LOGIN = "No Claude login found"
_EXPIRED = "Claude Code's sign-in has expired; send it a message to renew it"
_OFFLINE = "Offline or unreachable"
_BAD_FORMAT = "Unexpected response format"

log = logging.getLogger(__name__)


class BackupError(Exception):
    """The backup source failed. The message is shown to the user and never contains the token."""


class SignInExpired(BackupError):
    """The access token is there, but too old. Claude Code renews it the next time it is used."""

    def __init__(self) -> None:
        super().__init__(_EXPIRED)


def _read_oauth(cred_path: Path) -> dict:
    """The ``claudeAiOauth`` object of the credentials file."""
    try:
        oauth = json.loads(cred_path.read_text(encoding="utf-8-sig"))["claudeAiOauth"]
    except OSError, ValueError, KeyError, TypeError:
        # "from None": a decode error carries the file's content, token included.
        raise BackupError(_NO_LOGIN) from None
    if not isinstance(oauth, dict):
        raise BackupError(_NO_LOGIN)
    return oauth


def read_token(cred_path: Path, now: datetime) -> str:
    """The current access token. Raises ``BackupError`` if there is none, ``SignInExpired`` if it is too old."""
    oauth = _read_oauth(cred_path)
    token = oauth.get("accessToken")
    # Anything but printable ASCII would make http.client raise an error that quotes the header.
    if not (isinstance(token, str) and token and all("!" <= c <= "~" for c in token)):
        raise BackupError(_NO_LOGIN)
    expires_ms = oauth.get("expiresAt")
    if isinstance(expires_ms, int | float) and expires_ms <= now.timestamp() * 1000:
        raise SignInExpired
    return token


def plan_name(cred_path: Path) -> str | None:
    """The plan from the credentials file, such as "Max plan", or None if it isn't there."""
    try:
        subscription = _read_oauth(cred_path).get("subscriptionType")
    except BackupError:
        return None
    if not (isinstance(subscription, str) and subscription):
        return None
    return f"{subscription.title()} plan"


def fetch_usage(token: str, timeout: float = 10, urlopen: Callable = urllib.request.urlopen) -> dict:
    """One GET of the usage endpoint. Raises urllib, socket or JSON errors as they come."""
    request = urllib.request.Request(
        USAGE_URL,
        headers={"anthropic-beta": BETA_HEADER, "User-Agent": USER_AGENT, "Accept": "application/json"},
    )
    # "Unredirected": urllib would otherwise repeat the token to wherever a redirect points.
    request.add_unredirected_header("Authorization", f"Bearer {token}")
    with urlopen(request, timeout=timeout) as response:
        return json.loads(response.read())


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_: object) -> None:
        return None


def reachable(timeout: float = 10, urlopen: Callable | None = None) -> bool:
    """Whether Anthropic answers, whatever it says. Takes the same way as ``fetch_usage``, without the sign-in."""
    request = urllib.request.Request(_HOST, headers={"User-Agent": USER_AGENT}, method="HEAD")
    try:
        with (urlopen or urllib.request.build_opener(_NoRedirect).open)(request, timeout=timeout):
            return True
    except HTTPError as e:
        e.close()
        return True
    except OSError, http.client.HTTPException:
        return False


def _parse_window(name: str, value: object, now: datetime) -> LimitSnapshot | None:
    """A window has a numeric ``utilization`` (0-100) and a ``resets_at`` that is a time or null."""
    if not isinstance(value, dict) or "resets_at" not in value:
        return None
    used = value.get("utilization")
    if isinstance(used, bool) or not isinstance(used, int | float) or not math.isfinite(used):
        return None
    resets_at = value["resets_at"]
    if resets_at is not None:
        try:
            resets_at = datetime.fromisoformat(resets_at)
            if resets_at.utcoffset() is None:
                return None
            resets_at = resets_at.astimezone(UTC)
        except TypeError, ValueError, OverflowError:
            return None
    return LimitSnapshot(name, float(used), resets_at, now, "api")


def parse_usage(payload: dict, now: datetime) -> list[LimitSnapshot]:
    """Every limit window in the response. Raises ``BackupError`` if both main windows are missing."""
    items = payload.items() if isinstance(payload, dict) else ()
    snaps = [snap for name, value in items if (snap := _parse_window(name, value, now))]
    if not {"five_hour", "seven_day"} & {s.window for s in snaps}:
        raise BackupError(_BAD_FORMAT)
    return snaps


def _http_message(code: int) -> str:
    if code in (401, 403):
        return f"Login rejected (HTTP {code})"
    if code == 429:
        return "Rate limited (HTTP 429)"
    return f"Server error (HTTP {code})"


def poll(
    conn: sqlite3.Connection, cred_path: Path, now: datetime, fetch: Callable[[str], dict] = fetch_usage
) -> list[LimitSnapshot]:
    """Read the limits once and record how it went. On failure returns [] and leaves saved data alone.

    An expired sign-in is recorded too, and then raised as ``SignInExpired``, as something can be done about it.
    """
    expired = None
    try:
        snaps = parse_usage(fetch(read_token(cred_path, now)), now)
    except SignInExpired as e:
        error, expired = str(e), e
    except BackupError as e:
        error = str(e)
    except HTTPError as e:  # before OSError, which it subclasses
        error = _http_message(e.code)
    except OSError, http.client.HTTPException:
        error = _OFFLINE
    except ValueError:
        error = _BAD_FORMAT
    else:
        store.save_limit_snapshots(conn, snaps)
        store.record_api_status(conn, now, None)
        return snaps
    log.warning("Backup source failed: %s", error)
    store.record_api_status(conn, now, error)
    if expired is not None:
        raise expired
    return []
