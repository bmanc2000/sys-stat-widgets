"""The service that keeps Claude's numbers current. Nothing here touches the real profile or the network."""

import json
import logging
import sqlite3
import threading
import time
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from sys_stat_widgets.claude import ingest, limits_api, paths, renew, store
from sys_stat_widgets.claude.models import LimitSnapshot, MessageUsage
from sys_stat_widgets.claude.renew import MESSAGES, Renewal
from sys_stat_widgets.claude.setup import Line
from sys_stat_widgets.claude.view import REFRESH_FAILED_TEXT, format_moment
from sys_stat_widgets.claude_service import ASK, LOOK, RENEW, ClaudeService
from sys_stat_widgets.config import ClaudeMeasure, ClaudeSplit, Config

NOW = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)
CORE = ("five_hour", "seven_day")
NO_BACKUP = Config(claude_backup_source=False)
RENEWING = Config(claude_renew_sign_in=True)


@pytest.fixture
def make(qtbot, claude_dir):
    """Services that are always closed before the environment is restored, on a clock that stands still."""
    services = []

    def build(config=None, **kwargs):
        now = [NOW]
        asked = []
        kwargs.setdefault("ask", lambda _conn, _credentials, at: asked.append(at) or [])
        kwargs.setdefault("reachable", lambda: True)
        service = ClaudeService(lambda: now[0], **kwargs)
        service.set_config(config or Config())
        service.now, service.asked, service.views = now, asked, []
        service.updated.connect(service.views.append)
        services.append(service)
        return service

    yield build
    for service in services:
        service.close()


@pytest.fixture
def run(qtbot):
    """Start it if need be, or let time pass, and wait for what follows."""

    def run(service, seconds=0):
        service.now[0] += timedelta(seconds=seconds)
        if service.running:
            service._tick()
        else:
            service.start()
        qtbot.waitUntil(lambda: not service._jobs, timeout=5000)

    return run


def save(*snaps, asked=None):
    with closing(store.connect(paths.db_path())) as conn:
        store.save_limit_snapshots(conn, [LimitSnapshot(w, pct, None, at, source) for w, pct, at, source in snaps])
        if asked is not None:
            store.record_api_status(conn, asked, None)


def fresh_core():
    return [(w, 10.0, NOW - timedelta(seconds=20), "statusline") for w in CORE]


# --- when it works ----------------------------------------------------------------------------


def test_nothing_happens_until_it_is_started(qtbot, make):
    service = make()
    service.refresh()
    service.set_config(Config(claude_warn=10.0))
    qtbot.wait(20)
    assert (service._jobs, service.views, service.asked) == ({}, [], [])
    assert not paths.db_path().exists()


def test_start_reads_and_asks_at_once(make, run):
    service = make()
    run(service)
    assert service.asked == [NOW]
    assert service.views[-1].tokens_read_at == NOW
    assert [r.key for r in service.views[-1].limits] == list(CORE)


def test_a_view_comes_before_the_logs_are_read(qtbot, make):
    go_on = threading.Event()
    service = make(NO_BACKUP, read_logs=lambda *_: go_on.wait(5))
    service.start()
    qtbot.waitUntil(lambda: bool(service.views), timeout=5000)
    assert service.views[-1].tokens_read_at is None
    go_on.set()
    qtbot.waitUntil(lambda: service.views[-1].tokens_read_at == NOW, timeout=5000)


def test_logs_are_read_every_minute(make, run):
    read = []
    service = make(NO_BACKUP, read_logs=lambda *_: read.append(1))
    run(service)
    run(service, 30)
    assert len(read) == 1
    run(service, 30)
    assert len(read) == 2


def test_nothing_follows_after_stopping(qtbot, make, run):
    service = make(NO_BACKUP)
    service.start()
    service.stop()
    qtbot.waitUntil(lambda: not service._jobs, timeout=5000)
    assert service.views == []
    run(service)
    assert service.views


def test_without_claude_code_nothing_is_read_or_made(qtbot, make, claude_dir):
    (claude_dir / "projects").rmdir()
    claude_dir.rmdir()
    service = make()
    service.start()
    qtbot.wait(20)
    assert (service.available, service._jobs, service.views) == (False, {}, [])
    assert not paths.db_path().exists()
    assert service.status().line is Line.NO_CLAUDE


