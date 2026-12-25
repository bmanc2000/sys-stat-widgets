"""The flyouts with graphs, on PCs of every shape."""

import pytest
from PySide6.QtCore import QPoint, Qt

from sys_stat_widgets import history
from sys_stat_widgets.config import Edge, GadgetId, StripConfig
from sys_stat_widgets.history import Trace
from sys_stat_widgets.model import Core, CoreKind, Gpu, History, Network, Reading, Topology
from sys_stat_widgets.placement import Display, Rect
from sys_stat_widgets.ui.designs.base import Graph, Line, Span, Text
from sys_stat_widgets.ui.graphs import GADGETS, draw_graphs, plot
from sys_stat_widgets.view import View
from tests import fake_pcs
from tests.test_sliver import NOW
from tests.test_ui import desk, hover, picture  # noqa: F401 - a fixture

ROOM = (1900.0, 1000.0)


def cores(performance: int, efficient: int = 0) -> tuple[Core, ...]:
    kind = CoreKind.PERFORMANCE if efficient else CoreKind.UNIFORM
    first = [Core(kind, ((0, i),)) for i in range(performance)]
    return (*first, *(Core(CoreKind.EFFICIENCY, ((1, i),)) for i in range(efficient)))


def view_with(topology: Topology, seconds: int = 90, load: float = 0.5, **reading) -> View:
    trace, last = Trace(), None
    for t in range(seconds):
        last = Reading(time=t, cpu=load, threads=(load,) * len(topology.threads), **reading)
        trace.add(last, topology)
    return View(NOW, topology, History((last,)), trace=trace)


def texts(drawing):
    return [s.text for s in drawing.shapes if isinstance(s, Text)]


def graphs_in(drawing):
    return [s for s in drawing.shapes if isinstance(s, Graph)]


@pytest.mark.parametrize(
    ("topology", "columns", "graphs"),
    [
        (cores(1), 1, True),
        (cores(4), 2, True),
        (cores(8), 2, True),
        (cores(8, 16), 3, True),
        (cores(2, 8), 2, True),
        (cores(16), 2, True),
        (cores(64), None, True),  # which depends on the font
        (cores(96), None, True),
        (cores(128), None, True),
        (cores(256), None, True),
    ],
)
def test_cores_fit_on_a_large_display(qapp, topology, columns, graphs):
    d = draw_graphs(GadgetId.CPU, view_with(Topology(topology)), 1, ROOM)
    assert d.width <= ROOM[0]
    assert d.height <= ROOM[1]
    names = [s for s in d.shapes if isinstance(s, Text) and s.color == "dim" and "min" not in s.text]
    assert len(names) == len(topology)
    assert columns in (None, len({s.x for s in names}))
    assert len(graphs_in(d)) == 1 + (len(topology) if graphs else 0)
    for shape in d.shapes:
        if isinstance(shape, Line):
            assert 14 <= shape.x1 < shape.x2 <= d.width - 13.9


@pytest.mark.parametrize("count", [1, 4, 6, 24, 32, 64, 128, 256])
@pytest.mark.parametrize("size", [(853, 480), (1280, 680), (720, 1240), (1920, 1040)])
@pytest.mark.parametrize("edge", [Edge.LEFT, Edge.TOP])
def test_flyout_with_any_number_of_cores_fits_beside_the_strip(desk, count, size, edge):  # noqa: F811
    area = Rect(0, 0, *size)
    desk.displays = [Display("only", area, area, True)]
    desk.start(view_with(Topology(cores(count)), 5), edge=edge)
    desk.controller.show_flyout(GadgetId.CPU)
    fly = desk.controller.flyout
    g = fly.geometry()
    assert g.left() >= 0
    assert g.top() >= 0
    assert g.right() < size[0]
    assert g.bottom() < size[1]
    assert not g.intersects(desk.strip.geometry())
    picture(fly)


def test_graphs_get_smaller_and_then_go(qapp):
    view = view_with(Topology(cores(128)))
    longest = [
        max(
            (g.points[-1][0] - g.points[0][0] for g in graphs_in(draw_graphs(GadgetId.CPU, view, 1, room))[1:]),
            default=0,
        )
        for room in (ROOM, (1000, 520), (900, 500))
    ]
    assert longest == [pytest.approx(54, abs=0.2), pytest.approx(30, abs=0.2), 0]


def test_performance_and_efficiency_cores_do_not_share_a_column(qapp):
    d = draw_graphs(GadgetId.CPU, view_with(Topology(cores(2, 8))), 1, ROOM)
    at = {s.text: s.x for s in d.shapes if isinstance(s, Text)}
    assert at["P1"] == at["P2"] < at["E1"] == at["E8"]


def test_a_busy_core_turns_red_and_no_reading_is_a_dash(qapp):
    busy = draw_graphs(GadgetId.CPU, view_with(Topology(cores(4)), load=0.95), 1, ROOM)
    assert [g.color for g in graphs_in(busy)] == ["load"] + ["hot"] * 4
    nothing = draw_graphs(GadgetId.CPU, View(NOW, Topology(cores(4)), History()), 1, ROOM)
    assert graphs_in(nothing) == []
    assert "CPU \N{EN DASH}" in texts(nothing)


