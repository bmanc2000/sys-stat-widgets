"""Colors by load: how they are mixed, which gadgets have them, and that plain drawings stay as they were."""

import itertools
import json
import math
from dataclasses import replace

import pytest
from PySide6.QtGui import QColor, QImage, QPainter

from sys_stat_widgets.claude.view import MODEL_COLORS, OTHER_MODELS
from sys_stat_widgets.colors import PRESETS, Colors, Pair, _lab, _linear_parts, _written, luminance, on_light
from sys_stat_widgets.config import COLOR_GADGETS, Config, Design, GadgetId, NetworkColors, Theme
from sys_stat_widgets.model import Memory
from sys_stat_widgets.ui import theme as themes
from sys_stat_widgets.ui.designs import get_design
from sys_stat_widgets.ui.designs.base import Arc, Box, Browsing, Graph, Line, Path, Text, load_color, paint, runs
from sys_stat_widgets.ui.graphs import draw_graphs
from sys_stat_widgets.view import download, upload
from tests import plain_drawings
from tests.fake_pcs import GB

pytestmark = pytest.mark.usefixtures("qapp")  # fonts need it

LOW, HIGH = "#4fb3ff", "#ff5a4f"
PAIR = Pair(LOW, HIGH)
ON = Colors.chosen(Config(color_by_load=True))
SPEED = replace(ON, network=NetworkColors.SPEED)
BOTH_WAYS = pytest.mark.parametrize("vertical", [True, False])
ROOM = (1900.0, 1000.0)


def view(colors=ON):
    return replace(plain_drawings.fixed_view(), colors=colors)


def draw(design, gadget, vertical=True, colors=ON):
    return get_design(design).draw(gadget, vertical, view(colors), Browsing())


def popup(gadget, colors=ON):
    return draw_graphs(gadget, view(colors), 1, ROOM)


def graphs(drawing):
    """The lines of its graphs, whichever shape a design uses for them."""
    return [s for s in drawing.shapes if isinstance(s, Graph) or (isinstance(s, Path) and s.line)]


def halves(drawing):
    """The graphs of downloads and those of uploads. Each has a gap where nothing was known."""
    shapes = graphs(drawing)
    assert len(shapes) == 4
    return shapes[:2], shapes[2:]


def used_colors(drawing):
    colors = {s.color for s in drawing.shapes}
    return colors | {s.lead_color for s in drawing.shapes if isinstance(s, Text) and s.lead}


# --- mixing -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "mixed"),
    [
        ("Blue to red", ["#4fb3ff", "#70aeef", "#93a5d6", "#bf94ad", "#df7e85", "#ff5a4f"]),
        ("Violet to yellow", ["#8b7cff", "#9489f3", "#a399e1", "#c0b1be", "#dcc497", "#ffd84d"]),
        ("Mint to blue", ["#8df0c8", "#82e5d0", "#71d5da", "#57bae9", "#419ef4", "#2f7bff"]),
    ],
)
def test_colors_are_mixed_as_in_the_mockup(name, mixed):
    assert [Pair(*PRESETS[name]).at(part) for part in (0, 0.1, 0.25, 0.5, 0.73, 1)] == mixed


def test_values_out_of_range_and_the_ends():
    for pair in (Pair(*p) for p in PRESETS.values()):
        assert (pair.at(-1), pair.at(0), pair.at(1), pair.at(7)) == (pair.low, pair.low, pair.high, pair.high)
        assert [place for place, _ in pair.stops()] == [0, 0.25, 0.5, 0.75, 1]
    assert PAIR.at(0.501) is PAIR.at(0.499)  # kept, not mixed again
    assert load_color(0.95) == "hot"
    assert load_color(0.95, PAIR) == PAIR.at(0.95) != HIGH


def test_presets_are_those_of_the_mockup():
    page = (plain_drawings.FIXTURE.parents[2] / "mockups" / "colors.html").read_text(encoding="utf-8")
    pairs = ",".join(f"['{name}','{low}','{high}']" for name, (low, high) in PRESETS.items())
    assert f"const PAIRS=[{pairs}];" in page
    assert next(iter(PRESETS.values())) == (Config().color_low, Config().color_high)


def test_colors_are_off_until_chosen():
    assert Colors.chosen(Config()) is None
    assert ON.gadgets == set(COLOR_GADGETS)
    assert ON.network is NetworkColors.DIRECTION


# --- plain ------------------------------------------------------------------------------------


