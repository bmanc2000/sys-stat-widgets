"""Claude's gadgets in the strip: their parts, switches and pop-ups, on Qt's offscreen platform."""

from dataclasses import replace

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtWidgets import QApplication

from sys_stat_widgets.claude.details import Details, Row, Table, gadget_details
from sys_stat_widgets.config import CLAUDE_GADGETS, ClaudeMeasure, ClaudeSplit, Design, Edge, GadgetId, StripConfig
from sys_stat_widgets.ui import toolbar
from sys_stat_widgets.ui.claude_tables import draw_claude_details, wrap
from sys_stat_widgets.ui.designs.base import Box, Circle, Text
from tests.claude.sample import TODAY, limit, usage, view
from tests.test_sliver import make_view
from tests.test_ui import Desk, hover, picture

LIMITS, USAGE, DAYS = CLAUDE_GADGETS
LEFT_BUTTON = Qt.MouseButton.LeftButton


@pytest.fixture
def desk(qtbot):
    d = Desk()
    d.switched = []
    d.controller.switched.connect(d.switched.append)

    def start(claude=None, order=tuple(GadgetId), **config):
        d.start(replace(make_view(), claude=claude or view()), order=order, **config)

    d.show = start
    yield d
    d.controller.close()


def point_of(desk, gadget, key):
    """The middle of a zone, in the window."""
    strip = desk.strip
    place = next(p for p in strip.layout_.places if p.gadget is gadget)
    z = next(z for z in strip._drawings[gadget].zones if z.key == key)
    x, y = place.x + place.inset + z.x + z.width / 2, place.y + place.inset + z.y + z.height / 2
    return QPointF(x * strip.scale, y * strip.scale).toPoint()


def said(desk):
    fly = desk.controller.flyout
    return fly.drawing.shapes[0].text if fly.isVisible() else None


@pytest.mark.parametrize("edge", [Edge.RIGHT, Edge.TOP])
@pytest.mark.parametrize("design", Design)
def test_every_part_says_what_it_is_about(desk, design, edge):
    desk.show(design=design, edge=edge, order=CLAUDE_GADGETS)
    hover(desk.strip, point_of(desk, LIMITS, "five_hour"))
    assert said(desk) == "Current session (5-hour) 23%"
    hover(desk.strip, point_of(desk, LIMITS, "seven_day"))
    assert said(desk) == "Weekly · all models 64%"
    hover(desk.strip, point_of(desk, DAYS, TODAY.isoformat()))
    assert said(desk) == "Thu, Dec 24"
    hover(desk.strip, desk.middle(USAGE) - QPoint(0, 0 if design is not Design.WIDE else 10))
    assert said(desk) in ("Today", "Last 7 days")
    picture(desk.strip)
    picture(desk.controller.flyout)


def test_pop_up_opens_beside_the_limit_it_is_about(desk):
    desk.show(design=Design.PANELS, order=CLAUDE_GADGETS)
    whole = desk.strip.gadget_rect(LIMITS)
    first, second = (desk.strip.part_rect(LIMITS, key) for key in ("five_hour", "seven_day"))
    assert whole.contains(first)
    assert whole.contains(second)
    assert first.bottom() <= second.top()
    assert desk.strip.part_rect(LIMITS, "gone") == whole
    assert desk.strip.part_rect(DAYS, TODAY.isoformat()) == desk.strip.gadget_rect(DAYS)
    assert desk.strip.part_rect(GadgetId.CPU, "") is None


def test_days_change_the_pop_up_without_closing_it(desk, monkeypatch):
    desk.show()
    hover(desk.strip, point_of(desk, DAYS, TODAY.isoformat()))
    hidden = []
    monkeypatch.setattr(desk.controller.flyout, "hide", lambda: hidden.append(1))
    titles = set()
    for zone in desk.strip._drawings[DAYS].zones:
        hover(desk.strip, point_of(desk, DAYS, zone.key))
        titles.add(said(desk))
    assert len(titles) == 14
    assert hidden == []


def test_heading_of_the_limits_leaves_the_pop_up_alone(desk):
    desk.show(design=Design.WIDE)
    heading = desk.strip.gadget_rect(LIMITS).topLeft() + QPoint(30, 14)
    hover(desk.strip, heading)
    assert said(desk) is None
    hover(desk.strip, point_of(desk, LIMITS, "seven_day"))
    hover(desk.strip, heading)
    assert said(desk) == "Weekly · all models 64%"


def test_open_pop_up_follows_the_numbers(desk):
    opus = limit("seven_day_opus", 40.0)
    desk.show(view([limit(), opus]))
    hover(desk.strip, point_of(desk, LIMITS, "seven_day_opus"))
    assert said(desk) == "Weekly · Opus 40%"
    everything = desk.controller.view
    desk.controller.show_view(replace(everything, claude=view([limit(), replace(opus, used_pct=41.0)])))
    assert said(desk) == "Weekly · Opus 41%"
    desk.controller.show_view(replace(everything, claude=view([limit()])))  # the limit went away
    assert said(desk) is None


