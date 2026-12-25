"""Where dates open, on every kind of PC."""

from datetime import date

import pytest

from sys_stat_widgets import calendars
from sys_stat_widgets.calendars import MailApp, Opens, Outlooks, events_possible, explain, opens, url
from sys_stat_widgets.config import CalendarApp

DAY = date(2027, 1, 5)
NEW_ONLY = Outlooks(new=True, mail_app=MailApp.NEW_OUTLOOK)
BOTH = Outlooks(classic=True, new=True, mail_app=MailApp.NEW_OUTLOOK)
CLASSIC = Outlooks(classic=True, mail_app=MailApp.CLASSIC_OUTLOOK)
AUTOMATIC, GOOGLE = CalendarApp.AUTOMATIC, CalendarApp.GOOGLE
OUTLOOK, OUTLOOK_WEB = CalendarApp.OUTLOOK, CalendarApp.OUTLOOK_WEB


@pytest.mark.parametrize(
    ("setting", "outlooks", "where", "events"),
    [
        (AUTOMATIC, Outlooks(), Opens.GOOGLE, False),
        (AUTOMATIC, Outlooks(classic=True), Opens.GOOGLE, False),  # installed, but not the mail app
        (AUTOMATIC, CLASSIC, Opens.CLASSIC_OUTLOOK, True),
        (AUTOMATIC, NEW_ONLY, Opens.OUTLOOK_WEB, False),
        (AUTOMATIC, BOTH, Opens.OUTLOOK_WEB, True),
        (GOOGLE, CLASSIC, Opens.GOOGLE, False),
        (OUTLOOK, CLASSIC, Opens.CLASSIC_OUTLOOK, True),
        (OUTLOOK, NEW_ONLY, Opens.OUTLOOK_WEB, False),
        (OUTLOOK_WEB, CLASSIC, Opens.OUTLOOK_WEB, True),
        (OUTLOOK_WEB, Outlooks(), Opens.OUTLOOK_WEB, False),
    ],
)
def test_where_dates_open_and_whether_there_are_events(setting, outlooks, where, events):
    assert opens(setting, outlooks) is where
    assert events_possible(where, outlooks) is events


def test_links_hold_only_the_date():
    assert url(Opens.GOOGLE, DAY) == "https://calendar.google.com/calendar/r/day/2027/1/5"
    assert url(Opens.GOOGLE, DAY, whole_month=True) == "https://calendar.google.com/calendar/r/month/2027/1/5"
    assert url(Opens.OUTLOOK_WEB, DAY) == "https://outlook.office.com/calendar/view/day/2027/1/5"
    assert url(Opens.OUTLOOK_WEB, DAY, whole_month=True) == "https://outlook.office.com/calendar/view/month/2027/1/5"


@pytest.mark.parametrize(
    ("program", "package", "expected"),
    [
        ("Outlook.URL.mailto.15", "", MailApp.CLASSIC_OUTLOOK),
        ("AppXbx2ce4vcxjdhff3d1ms66qqzk12zn827", "", MailApp.NEW_OUTLOOK),
        ("AppXother", "Microsoft.OutlookForWindows_8wekyb3d8bbwe!Microsoft.OutlookforWindows", MailApp.NEW_OUTLOOK),
        ("AppXother", "microsoft.windowscommunicationsapps_8wekyb3d8bbwe!mail", MailApp.OTHER),
        ("ChromeHTML", "", MailApp.OTHER),
        ("", "", MailApp.OTHER),
    ],
)
def test_mail_apps_are_recognised(monkeypatch, program, package, expected):
    monkeypatch.setattr(calendars, "_value", lambda _root, _path, _name="": package)
    assert calendars.identify_mail_app(program) is expected


def test_looking_at_this_pc_works():
    assert isinstance(calendars.find_outlooks(), Outlooks)


def test_a_registry_without_any_of_it(monkeypatch):
    def nothing(*_):
        raise FileNotFoundError

    monkeypatch.setattr(calendars.winreg, "OpenKey", nothing)
    monkeypatch.setattr(calendars, "_mail_program", str)
    assert calendars.find_outlooks() == Outlooks()


def test_settings_say_which_case_applies():
    assert "Google Calendar" in explain(AUTOMATIC, Outlooks())
    assert "need classic Outlook" in explain(AUTOMATIC, NEW_ONLY)
    assert "new Outlook does not share" in explain(OUTLOOK_WEB, NEW_ONLY)
    assert "new Outlook" not in explain(OUTLOOK_WEB, Outlooks())
    assert "can't be told" in explain(OUTLOOK, NEW_ONLY)
    assert "stay on this PC" in explain(AUTOMATIC, BOTH)
    assert "does not let sys-stat-widgets" in explain(AUTOMATIC, CLASSIC, refused=True)
    assert "does not let sys-stat-widgets" not in explain(AUTOMATIC, CLASSIC, events_on=False, refused=True)
