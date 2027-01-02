"""Claude's gadgets in the four designs."""

import math
from dataclasses import replace
from datetime import timedelta
from itertools import pairwise

import pytest

from sys_stat_widgets.claude.models import Split, Usage
from sys_stat_widgets.claude.view import empty_view
from sys_stat_widgets.colors import Pair
from sys_stat_widgets.config import CLAUDE_DAYS, CLAUDE_GADGETS, ClaudeMeasure, ClaudeSplit, Design
from sys_stat_widgets.ui.designs import claude, get_design
from sys_stat_widgets.ui.designs.base import Arc, Box, Circle, Text
from sys_stat_widgets.view import UNKNOWN
from tests.claude.sample import NOW, TODAY, empty_limit, limit, usage, view
from tests.test_sliver import make_view

pytestmark = pytest.mark.usefixtures("qapp")  # measuring text needs it

LIMITS, USAGE, DAYS = CLAUDE_GADGETS
SLIVER, DIALS, PANELS, WIDE = Design
ONE = view([limit()])
BOTH_WAYS = pytest.mark.parametrize("vertical", [True, False])
OLD = replace(limit(state="stale", age=47), reset_text="Resets in 2h 14m · 47 min old")
WAITING = replace(limit(state="reset"), used_pct=None, reset_text="Has reset, waiting for new data")


def draw(design, gadget, v=ONE, vertical=True, **chosen):
    """``chosen`` are the measure, split and chart_days."""
    everything = replace(make_view(), claude=replace(v, **chosen))
    return get_design(design).draw(gadget, vertical, everything)


def arrange(design, v, vertical=True):
    return get_design(design).arrange([(g, draw(design, g, v, vertical)) for g in CLAUDE_GADGETS], vertical)


def texts(drawing):
    return [s.lead + s.text for s in drawing.shapes if isinstance(s, Text)]


def boxes(drawing, *colors):
    return [s for s in drawing.shapes if isinstance(s, Box) and s.color in colors]


def arcs(drawing):
    return [s for s in drawing.shapes if isinstance(s, Arc)]


def check_texts(drawing):
    """Every text is inside the gadget, and beside the others on its line."""
    lines = {}
    for s in drawing.shapes:
        if isinstance(s, Text):
            left = s.x - s.width * {"left": 0, "center": 0.5, "right": 1}[s.align]
            lines.setdefault(round(s.y), []).append((left, left + s.width, s.text))
        elif isinstance(s, Circle):
            lines.setdefault(round(s.y + 3.5), []).append((s.x - s.radius, s.x + s.radius, "dot"))
    for line in lines.values():
        line.sort()
        assert line[0][0] >= -0.01, line
        assert line[-1][1] <= drawing.width + 0.01, line
        assert all(a[1] + 2 <= b[0] for a, b in pairwise(line)), line
    assert max(lines) <= drawing.height
    assert all(b - a >= 10 for a, b in pairwise(sorted(lines))), sorted(lines)


# --- every design -----------------------------------------------------------------------------


@pytest.mark.parametrize("design", Design)
def test_nothing_is_drawn_before_there_is_a_view(design):
    assert [get_design(design).draw(g, True, make_view()) for g in CLAUDE_GADGETS] == [None] * 3


@pytest.mark.parametrize(
    ("design", "vertical", "size", "panes"),
    [
        (SLIVER, True, (64, 8 + 37 + 13 + 37 + 13 + 62 + 13 + 57 + 8), 1),
        (SLIVER, False, (2 * 10 + 2 * 72 + 124 + 100 + 3 * 18, 64), 1),
        (PANELS, True, (136, 38 + 38 + 76 + 86 + 4 * 16 + 3 * 6), 4),
        (PANELS, False, (4 * 136 + 3 * 6, 112), 4),
        (DIALS, True, (104, 3 * 104 + 94 + 3 * 6), 4),
        (DIALS, False, (4 * 104 + 3 * 6, 104), 4),
        (WIDE, True, (300, 118 + 162 + 162 + 2 * 6), 3),
        (WIDE, False, (3 * 300 + 2 * 6, 150), 3),
    ],
)
def test_layout(design, vertical, size, panes):
    layout = arrange(design, view(), vertical)
    assert (layout.width, layout.height) == size
    assert len(layout.panes) == panes
    ends = [(p.y, p.y + p.height) if vertical else (p.x, p.x + p.width) for p in layout.panes]
    assert ends[0][0] == 0
    assert ends[-1][1] == (layout.height if vertical else layout.width)
    assert all(b[0] - a[1] == 6 for a, b in pairwise(ends))
    assert {p.width if vertical else p.height for p in layout.panes} == {size[0] if vertical else size[1]}


