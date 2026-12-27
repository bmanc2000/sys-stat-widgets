"""Tests for the backup limits source. No test touches the network or the real profile."""

import contextlib
import http.client
import io
import json
import logging
import urllib.request
from datetime import UTC, datetime
from email.message import Message
from pathlib import Path
from urllib.error import HTTPError, URLError

import pytest

from sys_stat_widgets.claude import store
from sys_stat_widgets.claude.limits_api import (
    BETA_HEADER,
    USAGE_URL,
    BackupError,
    SignInExpired,
    fetch_usage,
    parse_usage,
    plan_name,
    poll,
    reachable,
    read_token,
)
from sys_stat_widgets.claude.models import LimitSnapshot

FIXTURES = Path(__file__).parents[1] / "fixtures" / "claude"
NOW = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)
SECRET = "sk-secret-XYZ"


def load(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def cred(kind):
    return FIXTURES / f"credentials_{kind}.json"


def write_cred(tmp_path, content):
    p = tmp_path / ".credentials.json"
    p.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8")
    return p


def oauth(**kwargs):
    return {"claudeAiOauth": {"accessToken": SECRET, "expiresAt": 1830000000000} | kwargs}


def http_error(code):
    return HTTPError(USAGE_URL, code, "body text", Message(), io.BytesIO(b"response body"))


def raising(exc):
    def fetch(token):
        raise exc

    return fetch


@pytest.fixture
def conn(tmp_path):
    c = store.connect(tmp_path / "usage.db")
    yield c
    c.close()


def test_parse_ok():
    snaps = parse_usage(load("api_usage_ok.json"), NOW)
    assert {s.window: s.used_pct for s in snaps} == {"five_hour": 0.0, "seven_day": 80.0}
    assert all(s.source == "api" and s.captured_at == NOW for s in snaps)
    assert snaps[1].resets_at == datetime(2026, 12, 24, 8, 0, tzinfo=UTC)


def test_parse_skips_null_windows_and_non_windows():
    windows = {s.window for s in parse_usage(load("api_usage_ok.json"), NOW)}
    assert not windows & {"seven_day_opus", "tangelo", "extra_usage", "limits", "meter", "spend"}


def test_parse_null_resets_at_is_a_window():
    [snap] = parse_usage({"five_hour": {"utilization": 3, "resets_at": None}}, NOW)
    assert (snap.used_pct, snap.resets_at) == (3.0, None)


@pytest.mark.parametrize(
    "window",
    [
        {"utilization": True, "resets_at": None},
        {"utilization": "5", "resets_at": None},
        {"utilization": float("nan"), "resets_at": None},
        {"utilization": 5.0, "resets_at": "soon"},
        {"utilization": 5.0, "resets_at": "2026-12-24T08:00:00"},
        {"utilization": 5.0, "resets_at": 1798000000},
    ],
)
def test_parse_skips_malformed_window(window):
    snaps = parse_usage({"five_hour": window, "seven_day": {"utilization": 1.0, "resets_at": None}}, NOW)
    assert [s.window for s in snaps] == ["seven_day"]


@pytest.mark.parametrize(
    "payload",
    [load("api_usage_renamed.json"), {}, [], None, {"other": {"utilization": 1.0, "resets_at": None}}],
)
def test_parse_bad_shape_raises(payload):
    with pytest.raises(BackupError, match="Unexpected response format"):
        parse_usage(payload, NOW)


def test_read_token_ok():
    assert read_token(cred("ok"), NOW) == "sk-test-fake"


def test_read_token_expired():
    with pytest.raises(SignInExpired, match="Claude Code's sign-in has expired; send it a message to renew it"):
        read_token(cred("expired"), NOW)


def test_read_token_missing(tmp_path):
    with pytest.raises(BackupError, match="No Claude login found"):
        read_token(tmp_path / "nope.json", NOW)


@pytest.mark.parametrize(
    "content",
    [
        "{not json " + SECRET,
        "[]",
        {},
        {"claudeAiOauth": None},
        {"claudeAiOauth": {}},
        oauth(accessToken=""),
        oauth(accessToken=5),
        oauth(accessToken=SECRET + "\nX-Evil: 1"),
        oauth(accessToken=SECRET + "\u2603"),
    ],
)
def test_read_token_malformed(tmp_path, content):
    with pytest.raises(BackupError) as info:
        read_token(write_cred(tmp_path, content), NOW)
    assert str(info.value) == "No Claude login found"
    assert info.value.__cause__ is None
    assert info.value.__suppress_context__ or info.value.__context__ is None


def test_plan_name(tmp_path):
    assert plan_name(cred("ok")) == "Max plan"
    assert plan_name(write_cred(tmp_path, oauth(subscriptionType="team"))) == "Team plan"
    assert plan_name(write_cred(tmp_path, oauth(subscriptionType="pro"))) == "Pro plan"
    assert plan_name(write_cred(tmp_path, oauth())) is None
    assert plan_name(write_cred(tmp_path, "nonsense")) is None
    assert plan_name(tmp_path / "nope.json") is None


def test_fetch_sends_headers():
    seen = []

    def urlopen(request, timeout):
        seen.append((request, timeout))
        return io.BytesIO(b'{"five_hour": null}')

    assert fetch_usage("tok", urlopen=urlopen) == {"five_hour": None}
    [(request, timeout)] = seen
    assert request.full_url == USAGE_URL == "https://api.anthropic.com/api/oauth/usage"
    assert request.get_method() == "GET"
    assert timeout == 10
    assert {k.lower(): v for k, v in request.header_items()} == {
        "authorization": "Bearer tok",
        "anthropic-beta": BETA_HEADER,
        "user-agent": "sys-stat-widgets",
        "accept": "application/json",
    }


def test_token_not_forwarded_on_redirect():
    seen = []

    def urlopen(request, timeout):
        seen.append(request)
        return io.BytesIO(b"{}")

    fetch_usage(SECRET, urlopen=urlopen)
    redirected = urllib.request.HTTPRedirectHandler().redirect_request(
        seen[0], None, 302, "Found", Message(), "https://example.invalid/"
    )
    assert not any(SECRET in v for _, v in redirected.header_items())


def test_reachable_is_any_answer_and_no_token_is_sent():
    seen = []

    def answer(request, timeout):
        seen.append(request)
        return io.BytesIO(b"")

    assert reachable(urlopen=answer)
    assert seen[0].host == "api.anthropic.com"
    assert {name.lower() for name, _ in seen[0].header_items()} == {"user-agent"}
    for code in (302, 401, 404, 500):
        assert reachable(urlopen=lambda *_, code=code, **__: raise_(http_error(code)))
    for error in (URLError("x"), TimeoutError(), http.client.BadStatusLine("x")):
        assert not reachable(urlopen=lambda *_, error=error, **__: raise_(error))


def raise_(error):
    raise error


def test_poll_success_saves_snapshots_and_status(conn):
    snaps = poll(conn, cred("ok"), NOW, fetch=lambda token: load("api_usage_ok.json"))
    assert {s.window for s in snaps} == {"five_hour", "seven_day"}
    assert set(store.latest_limits(conn)) == {"five_hour", "seven_day"}
    status = store.get_api_status(conn)
    assert (status.last_attempt, status.last_success, status.last_error) == (NOW, NOW, None)


@pytest.mark.parametrize(
    "exc,msg",
    [
        (http_error(401), "Login rejected (HTTP 401)"),
        (http_error(403), "Login rejected (HTTP 403)"),
        (http_error(429), "Rate limited (HTTP 429)"),
        (http_error(500), "Server error (HTTP 500)"),
        (URLError("x"), "Offline or unreachable"),
        (TimeoutError(), "Offline or unreachable"),
        (ConnectionResetError(), "Offline or unreachable"),
        (http.client.IncompleteRead(b"partial"), "Offline or unreachable"),
        (json.JSONDecodeError("bad", "doc", 0), "Unexpected response format"),
        (ValueError("bad"), "Unexpected response format"),
    ],
)
def test_poll_records_error_and_keeps_data(conn, exc, msg):
    old = LimitSnapshot("five_hour", 42.0, None, NOW, "statusline")
    store.save_limit_snapshots(conn, [old])
    assert poll(conn, cred("ok"), NOW, fetch=raising(exc)) == []
    assert store.get_api_status(conn).last_error == msg
    assert store.latest_limits(conn) == {"five_hour": old}


def test_poll_records_an_expired_sign_in_and_tells_it_apart(conn):
    with pytest.raises(SignInExpired) as info:
        poll(conn, cred("expired"), NOW, fetch=raising(AssertionError("must not fetch")))
    assert store.get_api_status(conn).last_error == str(info.value)


def test_token_never_in_logs_or_errors(conn, tmp_path, caplog):
    caplog.set_level(logging.DEBUG)
    good = write_cred(tmp_path, oauth())
    failures = [
        http_error(401),
        URLError(SECRET),
        ValueError(f"Invalid header value b'Bearer {SECRET}'"),
        OSError(SECRET),
        http.client.BadStatusLine(SECRET),
    ]
    errors = []
    for exc in failures:
        poll(conn, good, NOW, fetch=raising(exc))
        errors.append(store.get_api_status(conn).last_error)
    for content in ["{" + SECRET, oauth(expiresAt=0), oauth(accessToken=SECRET + "\n")]:
        with contextlib.suppress(SignInExpired):
            poll(conn, write_cred(tmp_path, content), NOW, fetch=raising(AssertionError("must not fetch")))
        errors.append(store.get_api_status(conn).last_error)
    poll(conn, write_cred(tmp_path, oauth()), NOW, fetch=lambda token: {"echo": token})
    errors.append(store.get_api_status(conn).last_error)
    assert all(errors)
    assert SECRET not in " ".join(errors)
    assert "Login rejected" in caplog.text
    assert SECRET not in caplog.text
    assert "response body" not in caplog.text