def test_nothing_blocks_the_window(qtbot, make):
    started = threading.Event()

    def slow(*_):
        started.set()
        time.sleep(1)
        return []

    service = make(ask=slow)
    before = time.perf_counter()
    service.start()
    service.refresh()
    assert time.perf_counter() - before < 0.1
    assert started.wait(5)


def test_a_job_does_not_start_twice(qtbot, make):
    go_on, calls = threading.Event(), []
    service = make(NO_BACKUP, read_logs=lambda *_: calls.append(1) or go_on.wait(5))
    service.start()
    service.refresh()
    service.refresh()
    go_on.set()
    qtbot.waitUntil(lambda: not service._jobs, timeout=5000)
    assert len(calls) == 1


def test_history_before_the_logs_is_read_once(make, run, monkeypatch, claude_dir):
    calls = []
    monkeypatch.setattr(ingest, "load_backfill", lambda _conn, path: calls.append(path) or 0)
    service = make(NO_BACKUP)
    run(service)
    run(service, 60)
    assert calls == [claude_dir / "stats-cache.json"]


# --- the backup source ------------------------------------------------------------------------


def test_backup_is_asked_when_one_core_window_is_old(make, run):
    """The 5-hour row from the backup is 3 h old; the status line only reports the weekly window."""
    long_ago = NOW - timedelta(hours=3)
    save(("five_hour", 10.0, long_ago, "api"), ("seven_day", 20.0, NOW, "statusline"), asked=long_ago)
    service = make()
    run(service)
    assert service.asked == [NOW]


def test_backup_is_left_alone_while_the_status_line_reports(qtbot, make, run):
    save(*fresh_core())
    service = make()
    run(service)
    assert service.asked == []
    service.refresh()  # unless the user wants it
    qtbot.waitUntil(lambda: not service._jobs, timeout=5000)
    assert service.asked == [NOW]


def test_backup_that_is_turned_off_is_not_asked_and_the_sign_in_not_opened(qtbot, make, run, monkeypatch):
    monkeypatch.setattr(limits_api, "plan_name", lambda _path: pytest.fail("opened"))
    service = make(NO_BACKUP)
    run(service)
    service.refresh()
    qtbot.waitUntil(lambda: not service._jobs, timeout=5000)
    assert service.asked == []
    assert service.views[-1].plan is None


def test_plan_name(make, run, claude_dir):
    (claude_dir / ".credentials.json").write_text('{"claudeAiOauth": {"subscriptionType": "max"}}', encoding="utf-8")
    service = make()
    run(service)
    assert service.views[-1].plan == "Max plan"


def test_failed_backup_is_not_asked_again_before_its_time(make, run, caplog):
    """Also when the attempt could not be recorded in the database."""
    calls = []

    def broken(_conn, _credentials, at):
        calls.append(at)
        raise OverflowError("secret-token")

    service = make(ask=broken)
    with caplog.at_level(logging.DEBUG):
        run(service)
        run(service, 60)
        assert len(calls) == 1
        run(service, 240)
        assert len(calls) == 2
    assert caplog.text.count("OverflowError") == 1  # said once
    assert "secret-token" not in caplog.text


def seed_model_row():
    hour_ago = NOW - timedelta(hours=1)
    save(("seven_day_opus", 5.0, hour_ago, "api"), *fresh_core(), asked=hour_ago)


@pytest.mark.parametrize(("returned", "asked"), [(None, 1), ({*CORE, "seven_day_opus"}, 1), (set(CORE), 0)])
def test_limits_per_model_keep_the_backup_going_while_it_has_them(make, run, returned, asked):
    seed_model_row()
    service = make()
    if returned is not None:
        from sys_stat_widgets.claude.view import LastPoll

        service._last_poll = LastPoll(NOW - timedelta(hours=1), frozenset(returned))
    run(service)
    assert len(service.asked) == asked