def test_glass_of_dials():
    assert [p.radius for p in arrange(DIALS, view()).panes] == [52, 52, 52, 14]


@BOTH_WAYS
@pytest.mark.parametrize("design", Design)
def test_each_limit_is_a_zone(design, vertical):
    rows = [limit(), limit("seven_day"), limit("seven_day_opus"), limit("seven_day_sonnet")]
    drawing = draw(design, LIMITS, view(rows), vertical)
    assert [z.key for z in drawing.zones] == [r.key for r in rows]
    assert all(z.apart and not z.switch for z in drawing.zones)
    assert draw(design, LIMITS, view([]), vertical) is None
    marks = arcs(drawing)[::2] if design is DIALS else boxes(drawing, "track")
    for zone, mark in zip(drawing.zones, marks, strict=True):
        assert [z for z in drawing.zones if z.contains(mark.x + 1, mark.y)] == [zone]


@BOTH_WAYS
@pytest.mark.parametrize("design", Design)
def test_old_numbers_have_a_dot_and_a_dim_percentage(design, vertical):
    def marks(v):
        drawing = draw(design, LIMITS, v, vertical)
        percent = next(s for s in drawing.shapes if isinstance(s, Text) and s.text == "23%")
        return percent.color, [s.color for s in drawing.shapes if isinstance(s, Circle)]

    assert marks(ONE) == ("ink", [])
    assert marks(view([OLD])) == ("dim", ["warn"])
    assert marks(view([limit()], refresh_error="Couldn't refresh")) == ("ink", ["warn"])


@BOTH_WAYS
@pytest.mark.parametrize("design", Design)
def test_limits_without_a_number(real_fonts, design, vertical):
    waiting, empty = {
        SLIVER: ("waiting", "no data"),
        DIALS: ("waiting", "no data"),
        PANELS: ("Waiting for new data", "No data yet"),
        WIDE: (WAITING.reset_text, empty_limit().reset_text),
    }[design]
    for row, text in ((WAITING, waiting), (empty_limit(), empty)):
        drawing = draw(design, LIMITS, view([row]), vertical)
        assert texts(drawing)[-1] == text
        assert not any("%" in t for t in texts(drawing))
        assert [s.color for s in drawing.shapes if isinstance(s, Arc | Box)] == ["track"]


@BOTH_WAYS
@pytest.mark.parametrize("design", [DIALS, PANELS, WIDE])
def test_chart_follows_the_range(design, vertical):
    for days in CLAUDE_DAYS:
        drawing = draw(design, DAYS, vertical=vertical, chart_days=days)
        first = TODAY - timedelta(days=days - 1)
        keys = [z.key for z in drawing.zones if not z.switch]
        assert keys == [(first + timedelta(days=i)).isoformat() for i in range(days)]
        assert texts(drawing)[0].endswith(f"{days} days")
        assert claude.chart_days(design, days) == days


@pytest.mark.parametrize("design", [DIALS, PANELS])
def test_chart_follows_the_measure(real_fonts, design):
    v = view(days=[usage()] * 60 + [Usage(untyped_tokens=5_000_000)])
    assert texts(draw(design, DAYS, v)) == ["30 days", "$1,357"]
    assert texts(draw(design, DAYS, v, measure=ClaudeMeasure.TOKENS)) == ["30 days", "1.5B"]


