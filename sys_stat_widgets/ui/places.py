"""Puts all strips in their places together, so that they never cover each other, and reserves space for them.

A strip that changes asks for ``refit``, and every strip that has to move because of it does. The rules are in
``placement.arrange``; the space is reserved once for each edge, however many strips are there.
"""

import math
from contextlib import contextmanager
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, QTimer

from sys_stat_widgets import placement
from sys_stat_widgets.config import Align, Edge, GadgetId, StripConfig
from sys_stat_widgets.placement import Group, Rect
from sys_stat_widgets.ui.designs import get_design
from sys_stat_widgets.ui.displays import current_displays
from sys_stat_widgets.win32.appbar import AppBars

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from sys_stat_widgets.placement import Display, Placed, Target
    from sys_stat_widgets.ui.designs.base import Drawing, Layout
    from sys_stat_widgets.ui.strip import Strip

type _Band = tuple[str, Edge]  # an edge of a display, by its identity

SPACE_AFTER_MS = 700  # after the last of several quick changes, so that other windows move only once


@dataclass(frozen=True, slots=True)
class Fit:
    """What of a strip there is room for, and how large that is."""

    drawings: dict[GadgetId, Drawing]  # also those left out
    layout: Layout
    scale: float
    left_out: tuple[GadgetId, ...]
    width: int
    height: int


class Content:
    """The drawings of a strip in one direction, and how large it is with the first of them."""

    def __init__(self, config: StripConfig, drawings: dict[GadgetId, Drawing]) -> None:
        self.drawings = drawings
        self._design, self._vertical = get_design(config.design), config.upright
        self._items = list(drawings.items())
        self._layouts: dict[int, Layout] = {}

    def layout(self, count: int) -> Layout:
        if count not in self._layouts:
            self._layouts[count] = self._design.arrange(self._items[:count], self._vertical)
        return self._layouts[count]

    def size(self, count: int) -> tuple[float, float]:
        layout = self.layout(count)
        return layout.width, layout.height

    def group(self, config: StripConfig) -> Group:
        return Group(config.edge, config.align, config.along, len(self._items), self.size)

    def fit(self, count: int, scale: float) -> Fit:
        width, height = (math.ceil(round(v * scale, 3)) for v in self.size(count))
        left_out = tuple(g for g, _ in self._items[count:])
        return Fit(self.drawings, self.layout(count), scale, left_out, width, height)

    def alone(self, work: Rect) -> Fit:
        """For a strip that floats, and has the whole display to itself."""
        along = int(self._vertical)
        room = work.height if self._vertical else work.width
        return self.fit(*placement.fit(lambda n: self.size(n)[along], len(self._items), room))