PAYLOAD = {
    "five_hour": {"utilization": 10.0, "resets_at": "2026-01-15T15:00:00+00:00"},
    "seven_day": {"utilization": 20.0, "resets_at": "2026-01-20T15:00:00+00:00"},
    "seven_day_opus": {"utilization": 30.0, "resets_at": "2026-01-20T15:00:00+00:00"},
}


@pytest.fixture
def polling(qtbot, make, run, monkeypatch):
    """A service whose backup goes through the real ``limits_api.poll`` with a made-up answer and token."""
    monkeypatch.setattr(limits_api, "read_token", lambda _path, _at: "token")
    answer = [PAYLOAD]
    service = make(ask=lambda conn, path, at: limits_api.poll(conn, path, at, fetch=lambda _token: answer[0]))
    run(service)

    def poll(payload, seconds):
        answer[0] = payload
        service.now[0] += timedelta(seconds=seconds)
        service.refresh()
        qtbot.waitUntil(lambda: not service._jobs, timeout=5000)
        return [r.key for r in service.views[-1].limits]

    return poll


def test_model_row_survives_two_identical_answers_close_together(polling):
    """The second one's snapshots repeat the first's within 60 s, so they aren't saved; the row must stay."""
    assert polling(PAYLOAD, 30) == [*CORE, "seven_day_opus"]
    with closing(store.connect(paths.db_path())) as conn:
        assert store.latest_limits(conn)["seven_day_opus"].captured_at == NOW  # the second copy really was skipped


def test_model_row_that_anthropic_stops_returning_goes(polling):
    assert polling({**PAYLOAD, "seven_day_opus": None}, 900) == list(CORE)


def test_failed_backup_keeps_the_model_rows(polling):
    assert polling({"unexpected": True}, 900) == [*CORE, "seven_day_opus"]


# --- an expired sign-in -----------------------------------------------------------------------


@pytest.fixture
def expiring(qtbot, make, run):
    """A service with a sign-in that has expired until a made-up Claude Code renews it."""

    def build(config=RENEWING, result=Renewal.WORKED, holds=True, renew_sign_in=None, **kwargs):
        state = {"expired": True}
        renewals = []

        def ask(conn, _credentials, at):
            service.asked.append(at)
            if state["expired"]:
                error = limits_api.SignInExpired()
                store.record_api_status(conn, at, str(error))
                raise error
            snaps = [LimitSnapshot(w, 10.0, None, at, "api") for w in CORE]
            store.save_limit_snapshots(conn, snaps)
            store.record_api_status(conn, at, None)
            return snaps

        def made_up(_credentials, _stop, _wanted):
            renewals.append(service.now[0])
            state["expired"] = not (result is Renewal.WORKED and holds)
            return result

        service = make(config, ask=ask, renew_sign_in=renew_sign_in or made_up, **kwargs)
        service.state, service.renewals = state, renewals
        return service

    return build


def wait_for_jobs(qtbot, service):
    qtbot.waitUntil(lambda: not service._jobs, timeout=5000)


def error_shown(service):
    return service.views[-1].backup_error


def test_expired_sign_in_is_renewed_and_the_backup_asked_again(expiring, run):
    service = expiring()
    run(service)
    assert service.renewals == [NOW]
    assert service.asked == [NOW, NOW]
    assert error_shown(service) is None
    assert service.views[-1].limits[0].used_pct == 10
    status = service.status()
    assert (status.checked, status.check_problem, status.checking) == (format_moment(NOW), "", False)


@pytest.mark.parametrize("config", [Config(), NO_BACKUP, replace(NO_BACKUP, claude_renew_sign_in=True)])
def test_nothing_is_renewed_unless_both_settings_are_on(qtbot, expiring, run, config):
    service = expiring(config)
    run(service)
    service.refresh()
    wait_for_jobs(qtbot, service)
    assert service.renewals == []
    if config.claude_backup_source:
        assert "has expired; send it a message" in error_shown(service)


def test_nothing_is_renewed_while_the_status_line_reports(expiring, run):
    save(*fresh_core())
    service = expiring()
    run(service)
    assert (service.asked, service.renewals) == ([], [])