BIG = usage(999_900_000, 999_900_000, 999_900_000, (60_000.0, 39_000.0, 900.0))
AMOUNTS = [
    BIG,
    usage(dollars=(1234.0, 0, 0)),
    usage(99_900_000, 99_900_000, 99_900_000, (9999.0, 9999.0, 9999.0)),
    usage(99_900_000, 99_900_000, 99_900_000, (99_900.0, 99_900.0, 99_900.0)),
    usage(99_900_000, 99_900_000, 99_900_000, (0.001, 0.001, 0.001)),
    replace(BIG, untyped_tokens=999_900_000),
    Usage(Split(1, 1, 1, 1)),
    Usage(),
]


@BOTH_WAYS
@pytest.mark.parametrize("design", Design)
def test_every_text_about_usage_fits(real_fonts, design, vertical):
    for some in AMOUNTS:
        for v in (view(days=[some] * 90), view(days=[some])):
            check_texts(draw(design, USAGE, v, vertical))
            for days in CLAUDE_DAYS:
                for measure in ClaudeMeasure:
                    for split in ClaudeSplit:
                        check_texts(draw(design, DAYS, v, vertical, measure=measure, split=split, chart_days=days))


@BOTH_WAYS
@pytest.mark.parametrize("design", Design)
def test_every_text_about_limits_fits(real_fonts, design, vertical):
    keys = ("five_hour", "seven_day", "seven_day_sonnet", "seven_day_oauth_apps", "seven_day_a_very_long_name_of_it")
    # Every hour of a week, so the widest day and time are there in any time zone.
    resets = [timedelta(hours=23, minutes=59), *(timedelta(hours=h, minutes=30) for h in range(24, 8 * 24))]
    rows = [(keys[1], r) for r in resets] + [(k, resets[0]) for k in keys]
    limits = [limit(k, 100.0, "bad", s, r) for k, r in rows for s in ("fresh", "stale")]
    limits += [replace(WAITING, key=k, short_label=limit(k).short_label) for k in keys] + [empty_limit(k) for k in keys]
    if design is WIDE:
        limits += [replace(r, reset_text=f"{r.reset_text} · 9999h old") for r in limits]
    for row in limits:
        for error in (None, "error"):
            v = view([row], refresh_error=error, plan="A plan with a name that is much too long for it")
            check_texts(draw(design, LIMITS, v, vertical))


# --- Sliver -----------------------------------------------------------------------------------


@pytest.mark.parametrize("design", Design)
@BOTH_WAYS
def test_limits_by_load(design, vertical):
    pair = Pair("#4fb3ff", "#ff5a4f")
    used = (0.0, 50.0, 100.0)
    rows = [limit(k, p, "bad") for k, p in zip(("five_hour", "seven_day", "seven_day_opus"), used, strict=True)]
    drawn = draw(design, LIMITS, view(rows), vertical, limit_colors=pair)
    colors = [s.color for s in drawn.shapes if isinstance(s, Box | Arc) and s.color.startswith("#")]
    assert colors == [pair.at(p / 100) for p in used if p or design is not DIALS]  # an empty ring has no arc
    assert not [s for s in drawn.shapes if s.color == "hot"]
    assert not [s for s in drawn.shapes if isinstance(s, Text) and s.color.startswith("#")]
    old = draw(design, LIMITS, view([OLD]), vertical, limit_colors=pair)
    percent = next(s for s in old.shapes if isinstance(s, Text) and s.text == "23%")
    assert percent.color == "dim"
    assert [s.color for s in old.shapes if isinstance(s, Circle)] == ["warn"]  # which is about its age
    assert draw(design, LIMITS, view([WAITING]), vertical, limit_colors=pair)


def test_sliver_limits(real_fonts):
    assert texts(draw(SLIVER, LIMITS)) == ["5h", "23%", "2h 14m"]
    v = view([limit("seven_day_opus", 91.0, "bad", resets_in=timedelta(hours=38))])
    drawing = draw(SLIVER, LIMITS, v)
    assert texts(drawing)[:2] == ["Opus", "91%"]
    assert texts(drawing)[2].endswith((" AM", " PM"))
    assert [(b.color, b.width) for b in boxes(drawing, "load", "warn", "hot")] == [("hot", pytest.approx(47.3))]
    assert boxes(draw(SLIVER, LIMITS, view()), "warn")[0].width == pytest.approx(0.64 * 52, abs=0.1)
    assert texts(draw(SLIVER, LIMITS, vertical=False)) == ["5h", "23%", "resets in", "2h 14m"]
    assert texts(draw(SLIVER, LIMITS, v, vertical=False))[2] == "resets"