def test_plain_drawings_are_as_before_there_were_colors(monkeypatch):
    """All but those with the new letters and figures."""
    monkeypatch.setattr(themes, "text_width", plain_drawings.widths_without_a_font)
    before = json.loads(plain_drawings.FIXTURE.read_text(encoding="utf-8"))
    now = plain_drawings.codes()
    assert len(before) > 40
    assert now == before


@BOTH_WAYS
def test_gadgets_without_color_are_plain(vertical):
    only_cpu = replace(ON, gadgets=frozenset({GadgetId.CPU}))
    for design, gadget in itertools.product(Design, COLOR_GADGETS):
        plain = draw(design, gadget, vertical, None)
        assert (draw(design, gadget, vertical, only_cpu) == plain) == (gadget is not GadgetId.CPU)
    for gadget in (GadgetId.GPU, GadgetId.NETWORK):
        assert popup(gadget, only_cpu) == popup(gadget, None)


@BOTH_WAYS
def test_clock_and_calendar_have_no_colors(vertical):
    for design, gadget in itertools.product(Design, (GadgetId.CLOCK, GadgetId.CALENDAR)):
        assert draw(design, gadget, vertical) == draw(design, gadget, vertical, None)


# --- by load ----------------------------------------------------------------------------------


@BOTH_WAYS
@pytest.mark.parametrize("gadget", COLOR_GADGETS)
@pytest.mark.parametrize("design", Design)
def test_no_plain_color_is_left(design, gadget, vertical):
    for colors in (ON, SPEED):
        used = used_colors(draw(design, gadget, vertical, colors))
        assert not used & {"in", "out", "hot"}
        assert any(c.startswith("#") for c in used) or any(g.ramp for g in graphs(draw(design, gadget, vertical)))


@BOTH_WAYS
@pytest.mark.parametrize("design", Design)
def test_only_places_and_sizes_stay_the_same(design, vertical):
    for gadget in COLOR_GADGETS:
        plain, colored = draw(design, gadget, vertical, None), draw(design, gadget, vertical)
        assert (plain.width, plain.height, len(plain.shapes)) == (colored.width, colored.height, len(colored.shapes))


@BOTH_WAYS
@pytest.mark.parametrize("design", Design)
def test_every_core_has_the_color_of_its_load(design, vertical):
    shapes = draw(design, GadgetId.CPU, vertical).shapes
    marks = {s.color for s in shapes if isinstance(s, Box | Line) and s.color.startswith("#")}
    v = view()
    reading = v.reading
    loads = [*reading.threads, *reading.core_loads(v.topology)]
    assert len(marks) > 5
    assert marks <= {PAIR.at(load) for load in loads if load is not None}


@BOTH_WAYS
@pytest.mark.parametrize("design", [Design.PANELS, Design.WIDE])
def test_graphs_of_totals_go_from_low_at_the_bottom_to_high_at_full_scale(design, vertical):
    for gadget in (GadgetId.CPU, GadgetId.MEMORY, GadgetId.GPU):
        d = draw(design, gadget, vertical)
        shapes = [s for s in d.shapes if isinstance(s, Path | Graph)]
        assert shapes
        for s in shapes:
            assert s.ramp.pair == PAIR
            assert s.ramp.high < s.ramp.low <= d.height
            assert all(s.ramp.high - 0.6 <= y <= s.ramp.low + 0.6 for _, y in s.points)


def test_popups():
    shapes = graphs(popup(GadgetId.CPU))
    assert all(total.ramp.pair == PAIR for total in shapes[:2])  # around a gap
    cores = shapes[2:]
    v = view()
    loads = {PAIR.at(load) for load in v.reading.core_loads(v.topology)}
    assert cores
    assert all(c.ramp is None and c.color in loads for c in cores)
    assert all(g.ramp.pair == PAIR for g in graphs(popup(GadgetId.GPU)))


def test_cached_memory_is_gray():
    v = view()
    known = Memory(26 * GB, 64 * GB, free=16 * GB)
    v = replace(v, history=replace(v.history, readings=(replace(v.reading, memory=known),)))
    for design in (Design.PANELS, Design.WIDE):
        boxes = [s for s in get_design(design).draw(GadgetId.MEMORY, True, v, Browsing()).shapes if isinstance(s, Box)]
        assert [b.color for b in boxes[:3]] == ["track", PAIR.at(26 / 64), "ink"]
        assert boxes[2].opacity < 0.5