@pytest.mark.parametrize("error", ["Login rejected (HTTP 401)", "Offline or unreachable", "No Claude login found"])
def test_other_errors_renew_nothing(make, run, error):
    def ask(conn, _credentials, at):
        store.record_api_status(conn, at, error)
        return []

    service = make(RENEWING, ask=ask, renew_sign_in=lambda *_: pytest.fail("renewed"))
    run(service)
    assert RENEW not in service._failed
    assert service.status().check_problem == error


@pytest.mark.parametrize("result", [Renewal.NOT_FOUND, Renewal.FAILED])
def test_failed_renewal_says_why_and_waits_an_hour(expiring, run, result):
    service = expiring(result=result)
    run(service)
    assert len(service.asked) == 1  # nothing new to ask about
    assert error_shown(service) == service.status().check_problem == MESSAGES[result]
    run(service, 1800)
    assert len(service.asked) == 2
    assert error_shown(service) == MESSAGES[result]  # still, and not only that it has expired
    run(service, 1799)
    assert service.renewals == [NOW]
    run(service, 301)
    assert len(service.renewals) == 2


def test_renewal_that_breaks_counts_as_failed(expiring, run, caplog):
    def broken(*_):
        raise RuntimeError("secret-token")

    service = expiring(renew_sign_in=broken)
    run(service)
    assert service.status().check_problem == MESSAGES[Renewal.FAILED]
    assert "RuntimeError" in caplog.text
    assert "secret-token" not in caplog.text


def test_a_sign_in_that_does_not_last_is_not_renewed_in_a_loop(expiring, run):
    service = expiring(holds=False)
    run(service)
    assert (len(service.asked), len(service.renewals)) == (2, 1)
    run(service, 1800)
    assert (len(service.asked), len(service.renewals)) == (3, 1)
    run(service, 1800)
    assert (len(service.asked), len(service.renewals)) == (5, 2)


def test_turning_renewal_on_tries_at_once(qtbot, expiring, run):
    service = expiring(Config())
    run(service)
    assert service.renewals == []
    service.set_config(RENEWING)
    wait_for_jobs(qtbot, service)
    assert service.renewals == [NOW]
    assert service.status().check_problem == ""


def test_turning_renewal_off_takes_its_message_away(qtbot, expiring, run):
    service = expiring(result=Renewal.NOT_FOUND)
    run(service)
    service.set_config(Config())
    wait_for_jobs(qtbot, service)
    assert "has expired; send it a message" in error_shown(service)
    assert len(service.renewals) == 1


def test_a_check_by_hand_renews_before_the_hour_is_over_but_never_twice_at_once(qtbot, expiring, run):
    go_on, calls = threading.Event(), []

    def slow(*_):
        calls.append(1)
        go_on.wait(5)
        return Renewal.FAILED

    service = expiring(renew_sign_in=slow)
    service.start()
    qtbot.waitUntil(lambda: RENEW in service._jobs, timeout=5000)
    service.refresh()
    assert ASK not in service._jobs
    assert service.status().checking
    go_on.set()
    wait_for_jobs(qtbot, service)
    assert len(calls) == 1
    service.refresh()
    wait_for_jobs(qtbot, service)
    assert len(calls) == 2
    run(service, 300)  # by itself it still waits
    assert len(calls) == 2


def test_nothing_follows_a_renewal_after_stopping(qtbot, expiring):
    go_on = threading.Event()
    service = expiring(renew_sign_in=lambda *_: go_on.wait(5) and Renewal.WORKED)
    service.start()
    qtbot.waitUntil(lambda: RENEW in service._jobs, timeout=5000)
    service.stop()
    go_on.set()
    wait_for_jobs(qtbot, service)
    assert len(service.asked) == 1


def test_closing_does_not_wait_for_a_renewal(qtbot, expiring):
    ended = []
    service = expiring(renew_sign_in=lambda _path, stop, _wanted: ended.append(stop.wait(30)) or Renewal.FAILED)
    service.start()
    qtbot.waitUntil(lambda: RENEW in service._jobs, timeout=5000)
    before = time.monotonic()
    service.close()
    assert time.monotonic() - before < 1.5
    assert ended == [True]