def test_sliver_today(real_fonts):
    drawing = draw(SLIVER, USAGE)
    assert texts(drawing) == ["Today", "$47", "New", "1.0M", "W", "3.0M", "R", "49.0M"]
    bars = boxes(drawing, "load", "out", "in")
    assert [b.color for b in bars] == ["load", "out", "in"]
    assert bars[0].width > bars[1].width > bars[2].width  # by cost, though most tokens are cache reads
    flat = texts(draw(SLIVER, USAGE, vertical=False))
    assert flat == ["Today", "$47", "New", "1.0M", "Write", "3.0M", "Read", "49.0M"]


def test_sliver_always_shows_two_weeks(real_fonts):
    v = view(days=[usage()] * 20 + [Usage(untyped_tokens=5_000_000)])
    cost, tokens = draw(SLIVER, DAYS, v, chart_days=90), draw(SLIVER, DAYS, v, measure=ClaudeMeasure.TOKENS)
    assert texts(cost) == ["14 d", "$608"]
    assert texts(tokens) == ["14 d", "694M"]
    assert not boxes(cost, "dim")
    assert len(boxes(tokens, "dim")) == 1
    assert [z.key for z in cost.zones] == [(TODAY - timedelta(days=13 - i)).isoformat() for i in range(14)]
    assert claude.chart_days(SLIVER, 90) == 14


# --- Panels -----------------------------------------------------------------------------------


@BOTH_WAYS
def test_panels_limits(real_fonts, vertical):
    assert texts(draw(PANELS, LIMITS, vertical=vertical)) == ["5-hour", "23%", "Resets in 2h 14m"]
    v = view([limit("seven_day_opus", 91.0, "bad", resets_in=timedelta(hours=38))])
    drawing = draw(PANELS, LIMITS, v, vertical)
    name, percent, reset = texts(drawing)
    assert (name, percent) == ("Weekly · Opus", "91%")
    assert reset.startswith("Resets ")
    assert reset.endswith((" AM", " PM"))
    track, filled = boxes(drawing, "track", "hot")
    assert (track.width, filled.width) == (120, pytest.approx(0.91 * 120, abs=0.1))
    assert len(texts(draw(PANELS, LIMITS, view([limit(resets_in=None)]), vertical))) == 2
    assert texts(draw(PANELS, LIMITS, view([OLD]), vertical))[-1] == "47 min old"


@BOTH_WAYS
def test_panels_today(real_fonts, vertical):
    drawing = draw(PANELS, USAGE, vertical=vertical)
    rows = ["New", "1.0M", "$20", "Write", "3.0M", "$17", "Read", "49.0M", "$9.80"]
    assert texts(drawing) == ["Today", "$47", *rows]
    assert [b.color for b in drawing.shapes if isinstance(b, Box)] == ["load", "out", "in"] * 2


def test_panels_today_without_a_known_cost():
    unknown = usage(dollars=(0, 0, 0))
    shown = texts(draw(PANELS, USAGE, view(days=[unknown])))
    assert [t for t in shown if t in (UNKNOWN, "$0")] == [UNKNOWN] * 4
    partly = usage(read=0, dollars=(20.0, 0, 0))
    assert texts(draw(PANELS, USAGE, view(days=[partly])))[4::3] == ["$20", UNKNOWN, "$0"]


# --- Dials ------------------------------------------------------------------------------------


def test_dials_limits(real_fonts):
    drawing = draw(DIALS, LIMITS)
    assert texts(drawing) == ["23%", "5-hour", "2h 14m"]
    track, share = arcs(drawing)
    assert (track.color, track.end - track.start) == ("track", 360)
    assert (share.color, share.start, share.end) == ("load", 0, pytest.approx(0.23 * 360, abs=0.1))
    full = draw(DIALS, LIMITS, view([limit("seven_day_opus", 100.0, "bad")]))
    assert texts(full)[:2] == ["100%", "Opus"]
    assert (arcs(full)[1].color, arcs(full)[1].end) == ("hot", 360)
    assert len(arcs(draw(DIALS, LIMITS, view([limit(pct=0.0)])))) == 1


