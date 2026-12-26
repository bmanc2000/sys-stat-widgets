"""What the flyouts say."""

from dataclasses import replace
from datetime import UTC, timedelta

import pytest

from sys_stat_widgets.claude.details import gadget_details, limit_details, short_name, usage_details
from sys_stat_widgets.claude.models import Caveats, Split, Usage
from sys_stat_widgets.config import CLAUDE_GADGETS, ClaudeSplit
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
        Split(250_000, 750_000, 3_000_000, 46_000_000), Split(1, 15, 24, 10), by_model={"Opus 5.6": (50_000_000, 50)}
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
    assert d.second.header == ("Model", "Tokens", "of tokens", "Estimated cost", "of cost")
    assert cells(d.second) == [("Opus 5.6", "50.0M", "100%", "$50", "100%")]  # also if it is the only one
    assert [r.swatch for r in d.second.rows] == [""]
    assert d.footnote == (
        "Estimated at API list prices. Not what your plan charges; how plan limits count cached tokens isn't published."
    )


def test_usage_by_model():
    models = {"gpt-x": (1_000_000, 0.0), "Haiku 5.5": (2_000_000, 1.0), "Opus 5.6": (1_000_000, 4.0)}
    assert cells(usage_details("Today", usage(by_model=models)).second) == [
        ("Opus 5.6", "1.0M", "25%", "$4.00", "80%"),
        ("Haiku 5.5", "2.0M", "50%", "$1.00", "20%"),
        ("gpt-x", "1.0M", "25%", UNKNOWN, ""),
    ]


def test_many_models_are_cut_with_a_row_for_the_rest():
    def rows(count):
        models = {f"Opus {i}": (1_000_000, 100.0 - i) for i in range(count)}
        return cells(usage_details("Today", usage(by_model=models)).second)

    assert [c[0] for c in rows(8)] == [f"Opus {i}" for i in range(8)]
    many = rows(12)
    assert [c[0] for c in many] == [*(f"Opus {i}" for i in range(7)), "Other"]
    assert many[-1][1:4] == ("5.0M", "42%", "$455")


def test_a_long_unknown_id_is_shortened():
    assert short_name("claude-opus-5-preview") == "claude-opus-5-preview"
    short = short_name("arn:aws:bedrock:us-east-1:0:inference-profile/some-model-v7")
    assert (len(short), short[:8], short[-9:]) == (28, "arn:aws:", "-model-v7")


def test_models_of_a_limit():
    models = {"Sonnet 5.6": (3_000_000, 2.0), "Opus 5.6": (1_000_000, 6.0)}
    d = limit_details(replace(limit(), by_model=models), view(refresh_error="Couldn't refresh"), UTC)
    assert len(d.table.rows) == 4
    assert cells(d.second) == [
        ("Opus 5.6", "1.0M", "25%", "$6.00", "75%"),
        ("Sonnet 5.6", "3.0M", "75%", "$2.00", "25%"),
    ]
    note, error = d.footnote.splitlines()
    assert "only Claude Code on this PC" in note
    assert error == "Couldn't refresh"
    d = limit_details(replace(limit(), by_model={}), view(), UTC)
    assert (d.second, d.footnote[:9]) == (None, "No tokens")


def test_colors_of_models_only_while_the_bars_have_them():
    limits, periods, days = CLAUDE_GADGETS
    models = {f"Opus {i}": (1_000_000, 10.0 - i) for i in range(6)}
    v = view([replace(limit(), by_model=models)], [usage(by_model=models)])

    def swatches(gadget, zone, split):
        d = gadget_details(gadget, zone, replace(v, split=split), 14)
        return [r.swatch for r in d.second.rows], {r.swatch for r in d.table.rows} - {""}

    asked = ((limits, "five_hour"), (periods, "today"), (days, ""), (days, TODAY.isoformat()))
    types = {"load", "out", "in"}
    assert [swatches(*a, ClaudeSplit.TYPE) for a in asked] == [([""] * 6, t) for t in (set(), types, types, types)]
    colors = ["model1", "model2", "model3", "model4", "dim", "dim"]
    # The bars have no colors of types then, but the gadget of today still does.
    assert [swatches(*a, ClaudeSplit.MODEL) for a in asked] == [(colors, t) for t in (set(), types, set(), set())]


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


def test_a_limit_says_what_its_cost_leaves_out_or_guesses():
    caveats = Caveats(guessed_tokens=2_000, unpriced_tokens=3_000, untyped_tokens=4_000)
    row = replace(limit(), by_model={"Opus 9": (9_000, 1.0)}, caveats=caveats)
    assert limit_details(row, view(), UTC).footnote.splitlines()[1:] == [
        "2.0K tokens are priced like a similar model.",
        "3.0K tokens have no known price and are not in the cost.",
        "4.0K older tokens have no known type, so no cost.",
    ]