def test_offline_nothing_is_renewed_and_the_hour_not_used_up(expiring, run):
    online = [False]
    service = expiring(reachable=lambda: online[0])
    run(service)
    assert service.renewals == []
    assert error_shown(service) == service.status().check_problem == "Offline or unreachable"
    assert renew.last_try() == (None, "")
    online[0] = True
    run(service, 299)
    assert service.renewals == []
    run(service, 1)  # as the backup source is asked anyway
    assert len(service.renewals) == 1
    assert error_shown(service) is None


def during_a_renewal(qtbot, expiring, change, result):
    """Change the settings while one is under way, which then ends."""
    go_on, wanted = threading.Event(), []

    def slow(_credentials, _stop, still_wanted):
        go_on.wait(5)
        wanted.append(still_wanted())
        return result if wanted[-1] else Renewal.LEFT

    service = expiring(renew_sign_in=slow)
    service.start()
    qtbot.waitUntil(lambda: RENEW in service._jobs, timeout=5000)
    service.set_config(change)
    go_on.set()
    wait_for_jobs(qtbot, service)
    return service, wanted


@pytest.mark.parametrize("result", [Renewal.WORKED, Renewal.FAILED])
def test_backup_turned_off_during_a_renewal(qtbot, expiring, monkeypatch, result):
    off = replace(RENEWING, claude_backup_source=False)
    service, wanted = during_a_renewal(qtbot, expiring, off, result)
    assert wanted == [False]
    assert service.asked == [NOW]  # and not again
    with closing(store.connect(paths.db_path())) as conn:
        assert "send it a message" in store.get_api_status(conn).last_error


def test_renewal_turned_off_during_one_that_fails(qtbot, expiring):
    service, wanted = during_a_renewal(qtbot, expiring, Config(), Renewal.FAILED)
    assert wanted == [True]
    assert service._renew_problem == ""
    assert "send it a message" in service.status().check_problem
    assert "send it a message" in error_shown(service)


def test_the_hour_goes_on_after_a_restart(expiring, run):
    first = expiring(result=Renewal.FAILED)
    run(first)
    assert len(first.renewals) == 1
    first.close()
    second = expiring(result=Renewal.FAILED)
    run(second, 1800)
    assert (len(second.asked), second.renewals) == (1, [])
    second.close()
    third = expiring()
    run(third, 3600)
    assert len(third.renewals) == 1


def test_a_useless_renewal_is_not_repeated_until_the_sign_in_changes(qtbot, expiring, run):
    """Claude Code was content, so it may have been paid for in another way, and would be every hour."""
    paths.credentials_path().write_text("old", encoding="utf-8")
    first = expiring(result=Renewal.USELESS)
    run(first)
    run(first, 7200)
    assert (len(first.asked), len(first.renewals)) == (2, 1)
    assert error_shown(first) == MESSAGES[Renewal.USELESS]
    first.close()
    second = expiring(result=Renewal.USELESS)
    run(second, 14400)  # also after a restart
    assert (len(second.asked), second.renewals) == (1, [])
    second.refresh()  # unless the user wants it
    wait_for_jobs(qtbot, second)
    assert len(second.renewals) == 1
    run(second, 7200)
    assert len(second.renewals) == 1
    paths.credentials_path().write_text("another", encoding="utf-8")
    run(second, 300)
    assert len(second.renewals) == 2


@pytest.mark.parametrize("result", [Renewal.FAILED, Renewal.USELESS])
def test_turning_renewal_off_and_on_forgets_the_last_try(qtbot, expiring, run, result):
    paths.credentials_path().write_text("old", encoding="utf-8")
    service = expiring(result=result)
    run(service)
    service.set_config(Config())
    wait_for_jobs(qtbot, service)
    assert renew.last_try() == (None, "")
    service.set_config(RENEWING)
    wait_for_jobs(qtbot, service)
    assert len(service.renewals) == 2