def test_figures_keep_the_color_of_text():
    for design, gadget, vertical in itertools.product(Design, COLOR_GADGETS, (True, False)):
        texts = [s for s in draw(design, gadget, vertical).shapes if isinstance(s, Text)]
        assert {t.color for t in texts} <= {"ink", "dim"}
        assert {t.lead_color for t in texts if t.lead.strip() in ("R", "W")} <= {"dim"}


# --- network ----------------------------------------------------------------------------------


@pytest.mark.parametrize("colors", [None, ON, SPEED])
@BOTH_WAYS
def test_letters_stand_beside_the_halves_of_every_network_graph(colors, vertical):
    drawings = [draw(d, GadgetId.NETWORK, vertical, colors) for d in (Design.SLIVER, Design.PANELS, Design.WIDE)]
    for d in (*drawings, popup(GadgetId.NETWORK, colors)):
        down, up = halves(d)
        (above,), (below,) = ([s for s in d.shapes if isinstance(s, Text) and s.text == letter] for letter in "DU")
        assert above.color == below.color == "dim"
        assert above.size == below.size == 9
        line = max(y for g in down for _, y in g.points)  # both graphs begin there
        assert above.y <= line
        assert below.y - 7 >= line - 1
        assert below.y <= d.height
        left = min(x for g in (*down, *up) for x, _ in g.points)
        for letter in (above, below):
            assert letter.x + 6.5 <= left  # the width of a D in Segoe UI at this size
    assert not {"D", "U"} & {
        s.text for s in draw(Design.DIALS, GadgetId.NETWORK, vertical, colors).shapes if isinstance(s, Text)
    }


@BOTH_WAYS
def test_one_color_per_direction(vertical):
    for d in (*(draw(d, GadgetId.NETWORK, vertical) for d in Design if d is not Design.DIALS), popup(GadgetId.NETWORK)):
        down, up = halves(d)
        assert {(g.color, g.ramp) for g in down} == {(LOW, None)}
        assert {(g.color, g.ramp) for g in up} == {(HIGH, None)}
    arcs = [s.color for s in draw(Design.DIALS, GadgetId.NETWORK, vertical).shapes if isinstance(s, Arc)]
    assert [c for c in arcs if c != "track"] == [LOW, HIGH]
    for design in Design:
        leads = {
            t.lead.strip(): t.lead_color for t in draw(design, GadgetId.NETWORK, vertical).shapes if isinstance(t, Text)
        }
        assert (leads["↓"], leads["↑"]) == (LOW, HIGH)


@BOTH_WAYS
def test_colors_by_speed_have_one_scale_for_both_directions(vertical):
    designs = (Design.SLIVER, Design.PANELS, Design.WIDE)
    for d in (*(draw(d, GadgetId.NETWORK, vertical, SPEED) for d in designs), popup(GadgetId.NETWORK, SPEED)):
        (down,), (up,) = ({g.ramp for g in half} for half in halves(d))
        assert down.pair == up.pair == PAIR
        assert down.high < down.low <= up.low
        assert up.high > up.low
        assert down.low - down.high == pytest.approx(up.high - up.low, rel=0.1)


@pytest.mark.parametrize("colors", [None, ON, SPEED])
@BOTH_WAYS
def test_uploads_hang_beneath_downloads_on_the_same_scale_in_wide(colors, vertical):
    v = view(colors)
    down, up = halves(draw(Design.WIDE, GadgetId.NETWORK, vertical, colors))
    assert {g.base for g in up} == {down[0].base + 1}
    assert all(y <= g.base for g in down for _, y in g.points)
    assert all(y >= g.base for g in up for _, y in g.points)
    pixels = {
        speed: abs(half[-1].points[-1][1] - half[-1].base) / speed(v.reading)
        for half, speed in ((down, download), (up, upload))
    }
    assert pixels[download] == pytest.approx(pixels[upload], rel=0.05)


# --- painting ---------------------------------------------------------------------------------


