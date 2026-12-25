"""What the drawings of Claude's gadgets share."""

from datetime import UTC, timedelta
from itertools import pairwise

import pytest

from sys_stat_widgets.claude.models import Split, Usage
from sys_stat_widgets.claude.view import empty_view
from sys_stat_widgets.config import ClaudeMeasure
from sys_stat_widgets.ui.designs import claude_parts as parts
from sys_stat_widgets.ui.designs.base import Arc, Drawing, Text
from sys_stat_widgets.ui.theme import text_width
from sys_stat_widgets.view import UNKNOWN
from tests.claude.sample import NOW, limit, usage, view

pytestmark = pytest.mark.usefixtures("qapp")  # measuring text needs it


def test_names_of_limits():
    keys = ("five_hour", "seven_day", "seven_day_opus", "extra")
    assert [parts.limit_name(limit(k)) for k in keys] == ["5h", "Week", "Opus", "Extra"]


@pytest.mark.parametrize(
    ("left", "expected"),
    [
        (timedelta(hours=2, minutes=14), ("2h 14m",)),
        (timedelta(minutes=59, seconds=59), ("59m",)),
        (timedelta(hours=38), ("Sat 2 AM", "Sat 2a", "Sat")),
        (timedelta(hours=48, minutes=30), ("Sat 12:30 PM", "Sat 12:30p", "Sat")),
        (None, ("",)),
    ],
)
def test_short_resets(left, expected):
    assert parts.short_resets(limit(resets_in=left), NOW, UTC) == expected


@pytest.mark.parametrize(
    ("n", "text"),
    [
        (0, "0"),
        (999, "999"),
        (99_900, "99.9K"),
        (190_240_000, "190M"),
        (123_456, "123K"),
        (999_900, "1.0M"),
        (999_900_000, "1.0B"),
    ],
)
def test_short_tokens(n, text):
    assert parts.short_tokens(n) == text


def test_short_cost():
    amounts = {47.3: "$47", 1234: "$1,234", 9999.4: "$9,999", 12_345: "$12.3K", 123_456: "$123K"}
    for dollars, text in amounts.items():
        assert parts.short_cost(usage(dollars=(dollars, 0, 0))) == text
    assert parts.short_cost(Usage()) == "$0"
    assert parts.short_cost(Usage(untyped_tokens=5)) == UNKNOWN


def test_texts_that_do_not_fit(real_fonts):
    assert parts.fitting(("a long text", "text"), 25) == "text"
    short = parts.fitting(("a long text", "another"), 25)
    assert short.endswith("…")
    assert text_width(short, 11) <= 25
    assert parts.shortened("text", 1) == ""


def test_split_bar():
    bar = parts.split_bar(Split(1, 1, 0, 0), 10, 0, 50, 5)
    assert [(b.x, b.width) for b in bar] == [(10, 50)]
    bar = parts.split_bar(Split(0, 1, 1_000_000, 2_000_000), 0, 0, 52, 5, untyped=1_000_000)
    assert [b.color for b in bar] == ["load", "out", "in", "dim"]
    assert bar[0].width == 1
    assert bar[-1].x + bar[-1].width == pytest.approx(52, abs=0.02)
    assert [b.color for b in parts.split_bar(Split(), 0, 0, 52, 5)] == ["track"]


@pytest.mark.parametrize(("count", "width"), [(14, 52), (30, 120), (90, 284), (7, 284)])
def test_day_chart(count, width):
    days = view(days=[usage(), Usage(), usage(dollars=(1, 0, 0))] * 30).usage_days[-count:]
    shapes, zones = parts.day_chart(days, ClaudeMeasure.COST, 5, 10, width, 40)
    bars = shapes[1:]
    assert min(b.x for b in bars) >= 5
    assert max(b.x + b.width for b in bars) == pytest.approx(5 + width, abs=0.05)
    assert min(b.y for b in bars) == pytest.approx(10, abs=0.01)
    assert all(b.y + b.height <= 50 for b in bars)
    assert (zones[0].x, zones[-1].x + zones[-1].width) == (5, pytest.approx(5 + width))
    for a, b in pairwise(zones):  # no gaps, in which the details would flicker
        assert a.x + a.width == pytest.approx(b.x)


def test_day_chart_without_anything():
    assert len(parts.day_chart([], ClaudeMeasure.COST, 0, 0, 52, 38)[0]) == 1
    shapes, zones = parts.day_chart(empty_view(NOW).usage_days[-14:], ClaudeMeasure.TOKENS, 0, 0, 52, 38)
    assert (len(shapes), len(zones)) == (1, 14)


@pytest.mark.parametrize(("count", "width"), [(7, 120), (30, 120), (90, 120), (30, 88), (90, 88)])
def test_narrow_charts_stay_in_their_width(count, width):
    days = view(days=[usage()] * 90).usage_days[-count:]
    shapes, zones = parts.narrow_day_chart(days, ClaudeMeasure.COST, 4, 10, width, 40)
    bars = shapes[1:]
    assert min(b.x for b in bars) == 4
    assert max(b.x + b.width for b in bars) == pytest.approx(4 + width, abs=0.05)
    assert (zones[0].x, zones[-1].x + zones[-1].width) == (4, pytest.approx(4 + width))
    for a, b in pairwise(zones):
        assert a.x + a.width == pytest.approx(b.x)
    # The middle of every bar is in the zone of its day.
    for i, zone in enumerate(zones):
        assert zone.contains(bars[3 * i].x + bars[3 * i].width / 2, 20)
    assert len(parts.narrow_day_chart([], ClaudeMeasure.COST, 0, 0, width, 40)[0]) == 1


@pytest.mark.parametrize("vertical", [True, False])
def test_several_limits_in_one_gadget(vertical):
    one = Drawing(30, 20, (Text(1, 2, "a"), Arc(5, 6, 4, 0, 90, "load", 1)))
    drawing = parts.in_a_row([("a", one), ("b", one), ("c", one)], vertical, 10, 4, 7)
    assert (drawing.width, drawing.height) == ((30, 80) if vertical else (110, 20))
    assert [(s.x, s.y) for s in drawing.shapes[:4:2]] == ([(1, 2), (1, 32)] if vertical else [(1, 2), (41, 2)])
    assert [tuple(p) for p in drawing.panes[::2]] == (
        [(-4, -4, 38, 28, 7), (-4, 56, 38, 28, 7)] if vertical else [(-4, -4, 38, 28, 7), (76, -4, 38, 28, 7)]
    )
    assert [z.key for z in drawing.zones] == ["a", "b", "c"]
    for a, b in pairwise(drawing.zones):  # no gaps between them
        assert (a.y + a.height == b.y) if vertical else (a.x + a.width == b.x)
    last = drawing.zones[-1]
    assert (last.x + last.width, last.y + last.height) == (drawing.width + 4, drawing.height + 4)
    assert parts.in_a_row([], vertical, 10) is None
