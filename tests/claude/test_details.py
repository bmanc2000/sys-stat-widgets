"""What the flyouts say."""

from dataclasses import replace
from datetime import UTC, timedelta

import pytest

from sys_stat_widgets.claude.details import gadget_details, limit_details, usage_details
from sys_stat_widgets.claude.models import Split, Usage
from sys_stat_widgets.config import CLAUDE_GADGETS
from sys_stat_widgets.view import UNKNOWN
from tests.claude.sample import TODAY, empty_limit, limit, usage, view


def cells(table):
    return [r.cells for r in table.rows]


def test_limit():
    d = limit_details(limit(), view(), UTC)
    assert d.title == "Current session (5-hour) 23%"
    assert cells(d.table) == [
        ("Resets", "in 2h 14m · 2:14 PM"),
        ("Source", "status line"),
        ("Read", "3 min ago"),
        ("Plan", "Max"),
    ]
    assert d.footnote == ""
    later = limit("seven_day", resets_in=timedelta(hours=38))
    assert cells(limit_details(later, view(plan=None), UTC).table)[0] == ("Resets", "Sat 2:00 AM")
    assert len(limit_details(later, view(plan=None), UTC).table.rows) == 3


def test_stale_limit_and_failed_sources():
    v = view(backup_error="Offline", refresh_error="Couldn't refresh")
    d = limit_details(limit(state="stale", age=47), v, UTC)
    assert ("Read", "47 min ago (stale)") in cells(d.table)
    assert ("Resets", "in 2h 14m · 2:14 PM") in cells(d.table)
    assert d.footnote == "Backup unavailable: Offline\nCouldn't refresh"


def test_limit_without_a_number():
    d = limit_details(replace(limit(resets_in=timedelta(minutes=-1), state="reset"), used_pct=None), view(), UTC)
    assert d.title == "Current session (5-hour)"
    assert cells(d.table)[0] == ("Resets", "has reset, waiting for new data")
    d = limit_details(empty_limit(), view(plan=None), UTC)
    assert (d.table, d.footnote) == (None, "No data yet · open Claude Code")
    assert [c[0] for c in cells(limit_details(limit(resets_in=None), view(), UTC).table)] == ["Source", "Read", "Plan"]


def test_usage():
    u = Usage(
        Split(250_000, 750_000, 3_000_000, 46_000_000), Split(1, 15, 24, 10), by_family={"Opus": (50_000_000, 50)}
    )
    d = usage_details("Today", u)
    assert d.table.header == ("", "Tokens", "of tokens", "Estimated cost", "of cost")
    assert cells(d.table) == [
        ("Input", "250.0K", "<1%", "$1.00", "2%"),
        ("Output", "750.0K", "2%", "$15", "30%"),
        ("Cache write", "3.0M", "6%", "$24", "48%"),
        ("Cache read", "46.0M", "92%", "$10", "20%"),
        ("Total", "50.0M", "", "$50", ""),
    ]
    assert [r.swatch for r in d.table.rows] == ["load", "load", "out", "in", ""]
    assert [r.total for r in d.table.rows] == [False] * 4 + [True]
    assert d.second is None
    assert d.footnote == (
        "Estimated at API list prices. Not what your plan charges; how plan limits count cached tokens isn't published."
    )


def test_usage_by_family():
    d = usage_details("Today", usage(by_family={"Opus": (2_000_000, 5.0), "Other": (1_000, 0.0)}))
    assert cells(d.second) == [("Opus", "2.0M", "$5.00"), ("Other", "1.0K", UNKNOWN)]


@pytest.mark.parametrize(
    ("field", "note"),
    [
        ("guessed_tokens", "1.5K tokens are priced like a similar model."),
        ("unpriced_tokens", "1.5K tokens have no known price and are not in the cost."),
        ("untyped_tokens", "1.5K older tokens have no known type, so no cost."),
    ],
)
def test_notes_only_when_they_apply(field, note):
    assert note not in usage_details("Today", usage()).footnote
    assert usage_details("Today", usage(**{field: 1500})).footnote.splitlines()[1:] == [note]


def test_tokens_without_types_have_no_cost():
    d = usage_details("Today", Usage(untyped_tokens=5_000_000))
    assert cells(d.table)[-2:] == [("Type unknown", "5.0M", "100%", UNKNOWN, ""), ("Total", "5.0M", "", UNKNOWN, "")]
    assert cells(d.table)[0] == ("Input", "0", "0%", UNKNOWN, "")
    assert usage_details("Today", Usage()).table is None
    assert usage_details("Today", Usage()).footnote == "No tokens"


def test_which_gadget_says_what():
    limits, periods, days = CLAUDE_GADGETS
    v = view(days=[usage()] * 30)
    asked = (
        (limits, "seven_day"),
        (periods, ""),
        (periods, "today"),
        (periods, "week"),
        (periods, "month"),
        (days, ""),
    )
    titles = [gadget_details(gadget, zone, v, 14).title for gadget, zone in asked]
    assert titles == ["Weekly · all models 64%", "Today", "Today", "Last 7 days", "Last 30 days", "Last 14 days"]
    assert cells(gadget_details(days, "", v, 14).table)[-1][1] == "742.0M"
    day = gadget_details(days, (TODAY - timedelta(days=1)).isoformat(), v, 14)
    assert day.title == "Wed, Dec 23"
    assert cells(day.table)[-1][1] == "53.0M"
    assert day.footnote.endswith("Logs read 2 min ago.")
    assert gadget_details(periods, "", view(tokens_read_at=None), 14).footnote.endswith("Logs not read yet.")
    assert gadget_details(limits, "seven_day_opus", v, 14) is None
    assert gadget_details(limits, "", v, 14) is None
    assert gadget_details(days, "days:7", v, 14) is None  # a switch
    assert gadget_details(days, "2020-01-01", v, 14) is None