def painted(shapes, theme=Theme.DARK):
    image = QImage(40, 100, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    p = QPainter(image)
    paint(p, shapes, theme)
    p.end()
    return image


@pytest.mark.parametrize("theme", Theme)
def test_a_gradient_is_painted_from_the_bottom_up(theme):
    image = painted(runs([1.0, 1.0], 0, 100, 40, -100, 1, PAIR), theme)
    bottom, top = image.pixelColor(20, 97), image.pixelColor(20, 3)
    assert bottom.blue() > bottom.red()
    assert top.red() > top.blue()
    assert 0 < bottom.alpha() < 255  # the filling is fainter than the line


def contrast(one, other):
    light, dark = sorted((luminance(one), luminance(other)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def hue(color):
    _, a, b = _lab(color)
    return math.degrees(math.atan2(b, a))


OWN = [("#ffffff", "#ffff00"), ("#00ffff", "#ff00ff"), ("#00ff00", "#000000"), ("#0000ff", "#fffde0")]


@pytest.mark.parametrize("pair", [*PRESETS.values(), *OWN])
def test_colors_can_be_seen_in_the_light_theme(pair):
    glass = themes.color(Theme.LIGHT, "tint")
    track = painted([Box(0, 0, 40, 100, "tint"), Box(0, 0, 40, 100, "track")], Theme.LIGHT).pixelColor(20, 50)
    for step in range(101):
        color = Pair(*pair).at(step / 100)
        shown = themes.color(Theme.LIGHT, color).name()
        assert contrast(shown, glass.name()) >= 3
        assert contrast(shown, track.name()) >= 2.95
        _, a, b = _lab(shown)
        if shown != color and math.hypot(a, b) > 0.03:  # gray has no hue
            assert abs((hue(shown) - hue(color) + 180) % 360 - 180) < 3


def test_the_light_theme_changes_only_what_is_painted():
    assert painted([Box(0, 0, 40, 100, LOW)], Theme.DARK).pixelColor(20, 50) == QColor(LOW)
    assert painted([Box(0, 0, 40, 100, LOW)], Theme.LIGHT).pixelColor(20, 50) == QColor(on_light(LOW)) != QColor(LOW)
    assert on_light("#102030") == "#102030"  # dark enough
    graph = runs([1.0, 1.0], 0, 100, 40, -100, 1, PAIR)
    top = {theme: painted(graph, theme).pixelColor(20, 0) for theme in Theme}
    assert top[Theme.LIGHT].lightness() < top[Theme.DARK].lightness()
    for name in ("load", "in", "out", "hot"):  # these are made for it
        assert themes.color(Theme.LIGHT, name).name() == themes._PALETTES[Theme.LIGHT][name]


# --- Claude's models --------------------------------------------------------------------------

# How colors look with full color vision and with the common kinds of color blindness (Machado and others, 2009).
SIGHT = {
    "full": ((1, 0, 0), (0, 1, 0), (0, 0, 1)),
    "protan": ((0.152286, 1.052583, -0.204868), (0.114503, 0.786281, 0.099216), (-0.003882, -0.048116, 1.051998)),
    "deutan": ((0.367322, 0.860646, -0.227968), (0.280085, 0.672501, 0.047413), (-0.011820, 0.042940, 0.968881)),
}


def over(theme, name, under):
    """A color of the theme on another one, as ``#rrggbb``."""
    top, below = themes.color(theme, name), QColor(under)
    alpha = top.alphaF()
    parts = zip(top.getRgb()[:3], below.getRgb()[:3], strict=True)
    return "#" + "".join(f"{round(a * alpha + b * (1 - alpha)):02x}" for a, b in parts)


def apart(a, b, sight):
    """How different two colors look: 100 times their distance in OKLab."""
    seen = (
        _lab(_written(sum(m * c for m, c in zip(row, _linear_parts(x), strict=True)) for row in SIGHT[sight]))
        for x in (a, b)
    )
    return 100 * math.dist(*seen)


@pytest.mark.parametrize("theme", Theme)
def test_colors_of_models(theme):
    tint = themes.color(theme, "tint").name()
    models = [themes.color(theme, name).name() for name in MODEL_COLORS]
    glass = QColor(themes.color(theme, "tint", 0.62))  # over the background of the pictures in the docs
    under = QColor("#2f7480")
    parts = zip(glass.getRgb()[:3], under.getRgb()[:3], strict=True)
    pane = "#" + "".join(f"{round(a * 0.62 + b * 0.38):02x}" for a, b in parts)
    for color, behind in itertools.product(models, (tint, pane)):
        low, high = sorted((luminance(color), luminance(behind)))
        assert (high + 0.05) / (low + 0.05) >= 3, (color, behind)
    others = over(theme, OTHER_MODELS, tint)
    limits = [themes.color(theme, name).name() for name in ("warn", "hot")]
    for sight in SIGHT:
        least = 15 if sight == "full" else 8
        for a, b in itertools.combinations(models, 2):
            assert apart(a, b, sight) >= least, (sight, a, b)
        for a in models:
            assert apart(a, others, sight) >= min(least, 14), (sight, a)
        for a, b in itertools.product(models, limits):
            assert apart(a, b, sight) >= least, (sight, a, b)