def test_dials_today():
    drawing = draw(DIALS, USAGE)
    assert texts(drawing) == ["Today", "$47", "W 3.0M", "R 49.0M"]
    rings = arcs(drawing)
    assert [a.color for a in rings] == ["load", "out", "in"]
    lengths = [a.end - a.start for a in rings]
    assert lengths == sorted(lengths, reverse=True)  # by cost, though most tokens are cache reads
    assert sum(lengths) + 3 * 4 == pytest.approx(360, abs=0.3)


def test_ring_of_today_when_a_part_is_small_or_missing():
    def ring(*dollars):
        return arcs(draw(DIALS, USAGE, view(days=[usage(dollars=dollars)])))

    assert min(a.end - a.start for a in ring(1000.0, 0.001, 0.001)) >= 2
    assert [(a.color, a.end - a.start) for a in ring(5.0, 0, 0)] == [("load", 360)]
    assert [a.color for a in ring(0, 0, 0)] == ["track"]
    assert UNKNOWN in texts(draw(DIALS, USAGE, view(days=[usage(dollars=(0, 0, 0))])))


def test_every_text_stays_inside_the_ring(real_fonts):
    keys = ("five_hour", "seven_day", "seven_day_sonnet", "seven_day_oauth_apps", "seven_day_a_very_long_name_of_it")
    resets = (timedelta(hours=23, minutes=59), timedelta(days=6, minutes=30), timedelta(days=5, hours=11, minutes=30))
    rows = [limit(k, 100.0, "bad", "stale", r) for k in keys for r in resets] + [WAITING, empty_limit()]
    pictures = [draw(DIALS, LIMITS, view([r])) for r in rows]
    small = [a for a in AMOUNTS if a.total_tokens < 1e9]
    pictures += [draw(DIALS, USAGE, view(days=[u])) for u in small]
    for drawing in pictures:
        written = [s for s in drawing.shapes if isinstance(s, Text)]
        for s in written:
            assert (s.x, s.align) == (48, "center")
            # Digits and capitals are about 0.7 of the size high, and nothing here reaches far below the baseline.
            farthest = max(abs(s.y - 48), abs(s.y - 0.7 * s.size - 48))
            assert math.hypot(s.width / 2, farthest) <= 39, s
        for dot in (s for s in drawing.shapes if isinstance(s, Circle)):
            assert dot.y + dot.radius <= 48 + 39
            assert dot.y - dot.radius >= max(s.y for s in written) + 2


# --- Wide -------------------------------------------------------------------------------------