def test_a_clock_that_was_set_back_blocks_nothing(expiring, run):
    read = []
    service = expiring(result=Renewal.FAILED, read_logs=lambda *_: read.append(1))
    run(service)
    run(service, -86400)
    assert (len(service.asked), len(service.renewals), len(read)) == (2, 2, 2)
    run(service, 30)
    assert (len(service.asked), len(service.renewals), len(read)) == (2, 2, 2)


def test_status_of_a_check(qtbot, make, run):
    go_on = threading.Event()
    go_on.set()
    service = make(ask=lambda *_: go_on.wait(5) and [])
    assert (service.status().running, service.status().checked) == (False, "")
    run(service)
    service.now[0] += timedelta(minutes=3)
    assert (service.status().running, service.status().checked) == (True, format_moment(NOW))
    told = []
    service.status_changed.connect(lambda: told.append((service.status().checking, service.status().checked)))
    go_on.clear()
    service.refresh()
    go_on.set()
    wait_for_jobs(qtbot, service)
    assert (told[0], told[-1]) == ((True, format_moment(NOW)), (False, format_moment(NOW + timedelta(minutes=3))))


# --- failures ---------------------------------------------------------------------------------


def test_failed_job_does_not_stop_later_jobs(make, run, caplog):
    calls = []

    def locked_twice(*_):
        calls.append(1)
        if len(calls) <= 2:
            raise sqlite3.OperationalError("database is locked")

    service = make(NO_BACKUP, read_logs=locked_twice)
    run(service)
    run(service, 60)
    assert service.views[-1].tokens_read_at is None
    assert caplog.text.count("database is locked") == 1
    run(service, 60)
    assert service.views[-1].tokens_read_at == NOW + timedelta(seconds=120)


def test_three_failed_looks_in_a_row_are_shown(make, run, monkeypatch):
    import sys_stat_widgets.claude_service as module

    real = module.build_view
    service = make(NO_BACKUP, read_logs=lambda *_: None)
    run(service)
    count = len(service.views)

    def broken(*_args, **_kwargs):
        raise sqlite3.DatabaseError("file is not a database")

    monkeypatch.setattr(module, "build_view", broken)
    run(service, 1)
    run(service, 1)
    assert len(service.views) == count
    run(service, 1)
    assert service.views[-1].refresh_error == REFRESH_FAILED_TEXT
    assert service.views[-1].limits  # the last numbers stay
    monkeypatch.setattr(module, "build_view", real)
    run(service, 1)
    assert service.views[-1].refresh_error is None


def test_a_newer_database_is_only_read(make, run, usage_db):
    with closing(sqlite3.connect(usage_db)) as c:
        c.execute("PRAGMA user_version = 4")
    read = []
    service = make(read_logs=lambda *_: read.append(1))
    told = []
    service.status_changed.connect(lambda: told.append(1))
    run(service)
    assert (read, service.asked, told) == ([], [], [1])
    assert service.views[-1].tokens_read_at is None
    status = service.status()
    assert (status.shared, status.newer) == (True, True)


# --- settings ---------------------------------------------------------------------------------


def test_chart_settings_show_at_once(make, run):
    service = make(NO_BACKUP)
    run(service)
    count = len(service.views)
    config = replace(NO_BACKUP, claude_measure=ClaudeMeasure.TOKENS, claude_split=ClaudeSplit.MODEL, claude_days=90)
    service.set_config(config)
    assert not service._jobs
    shown = [(v.measure, v.split, v.chart_days) for v in service.views[count:]]
    assert shown == [(ClaudeMeasure.TOKENS, ClaudeSplit.MODEL, 90)]
    service.set_config(replace(config, outlook_events=False))
    assert len(service.views) == count + 1


def test_a_look_under_way_does_not_undo_a_change(qtbot, make, run):
    save(("five_hour", 50.0, NOW, "statusline"), ("seven_day", 50.0, NOW, "statusline"))
    service = make(NO_BACKUP)
    service.start()
    assert LOOK in service._jobs
    service.set_config(replace(NO_BACKUP, claude_days=7, claude_warn=40.0))
    qtbot.waitUntil(lambda: not service._jobs, timeout=5000)
    assert service.views[-1].chart_days == 7
    assert [r.color for r in service.views[-1].limits] == ["warn", "warn"]