def test_graphs_break_where_nothing_is_known(qapp):
    nan = float("nan")
    base, *runs = plot([0, 1, nan, nan, 1, 0.5, 0, nan, 1], 10, 20, 80, 12, 1, "load")
    assert (base.x1, base.x2, base.y1) == (10, 90, 31)
    assert [r.points for r in runs] == [((10, 31), (20, 21)), ((50, 21), (60, 26), (70, 31))]
    _, hanging = plot([0, 2], 0, 0, 10, 12, 1, "out", hanging=True)
    assert hanging.points == ((0, 1), (10, 11))  # no further than the top
    assert plot([nan, nan], 0, 0, 10, 12, 1, "load")[1:] == []


def test_one_and_five_minutes(qapp):
    view = view_with(Topology(cores(2)), seconds=300)
    counts = [len(graphs_in(draw_graphs(GadgetId.CPU, view, m, ROOM))[0].points) for m in (1, 5)]
    assert counts == [60, 300]


def test_graphics_card(qapp):
    card = fake_pcs.INTEGRATED
    gpu = Gpu(card, 0.42, card.memory_total // 2)
    d = draw_graphs(GadgetId.GPU, view_with(Topology(cores(2), (card,)), gpu=gpu, gpus=(gpu,)), 1, ROOM)
    assert "GPU 42%" in texts(d)
    assert "Video and shared memory" in texts(d)
    assert "8.1 of 16.1 GB" in texts(d)
    assert len(graphs_in(d)) == 2
    label, amount = (next(s for s in d.shapes if getattr(s, "text", "").startswith(t)) for t in ("Video", "8.1"))
    assert label.x + label.width < amount.x - amount.width


def test_network(qapp):
    trace = Trace()
    for t, mbps in enumerate((80, 12)):
        last = Reading(time=t, network=Network(mbps * 125_000, 0))
        trace.add(last, Topology())
    d = draw_graphs(GadgetId.NETWORK, View(NOW, Topology(), History((last,)), trace=trace), 1, ROOM)
    assert texts(d)[-6:] == ["Download", "12", "80", "Upload", "0", "0"]
    down, up = graphs_in(d)
    assert (down.color, up.color) == ("in", "out")
    assert down.base < up.base  # upload hangs from the line
    assert {y for _, y in up.points} == {up.base}


@pytest.mark.parametrize("gadget", GADGETS)
def test_switching_between_one_and_five_minutes(desk, qtbot, gadget):  # noqa: F811
    card = fake_pcs.DEDICATED
    gpu = Gpu(card, 0.42, 10)
    view = view_with(Topology(cores(2), (card,)), 200, gpu=gpu, gpus=(gpu,), network=Network(1e6, 1e6))
    desk.start(view)
    desk.strip.pointed_at.emit(gadget)
    fly = desk.controller.flyout
    before = graphs_in(fly.drawing)
    spot = next(s for s in fly.drawing.spots if s.action == Span(5))
    at = QPoint(round(spot.x + 5), round(spot.y + 5))
    hover(fly, at)
    assert fly.cursor().shape() == Qt.CursorShape.PointingHandCursor
    qtbot.mouseClick(fly, Qt.MouseButton.LeftButton, pos=at)
    assert len(graphs_in(fly.drawing)[0].points) == 200 > len(before[0].points)
    assert desk.saved == [StripConfig(graph_minutes=5)]
    assert fly.isVisible()


def test_graphs_go_on_while_open_and_cost_nothing_while_closed(desk, monkeypatch):  # noqa: F811
    topology = Topology(cores(2))
    desk.start(view_with(topology, 10))
    drawn = []
    real = draw_graphs
    monkeypatch.setattr("sys_stat_widgets.ui.graphs.draw_graphs", lambda *a: drawn.append(1) or real(*a))
    desk.controller.show_view(view_with(topology, 11))
    assert drawn == []
    desk.strip.pointed_at.emit(GadgetId.CPU)
    before = graphs_in(desk.controller.flyout.drawing)
    desk.controller.show_view(view_with(topology, 12))
    assert graphs_in(desk.controller.flyout.drawing) != before
    desk.controller.hide_flyout()
    drawn.clear()
    desk.controller.show_view(view_with(topology, 13))
    hover(desk.controller.flyout, QPoint(3, 3))
    assert drawn == []


def test_painting_draws_line_and_filling(desk):  # noqa: F811
    desk.start(view_with(Topology(cores(2)), 90, load=1.0))
    desk.strip.pointed_at.emit(GadgetId.CPU)
    image = picture(desk.controller.flyout)
    d = desk.controller.flyout.drawing
    graph = graphs_in(d)[0]
    x, top = round(graph.points[30][0]), round(graph.points[30][1])
    line, filling = image.pixelColor(x, top), image.pixelColor(x, top + 15)
    assert line.lightness() > filling.lightness() + 60
    assert history.CPU == "cpu"