class Places(QObject):
    def __init__(
        self,
        displays: Callable[[], tuple[Display, ...]] = current_displays,
        appbars: AppBars | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._all_displays = displays
        self._appbars = appbars or AppBars()
        self._strips: list[Strip] = []
        self._reserved: dict[_Band, Rect] = {}  # the space reserved now
        self._freed: dict[_Band, tuple[Rect, Rect]] = {}  # given back, and the work area at that moment
        self._held = 0
        self._waiting = False
        self._again_timer = self._timer(0, self._reserve_again)
        self._space_timer = self._timer(SPACE_AFTER_MS, self.refit)

    def _timer(self, delay: int, action: Callable[[], None]) -> QTimer:
        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.setInterval(delay)
        timer.timeout.connect(action)
        return timer

    def add(self, strip: Strip) -> None:
        self._strips.append(strip)

    def remove(self, strip: Strip) -> None:
        if strip in self._strips:
            self._strips.remove(strip)
            self.refit()

    @contextmanager
    def held(self) -> Iterator[None]:
        """Several strips change at once: place them when all of them have."""
        self._held += 1
        try:
            yield
        finally:
            self._held -= 1
            if not self._held and self._waiting:
                self.refit()

    def more_to_come(self) -> None:
        """The user is probably not done, so change the thickness of reserved space only when nothing more comes."""
        self._space_timer.start()

    # --- displays and reserved space ----------------------------------------------------------

    def displays(self) -> tuple[Display, ...]:
        """With the space reserved for the strips counted as free: that is where they go."""
        displays = self._all_displays()
        work = {d.identity: d.work for d in displays}
        for band, (_, stale) in tuple(self._freed.items()):
            # Qt learns a little later that the space is free again. Until then its work area is the old one.
            if work.get(band[0]) != stale:
                del self._freed[band]
        spaces = [*self._reserved.items(), *((band, space) for band, (space, _) in self._freed.items())]
        for (identity, _), space in spaces:
            if identity in work:
                work[identity] = work[identity].union(space)
        return tuple(replace(d, work=work[d.identity]) for d in displays)

    def _areas(self, display: Display) -> dict[Edge, Rect]:
        """What the strips at each edge of a display can use."""
        spaces = {edge: space for (identity, edge), space in self._reserved.items() if identity == display.identity}
        return {
            edge: placement.edge_area(display.work, spaces[edge], edge) if edge in spaces else display.work
            for edge in Edge
        }

    def _reserve(self, display: Display, edge: Edge, strips: list[Strip], thickness: int) -> None:
        """Reserve one band for all strips that ask for it at an edge."""
        band = display.identity, edge
        # Displays start at the same point in Qt's units and in pixels; within them everything is scaled.
        left, top, pixels = display.area.x, display.area.y, display.pixels
        bar = self._appbars.at(*band)
        handles = [s.backing.handle() for s in strips]
        # Another window takes over only when it must: Windows would move all others twice.
        hwnd = bar.hwnd if bar.hwnd in handles else handles[0]
        area = bar.reserve(hwnd, edge, left, top, math.ceil(round(thickness * pixels, 3)))
        self._freed.pop(band, None)
        if area is None:
            self._reserved.pop(band, None)
            return
        x, y = left + round((area.left - left) / pixels), top + round((area.top - top) / pixels)
        right, bottom = left + round((area.right - left) / pixels), top + round((area.bottom - top) / pixels)
        self._reserved[band] = Rect(x, y, right - x, bottom - y)

    def _give_back(self, band: _Band) -> None:
        space = self._reserved.pop(band, None)
        work = next((d.work for d in self._all_displays() if d.identity == band[0]), None)
        if space is not None and work is not None:
            self._freed[band] = space, work
        self._appbars.at(*band).release()

    def explorer_started(self) -> None:
        """It is Explorer that keeps the list of who reserves space. Every strip hears of it, so once for all."""
        self._again_timer.start()

    def _reserve_again(self) -> None:
        for band in tuple(self._reserved):
            self._give_back(band)
        self.refit()

    # --- placing ------------------------------------------------------------------------------

    def refit(self) -> None:
        """Work out size, scale and place of all strips again. Needed when content, settings or displays change."""
        if self._held:
            self._waiting = True
            return
        self._waiting = False
        displays = self.displays()
        if not displays:
            return
        there: dict[str, list[tuple[Strip, Content]]] = {}
        floating = []
        for strip in self._ranked():
            display = placement.find_display(displays, strip.config.display)
            if strip.config.edge is Edge.FLOAT:
                floating.append((strip, display))
            else:
                there.setdefault(display.identity, []).append((strip, strip.content()))
        here = [(d, there[d.identity]) for d in displays if d.identity in there]
        placed = {d.identity: self._arrange(d, strips) for d, strips in here}
        self._reserve_all(here, placed)
        for display, strips in here:
            for (strip, content), p in zip(strips, placed[display.identity], strict=True):
                strip.put(content.fit(p.count, p.scale), p.rect)
        for strip, display in floating:
            fit = strip.content().alone(display.work)
            strip.put(fit, _float(strip.config, display, fit))

    def _ranked(self) -> list[Strip]:
        """The strips that have a place now, in the order of the settings."""
        return sorted((s for s in self._strips if s.takes_place and s.ready), key=lambda s: s.number)

    def _arrange(self, display: Display, strips: list[tuple[Strip, Content]]) -> list[Placed]:
        return placement.arrange([content.group(s.config) for s, content in strips], self._areas(display))

    def _reserve_all(
        self, here: list[tuple[Display, list[tuple[Strip, Content]]]], placed: dict[str, list[Placed]]
    ) -> None:
        """Reserve what the strips need, and arrange them within what Windows gave. Changes ``placed``."""
        for _ in range(2):  # less room makes the strips thinner
            wanted: dict[_Band, tuple[Display, list[Strip], int]] = {}
            for display, strips in here:
                for (strip, _), p in zip(strips, placed[display.identity], strict=True):
                    if p.count and strip.reserves:
                        band = display.identity, strip.config.edge
                        thickness = p.rect.width if strip.vertical else p.rect.height
                        _, sharing, most = wanted.get(band, (display, [], 0))
                        wanted[band] = display, [*sharing, strip], max(most, thickness)
            # First what is given back, as Windows lets a window reserve space only once.
            kept = True
            for band in tuple(self._reserved):
                handles = [s.backing.handle() for s in wanted[band][1]] if band in wanted else []
                if self._appbars.at(*band).hwnd not in handles:
                    self._give_back(band)
                    kept = False
            if kept and self._space_timer.isActive() and wanted.keys() == self._reserved.keys():
                return  # only the thickness can be different
            for (_, edge), (display, strips, thickness) in wanted.items():
                self._reserve(display, edge, strips, thickness)
            before = dict(placed)
            for display, strips in here:
                placed[display.identity] = self._arrange(display, strips)
            if placed == before:
                return

    # --- while one is dragged -----------------------------------------------------------------

    def landing(self, strip: Strip, target: Target, content: Content) -> Placed:
        """Where a strip would be at ``target``, beside those that are there."""
        groups, own = self._with(strip, target, content)
        return placement.arrange(groups, self._areas(target.display))[own]

    def land(self, strip: Strip, target: Target, content: Content, begin: float) -> Target:
        """Where along the edge it goes when it is dropped with its beginning at ``begin``."""
        groups, own = self._with(strip, target, content)
        return placement.land(groups, self._areas(target.display), own, target, begin)

    def drop(self, strip: Strip, display: str, edge: Edge, part: float) -> StripConfig:
        """The settings of a strip that is dropped in the map of the settings window.

        ``part`` of the edge's free length lies before it. It lands like one that is dragged there.
        """
        config = replace(strip.config, edge=edge, display=display)
        displays = self.displays()
        if not displays or not strip.ready:
            return replace(config, align=Align.FREE, along=part)
        at = placement.find_display(displays, display)
        target = placement.Target(at, edge, strip.config.align, strip.config.along)
        content = Content(config, strip.draw(config))
        area, vertical = at.work, placement.is_vertical(edge)
        size = self.landing(strip, target, content).rect
        begin = area.y + part * (area.height - size.height) if vertical else area.x + part * (area.width - size.width)
        target = self.land(strip, target, content, begin)
        return replace(config, align=target.align, along=target.along)

    def steer(self, strip: Strip, way: Edge) -> dict[int, StripConfig]:
        """The settings that change when an arrow key moves a docked strip in that map, by the number of each strip.

        It goes from where it is now. One that is hidden has no such place, and goes from the one in its settings.
        """
        displays, config = self.displays(), strip.config
        if not displays:
            return {}
        here = placement.find_display(displays, config.display)
        part = placement.part_of(config)
        lengthwise = placement.is_vertical(config.edge) != placement.is_vertical(way)  # along its edge
        beside = [
            s
            for s in self._ranked()
            if s.config.edge is not Edge.FLOAT
            and placement.find_display(displays, s.config.display).identity == here.identity
        ]
        if strip in beside:
            groups, areas, own = [s.content().group(s.config) for s in beside], self._areas(here), beside.index(strip)
            now = placement.arrange(groups, areas)[own]
            if now.count:
                changes = placement.slide(groups, areas, own, way) if lengthwise else None
                if changes is not None:
                    return {
                        beside[i].number: replace(beside[i].config, align=align, along=along)
                        for i, (align, along) in changes.items()
                    }
                part = placement.part_at(now.rect, config.edge, areas[config.edge])
                if lengthwise:  # it is at the end, though perhaps beside an upright one in the corner
                    part = 0.0 if way in (Edge.LEFT, Edge.TOP) else 1.0
        to = placement.step(displays, here, config.edge, part, way)
        if to.display is not here or to.edge is not config.edge:
            display = config.display if to.display is here else to.display.identity
            return {strip.number: self.drop(strip, display, to.edge, placement.part_of(to))}
        return {strip.number: replace(config, align=to.align, along=to.along)} if lengthwise else {}

    def place_of(self, strip: Strip) -> tuple[str, Rect] | None:
        """The display a strip is on, and its place there; ``None`` while it is not shown."""
        display = strip.display()
        g = strip.geometry()
        shown = strip.takes_place and strip.ready and display is not None
        return (display.identity, Rect(g.x(), g.y(), g.width(), g.height())) if shown else None

    def tight(self, strips: list[Strip]) -> bool:
        """Whether these would have to shrink, or leave gadgets out, to be together at the first one's edge."""
        displays = self.displays()
        if not displays or not all(s.ready for s in strips):
            return False
        display = placement.find_display(displays, strips[0].config.display)
        groups = [s.content().group(s.config) for s in strips]
        placed = placement.arrange(groups, dict.fromkeys(Edge, display.work))
        return any(p.scale < 1 or p.count < g.count for p, g in zip(placed, groups, strict=True))

    def _with(self, strip: Strip, target: Target, content: Content) -> tuple[list[Group], int]:
        displays = self.displays()
        config = replace(strip.config, edge=target.edge, align=target.align, along=target.along)
        before, after = [], []
        for other in self._ranked():
            if other is strip or other.config.edge is Edge.FLOAT:
                continue
            if placement.find_display(displays, other.config.display).identity == target.display.identity:
                side = before if other.number < strip.number else after
                side.append(other.content().group(other.config))
        return [*before, content.group(config), *after], len(before)


def _float(config: StripConfig, display: Display, fit: Fit) -> Rect:
    # A remembered position means nothing on another display.
    known = not config.display or placement.match_display((display,), config.display) is not None
    x, y = (config.x, config.y) if known else (display.work.width - fit.width - 24, 24)
    return placement.float_at(display, x, y, fit.width, fit.height)