def test_turning_the_backup_on_asks(qtbot, make, run):
    service = make(NO_BACKUP)
    run(service)
    assert service.asked == []
    service.set_config(Config())
    qtbot.waitUntil(lambda: service.asked == [NOW] and not service._jobs, timeout=5000)
    assert ASK not in service._jobs


def test_status_line_is_changed_only_as_asked(make, claude_dir, monkeypatch):
    monkeypatch.setattr("sys_stat_widgets.claude.setup.shutil.which", lambda name: None)
    settings = claude_dir / "settings.json"
    service = make()
    told = []
    service.status_changed.connect(lambda: told.append(service.status()))
    service.connect_line()
    assert "does not find" in told[-1].problem
    monkeypatch.setattr("sys_stat_widgets.claude.setup.shutil.which", lambda name: name)
    service.connect_line()
    assert (told[-1].line, told[-1].problem) == (Line.OURS, "")
    assert "statusLine" in json.loads(settings.read_text(encoding="utf-8"))
    service.disconnect_line()
    assert (told[-1].line, told[-1].problem) == (Line.NONE, "")


# --- a damaged database -----------------------------------------------------------------------


def damage(path):
    """The first page stays, so that it still opens."""
    with closing(store.connect(path)) as conn:
        store.save_limit_snapshots(conn, [LimitSnapshot("five_hour", 5.0, None, NOW, "api")])
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    content = path.read_bytes()
    path.write_bytes(content[:4096] + bytes(b ^ 0xA5 for b in content[4096:]))


def test_own_damaged_database_is_made_again_from_the_logs(make, run, claude_dir, caplog):
    message = {
        "type": "assistant",
        "timestamp": NOW.isoformat(),
        "requestId": "r1",
        "message": {"id": "m1", "model": "claude-opus-5-6", "usage": {"input_tokens": 7}},
    }
    (claude_dir / "projects" / "p").mkdir()
    (claude_dir / "projects" / "p" / "s.jsonl").write_text(json.dumps(message) + "\n", encoding="utf-8")
    own = paths.own_db_path()
    own.parent.mkdir(parents=True, exist_ok=True)
    damage(own)
    service = make(NO_BACKUP)
    for _ in range(3):
        run(service, 1)
    assert service.views[-1].today.total_tokens == 7
    assert service.views[-1].refresh_error is None
    assert len(list(own.parent.glob("claude.damaged-*.db"))) == 1
    assert "was damaged" in caplog.text
    assert not service.status().damaged


def test_a_damaged_database_of_claude_usage_is_only_reported(make, run, usage_db):
    damage(usage_db)
    before = usage_db.read_bytes()
    service = make(NO_BACKUP)
    told = []
    service.status_changed.connect(lambda: told.append(service.status().damaged))
    run(service)
    assert told == [True]
    assert service.status().shared
    assert usage_db.read_bytes() == before
    assert [p.name for p in usage_db.parent.glob("*.db")] == ["usage.db"]
    assert not paths.own_db_path().exists()


def test_models_keep_their_colors_while_the_app_runs(make, run):
    def use(n, model, tokens):
        message = MessageUsage(f"m{n}", f"r{n}", NOW - timedelta(hours=1), model, "p", tokens, 0, 0, 0)
        with closing(store.connect(paths.db_path())) as conn:
            store.upsert_messages(conn, [message])

    for n, model in enumerate(("opus-5-6", "opus-5-5", "sonnet-5-6", "sonnet-5-5")):
        use(n, f"claude-{model}", 1_000_000 - n)
    service = make(Config(claude_backup_source=False, claude_split=ClaudeSplit.MODEL), read_logs=lambda *_: None)
    run(service)
    before = service.views[-1].model_colors
    use(9, "claude-fable-5-2", 10_000_000)  # first by name, so by name alone the others would move
    run(service, 1)
    after = service.views[-1].model_colors
    assert next(iter(after)) == "Fable 5.2"
    assert {name: after[name] for name in after if name in before} == {
        name: before[name] for name in before if name in after
    }
    assert after["Fable 5.2"] == before["Sonnet 5.5"]