@BOTH_WAYS
@pytest.mark.parametrize("count", [1, 2, 3, 4, 7])
def test_wide_limits_share_a_pane(vertical, count):
    v = view([limit(f"seven_day_{i}") for i in range(count)])
    drawing = draw(WIDE, LIMITS, v, vertical)
    assert drawing.panes == ()
    assert drawing.width == (284 if vertical else 300 * (1 + (count - 1) // 3) - 16)
    assert vertical or drawing.height == 134
    lowest = max(s.y for s in drawing.shapes if isinstance(s, Text))
    assert lowest <= drawing.height
    assert not vertical or drawing.height - lowest == 2
    for z in drawing.zones:
        assert sum(other.contains(z.x + 1, z.y + z.height / 2) for other in drawing.zones) == 1


def test_wide_limits(real_fonts):
    v = view([limit(), limit("seven_day_opus", 91.0, "bad", resets_in=timedelta(hours=38))])
    first = ["Claude plan limits", "Max plan", "Current session (5-hour)", "23%", v.limits[0].reset_text]
    drawing = draw(WIDE, LIMITS, v)
    assert texts(drawing) == [*first, "Weekly · Opus", "91%", "Resets Sat 2:00 AM"]
    assert [b.color for b in boxes(drawing, "load", "warn", "hot")] == ["load", "hot"]
    assert texts(draw(WIDE, LIMITS, view(plan=None)))[:2] == ["Claude plan limits", "Current session (5-hour)"]
    assert texts(draw(WIDE, LIMITS, view([OLD])))[-1].endswith("47 min old")


@BOTH_WAYS
def test_wide_table(vertical):
    drawing = draw(WIDE, USAGE, view(days=[usage()] * 30), vertical)
    # fmt: off
    assert texts(drawing) == [
        "Tokens", "Today", "7 days", "30 days",
        "New (input + output)", "1.0M", "7.0M", "30.0M",
        "Cache write", "3.0M", "21.0M", "90.0M",
        "Cache read", "49.0M", "343.0M", "1.5B",
        "Total", "53.0M", "371.0M", "1.6B",
        "Estimated cost", "$47", "$328", "$1,404",
        "Share of tokens", "Share of cost",
    ]
    # fmt: on
    split = [b for b in boxes(drawing, "load", "out", "in") if b.x >= 84]
    assert [b.color for b in split] == ["load", "out", "in"] * 2
    assert split[2].width > split[1].width > split[0].width  # by tokens
    assert split[3].width > split[4].width > split[5].width  # by cost
    assert [z.key for z in drawing.zones] == ["today", "week", "month"]
    for name, key in (("Today", "today"), ("7 days", "week"), ("30 days", "month")):
        s = next(s for s in drawing.shapes if isinstance(s, Text) and s.text == name)
        assert [z.key for z in drawing.zones if z.contains(s.x - 1, s.y)] == [key]
    assert claude.default_zone(WIDE, USAGE) == "month"
    assert {claude.default_zone(d, g) for d in Design for g in CLAUDE_GADGETS if (d, g) != (WIDE, USAGE)} == {""}


def test_wide_tokens_of_unknown_type_get_a_row(real_fonts):
    shown = texts(draw(WIDE, USAGE, view(days=[Usage(untyped_tokens=5_000_000), usage()])))
    at = shown.index("Type unknown")
    assert shown[at : at + 4] == ["Type unknown", "0", "5.0M", "5.0M"]
    assert "Type unknown" not in texts(draw(WIDE, USAGE))


def test_wide_unknown_cost():
    v = view(days=[Usage(untyped_tokens=5_000_000)])
    shown = texts(draw(WIDE, USAGE, v))
    at = shown.index("Estimated cost")
    assert shown[at + 1 : at + 4] == [UNKNOWN] * 3
    assert UNKNOWN in texts(draw(WIDE, DAYS, v))


def test_wide_chart():
    shown = texts(draw(WIDE, DAYS))
    assert shown[:3] == ["Last 30 days", "Estimated cost", "$47"]
    assert shown[-2:] == ["Wed, Nov 25", "Today"]
    tokens = draw(WIDE, DAYS, view(days=[usage()] * 90), measure=ClaudeMeasure.TOKENS)
    assert texts(tokens)[:3] == ["Last 30 days", "Tokens", "1.6B"]
    assert texts(draw(WIDE, DAYS, empty_view(NOW)))[2] == "$0"


def test_wide_switches():
    drawing = draw(WIDE, DAYS, measure=ClaudeMeasure.TOKENS, chart_days=90)
    switches = [z for z in drawing.zones if z.switch]
    assert [claude.switched(z.key) for z in switches] == [
        {"claude_measure": ClaudeMeasure.COST},
        {"claude_measure": ClaudeMeasure.TOKENS},
        {"claude_split": ClaudeSplit.TYPE},
        {"claude_split": ClaudeSplit.MODEL},
        {"claude_days": 7},
        {"claude_days": 30},
        {"claude_days": 90},
    ]
    chosen = [b.x for b in boxes(drawing, "track") if b.height == 18]
    assert [z.key for z in switches if z.x in chosen] == ["measure:tokens", "split:type", "days:90"]
    for z in switches:
        assert sum(other.contains(z.x + 1, z.y + 1) for other in drawing.zones) == 1


# --- bars by model ----------------------------------------------------------------------------

MODELS = {"Opus 5.6": (30, 50.0), "Sonnet 5.6": (40, 30.0), "Haiku 5.5": (20, 10.0), "Fable 5.2": (5, 9.0)}
MODEL_BARS = ("model1", "model2", "model3", "model4", "dim")


def by_model(models, untyped=0):
    tokens, cost = (sum(m[i] for m in models.values()) for i in (0, 1))
    return Usage(Split(cache_read=tokens - untyped), Split(cache_read=cost), untyped, by_model=models)


def bars(drawing):
    """The parts of the last bar, from the bottom: color and height."""
    parts = [s for s in boxes(drawing, *MODEL_BARS, "load", "out", "in") if s.height != 7]
    last = max(s.x for s in parts)
    return [(s.color, s.height) for s in sorted(parts, key=lambda s: -s.y) if s.x == last]


@BOTH_WAYS
@pytest.mark.parametrize("design", Design)
def test_bars_by_model(design, vertical):
    v = view(days=[by_model(MODELS | {"gpt-x": (55, 0.0), "Opus 5": (50, 1.0)})])
    cost = bars(draw(design, DAYS, v, vertical, split=ClaudeSplit.MODEL))
    # By size from the bottom; the colors go by name: Fable, Haiku, Opus, Sonnet.
    assert [color for color, _ in cost] == ["model3", "model4", "model2", "model1", "dim"]
    heights = [height for _, height in cost]
    assert heights == sorted(heights, reverse=True)
    tokens = draw(design, DAYS, v, vertical, split=ClaudeSplit.MODEL, measure=ClaudeMeasure.TOKENS)
    assert [color for color, _ in bars(tokens)] == ["model3", "model4", "model2", "model1", "dim"]
    assert max(bars(tokens), key=lambda b: b[1])[0] == "dim"  # the models without a price are there
    assert {color for color, _ in bars(draw(design, DAYS, v, vertical))} <= {"load", "out", "in"}


def test_older_tokens_count_with_their_model():
    v = view(days=[by_model({"Opus 5.6": (100, 0.0)}, untyped=100), by_model({"Opus 5.6": (50, 1.0)})])
    drawing = draw(PANELS, DAYS, v, split=ClaudeSplit.MODEL, measure=ClaudeMeasure.TOKENS)
    old, new = boxes(drawing, *MODEL_BARS)
    assert old.color == new.color == "model1"
    assert old.height > 1.9 * new.height


@BOTH_WAYS
def test_wide_legend(real_fonts, vertical):
    def legend(models, **chosen):
        drawing = draw(WIDE, DAYS, view(days=[by_model(models)]), vertical, split=ClaudeSplit.MODEL, **chosen)
        check_texts(drawing)
        swatches = [s for s in boxes(drawing, *MODEL_BARS) if s.height == 7]
        names = [s.text for s in drawing.shapes if isinstance(s, Text) and s.y == 50]
        assert min(b.y for b in boxes(drawing, *MODEL_BARS) if b.height != 7) >= max(s.y for s in swatches) + 7
        return drawing, list(zip(names, (s.color for s in swatches), strict=True))

    four = [("Opus 5.6", "model3"), ("Sonnet 5.6", "model4"), ("Haiku 5.5", "model2"), ("Fable 5.2", "model1")]
    drawing, shown = legend(MODELS)
    assert shown == four
    plain = draw(WIDE, DAYS, vertical=vertical)
    assert (drawing.width, drawing.height) == (plain.width, plain.height)
    assert not any(isinstance(s, Text) and s.y == 50 for s in plain.shapes)
    more = MODELS | {"gpt-x": (1, 0.0)}
    for days in CLAUDE_DAYS:
        for measure in ClaudeMeasure:
            assert legend(more, chart_days=days, measure=measure)[1] == [*four, ("Other", "dim")]
    long = {f"unknown-model-with-a-long-name-{i}": (1, 1.0) for i in range(4)}
    assert all("…" in name for name, _ in legend(long)[1])
    mixed = legend({"Opus 5.6": (1, 2.0), "a-model-with-quite-a-long-name-v2": (1, 1.0)})[1]
    assert mixed[0][0] == "Opus 5.6"


def test_nothing_used_has_no_legend():
    drawing = draw(WIDE, DAYS, empty_view(NOW), split=ClaudeSplit.MODEL)
    assert not boxes(drawing, *MODEL_BARS)