@pytest.mark.parametrize("edge", [Edge.RIGHT, Edge.TOP])
def test_switches(desk, qtbot, edge):
    desk.show(design=Design.WIDE, edge=edge, order=CLAUDE_GADGETS)
    strip = desk.strip
    hover(strip, point_of(desk, DAYS, TODAY.isoformat()))
    assert strip.cursor().shape() is Qt.CursorShape.ArrowCursor
    assert said(desk)
    hover(strip, point_of(desk, DAYS, "days:7"))
    assert strip.cursor().shape() is Qt.CursorShape.PointingHandCursor
    assert said(desk) is None
    assert desk.controller.toolbar.isVisible()
    qtbot.mouseClick(strip, LEFT_BUTTON, pos=point_of(desk, DAYS, "days:7"))
    qtbot.mouseClick(strip, LEFT_BUTTON, pos=point_of(desk, DAYS, "measure:tokens"))
    qtbot.mouseClick(strip, LEFT_BUTTON, pos=point_of(desk, DAYS, "split:model"))
    wanted = [{"claude_days": 7}, {"claude_measure": ClaudeMeasure.TOKENS}, {"claude_split": ClaudeSplit.MODEL}]
    assert desk.switched == wanted
    qtbot.mouseClick(strip, LEFT_BUTTON, pos=point_of(desk, DAYS, TODAY.isoformat()))
    qtbot.mouseClick(strip, LEFT_BUTTON, pos=point_of(desk, USAGE, "week"))
    assert (desk.switched, desk.saved, desk.opened) == (wanted, [], [])
    hover(strip, point_of(desk, USAGE, "week"))
    assert strip.cursor().shape() is Qt.CursorShape.ArrowCursor
    assert said(desk) == "Last 7 days"


def test_part_under_the_pointer_is_marked(desk):
    desk.show()
    key = desk.strip._drawings[DAYS].zones[5].key
    empty = point_of(desk, DAYS, key)
    before = picture(desk.strip)
    hover(desk.strip, empty)
    marked = picture(desk.strip)
    assert marked.pixelColor(empty) != before.pixelColor(empty)
    assert marked.pixelColor(empty - QPoint(12, 0)) == before.pixelColor(empty - QPoint(12, 0))
    hover(desk.strip, point_of(desk, LIMITS, "seven_day"))  # which is like a gadget of its own
    assert picture(desk.strip) == before
    hover(desk.strip, empty)
    QApplication.sendEvent(desk.strip, QEvent(QEvent.Type.Leave))
    assert picture(desk.strip) == before


def test_the_same_numbers_are_not_drawn_again(desk):
    desk.show()
    before = desk.strip._drawings[DAYS]
    everything = desk.controller.view
    assert desk.strip.draw(StripConfig(order=CLAUDE_GADGETS))[DAYS] is before
    other = replace(everything, claude=view(days=[usage()] * 3))
    desk.controller.show_view(other)
    assert desk.strip._drawings[DAYS] != before


def test_refresh_is_offered_only_with_a_claude_gadget(desk, qtbot):
    desk.show()
    bar, asked = desk.controller.toolbar, []
    desk.controller.refresh_requested.connect(lambda: asked.append(1))
    hover(desk.strip, desk.middle(USAGE))
    assert bar.size().toTuple() == (32, 136)
    picture(bar)
    qtbot.mouseClick(bar, LEFT_BUTTON, pos=bar.button_rect(toolbar.REFRESH).center().toPoint())
    assert asked == [1]
    desk.controller.set_config(StripConfig())
    assert not desk.controller.shows_claude
    assert bar.size().toTuple() == (32, 110)


# --- the pop-up's tables ----------------------------------------------------------------------


def test_tables_and_notes(real_fonts):
    v = view([limit()])
    drawing = draw_claude_details(gadget_details(USAGE, "", v, 14))
    colors = [s.color for s in drawing.shapes if isinstance(s, Box) and s.width == 8]
    assert colors == ["load", "load", "out", "in"]
    texts = [s for s in drawing.shapes if isinstance(s, Text)]
    assert not any(isinstance(s, Circle) for s in drawing.shapes)
    for s in texts:
        left = s.x - (s.width if s.align == "right" else 0)
        assert left >= 13.9
        assert left + s.width <= drawing.width - 13.9
        assert s.y < drawing.height
    rules = [s for s in drawing.shapes if isinstance(s, Box) and s.height == 1]
    assert len(rules) == 1


def test_a_table_without_rows_and_a_least_width(qapp):
    plain = draw_claude_details(Details("Title"))
    assert draw_claude_details(Details("Title", Table(()))) == plain
    assert draw_claude_details(Details("Title"), 500).width == 500
    more = draw_claude_details(Details("Title", Table((Row(("a", "b")),)), Table((Row(("c",)),)), "note"))
    assert [s.text for s in more.shapes] == ["Title", "a", "b", "c", "note"]


def test_two_tables_with_the_same_columns_line_up(real_fonts):
    drawing = draw_claude_details(gadget_details(USAGE, "", view(), 14))
    heads = [s for s in drawing.shapes if isinstance(s, Text) and s.text in ("Tokens", "of tokens", "of cost")]
    assert len({(s.text, s.x) for s in heads}) == 3
    assert len(heads) == 6


def test_a_pop_up_with_many_models_fits_a_display(real_fonts):
    models = {f"some-unknown-model-of-another-maker-{i}": (10**9, 1000.0) for i in range(40)}
    everything = {"guessed_tokens": 10**9, "unpriced_tokens": 10**9, "untyped_tokens": 10**9}
    v = view(days=[usage(by_model=models, **everything)], split=ClaudeSplit.MODEL)
    drawing = draw_claude_details(gadget_details(USAGE, "", v, 14))
    assert drawing.height < 600
    assert drawing.width < 540


def test_wrap(real_fonts):
    assert wrap("one two\nthree", 1000) == ["one two", "three"]
    assert wrap("one two three", 60) == ["one two", "three"]
    assert wrap("averyverylongword", 5) == ["averyverylongword"]
