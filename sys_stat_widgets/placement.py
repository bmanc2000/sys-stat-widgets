"""Where the strips, their toolbar and its flyout go. Pure geometry: no Windows, no Qt.

All rectangles share one coordinate system in which displays may lie left of or above the main one, so coordinates can
be negative. Sizes are in the display's own units: a display at 150% is as large as its scaled size.
"""

import math
from collections import Counter
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from sys_stat_widgets.config import Align, Edge

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping, Sequence

    from sys_stat_widgets.config import StripConfig

SNAP = 44  # how near the pointer must be to an edge to dock there
PULL = 48  # how far the pointer must pull a docked strip away from its edge to undock it
_ATTRACTS = 16  # how near the start, middle or end of an edge the strip must be to go exactly there
MARGIN = 16  # room a docked strip leaves free along its edge before it starts to shrink
MIN_SCALE = 0.75
GROUP_GAP = 6  # between groups, as between the panes of one
_TOOLBAR_GAP = 2
_TOOLBAR_INSET = 4
_FLYOUT_GAP = 12
_FLYOUT_GAP_PAST_TOOLBAR = 42
_FLYOUT_MARGIN = 4
STEP = 0.05  # what an arrow key moves a group in the map, of its edge's free length or of the display
_LEAST_STEP = 8  # where there is hardly any free length
_AT = " @ "  # between a display's name and the output it is connected to


@dataclass(frozen=True, slots=True)
class Rect:
    x: int
    y: int
    width: int
    height: int

    @property
    def right(self) -> int:
        return self.x + self.width

    @property
    def bottom(self) -> int:
        return self.y + self.height

    def distance(self, x: float, y: float) -> float:
        """How far a point is outside; 0 if it is inside."""
        dx = max(self.x - x, 0, x - (self.right - 1))
        dy = max(self.y - y, 0, y - (self.bottom - 1))
        return math.hypot(dx, dy)

    def union(self, other: Rect) -> Rect:
        """The smallest rectangle that holds both."""
        x, y = min(self.x, other.x), min(self.y, other.y)
        return Rect(x, y, max(self.right, other.right) - x, max(self.bottom, other.bottom) - y)

    def overlaps(self, other: Rect) -> bool:
        return self.x < other.right and other.x < self.right and self.y < other.bottom and other.y < self.bottom


@dataclass(frozen=True, slots=True)
class Display:
    identity: str  # hardware identity, see ``identify``
    area: Rect
    work: Rect  # the area without the taskbar
    primary: bool = False
    pixels: float = 1  # physical pixels per unit: 1.5 at 150%
    name: str = ""  # as people know it


def identify(manufacturer: str, model: str, serial: str, output: str) -> str:
    """A name for a display that stays the same when displays are renumbered.

    ``output`` is Windows' name for the connection. It is part of the name of a display without a serial number, whether
    or not another one like it is connected: the name must not change when that one comes or goes.
    """
    parts = [p.strip() for p in (manufacturer, model, serial)]
    if not parts[2].strip("0"):  # some displays report zeros
        parts[2] = ""
    if not any(parts[1:]):
        return output
    name = "/".join(p for p in parts if p)
    return name if parts[2] else name + _AT + output


def unique(displays: Iterable[tuple[Display, str]]) -> tuple[Display, ...]:
    """Tell apart displays that report the same serial number by adding their outputs, given as the second value."""
    displays = list(displays)
    seen = Counter(d.identity for d, _ in displays)
    return tuple(
        replace(d, identity=d.identity + _AT + output) if seen[d.identity] > 1 else d for d, output in displays
    )


def match_display(displays: Sequence[Display], identity: str) -> Display | None:
    """The connected display with this identity, or else one of the same name at another output."""
    if not identity:
        return None
    name = identity.partition(_AT)[0]
    return next(
        (d for d in displays if d.identity == identity),
        next((d for d in displays if d.identity.partition(_AT)[0] == name), None),
    )


def find_display(displays: Sequence[Display], identity: str) -> Display:
    """The display with this identity; the main one if it is not connected or no display is named."""
    return match_display(displays, identity) or next((d for d in displays if d.primary), displays[0])


def display_at(displays: Sequence[Display], x: float, y: float) -> Display:
    """The display a point is on, or the nearest one."""
    return min(displays, key=lambda d: d.area.distance(x, y))


@dataclass(frozen=True, slots=True)
class Target:
    """Where the strip would go if it were dropped now."""

    display: Display
    edge: Edge | None = None  # None: it floats
    align: Align = Align.MIDDLE
    along: float = 0.5


def snap(displays: Sequence[Display], x: float, y: float, before: Target | None = None) -> Target:
    """The display under the pointer, and the edge the strip would dock to if dropped here.

    Edges are those of the work area. A pointer over the taskbar counts as being at that edge. ``before`` is the answer
    for the pointer's last place: its edge is kept while the pointer stays near it. So the way into a corner decides the
    direction: along the right edge the strip stays upright, along the top edge it stays flat.
    """
    display = display_at(displays, x, y)
    work = display.work
    near = {
        Edge.LEFT: x - work.x,
        Edge.RIGHT: work.right - x,
        Edge.TOP: y - work.y,
        Edge.BOTTOM: work.bottom - y,
    }
    edge = min(near, key=near.__getitem__)
    if before is not None and before.edge is not None and before.display.identity == display.identity:
        edge = before.edge if near[before.edge] < SNAP else edge
    if near[edge] >= SNAP:
        return Target(display)
    return Target(display, edge)


def pulled_away(edge: Edge, dx: float, dy: float) -> bool:
    """Whether a docked strip leaves its edge, when the pointer has moved this far since it was pressed."""
    return {Edge.LEFT: dx, Edge.RIGHT: -dx, Edge.TOP: dy, Edge.BOTTOM: -dy}[edge] >= PULL


def settle(target: Target, length: int, begin: float) -> Target:
    """Where along its edge a strip of this length stays, if its beginning is dropped at ``begin``.

    Exactly there, unless that is near the start, middle or end. Kept as a part of the free length rather than in
    pixels, so that it means the same place when the strip or the display gets another size. A strip that fills its
    edge can't tell one place from another, so the target's own stays, for when there is room again.
    """
    if target.edge is None:
        return target
    work = target.display.work
    room = max(work.height - length if is_vertical(target.edge) else work.width - length, 0)
    if room < 2 * _ATTRACTS:
        return target
    at = min(max(begin - (work.y if is_vertical(target.edge) else work.x), 0), room)
    named = {Align.START: 0, Align.MIDDLE: room // 2, Align.END: room}
    nearest = min(named, key=lambda a: abs(named[a] - at))
    if abs(named[nearest] - at) <= _ATTRACTS:
        return replace(target, align=nearest, along=0.5)
    return replace(target, align=Align.FREE, along=round(at / room, 5))


def is_vertical(edge: Edge) -> bool:
    return edge not in (Edge.TOP, Edge.BOTTOM)


# --- by the arrow keys ------------------------------------------------------------------------

_OPPOSITE = {Edge.LEFT: Edge.RIGHT, Edge.RIGHT: Edge.LEFT, Edge.TOP: Edge.BOTTOM, Edge.BOTTOM: Edge.TOP}


def part_of(place: Group | StripConfig) -> float:
    """Which part of its edge's free length lies before a group."""
    return {Align.START: 0.0, Align.MIDDLE: 0.5, Align.END: 1.0}.get(place.align, place.along)


def along(part: float) -> tuple[Align, float]:
    """The same as it is in the settings."""
    align = {0.0: Align.START, 0.5: Align.MIDDLE, 1.0: Align.END}.get(part, Align.FREE)
    return align, part if align is Align.FREE else 0.5


def part_at(rect: Rect, edge: Edge, area: Rect) -> float:
    """The part of its edge's free length that lies before a group that is at ``rect`` now."""
    begin, length = _span(rect, edge)
    first, whole = _span(area, edge)
    return round(min(max((begin - first) / max(whole - length, 1), 0), 1), 5)


def _span(rect: Rect, edge: Edge) -> tuple[int, int]:
    """Beginning and length along an edge."""
    return (rect.y, rect.height) if is_vertical(edge) else (rect.x, rect.width)


def slide(
    groups: Sequence[Group], areas: Mapping[Edge, Rect], moved: int, way: Edge
) -> dict[int, tuple[Align, float]] | None:
    """What changes when a docked group goes one step along its edge with an arrow key, by the number of each group.

    It starts from where the groups really are, which can be far from where they are wanted. A neighbor that is less
    than a step away changes places with it, and all others stay. ``None`` at the end of the edge.
    """
    own, placed = groups[moved], arrange(groups, areas)
    edge, area = own.edge, areas[own.edge]
    whole = _span(area, edge)[1]
    there = [i for i, g in enumerate(groups) if g.edge is edge and placed[i].count]
    spans = {i: _span(placed[i].rect, edge) for i in there}
    there.sort(key=lambda i: spans[i])
    begin, length = spans[moved]
    back = way in (Edge.LEFT, Edge.TOP)
    exact = STEP * (whole - length)
    distance = max(round(exact), _LEAST_STEP)
    after = {i: span[0] for i, span in spans.items()}
    at = there.index(moved) + (-1 if back else 1)
    part = None
    if 0 <= at < len(there):
        low, high = sorted((moved, there[at]), key=lambda i: spans[i])
        gap = spans[high][0] - sum(spans[low])
        if gap - GROUP_GAP < distance:
            after[high], after[low] = spans[low][0], sum(spans[high]) - spans[low][1]
    if after[moved] == begin:
        start, end = _ends(groups, placed, edge, area)
        after[moved] = min(max(begin + (-distance if back else distance), start), end - length)
        if (after[moved] >= begin) if back else (after[moved] <= begin):
            return None
        if distance == round(exact) and abs(after[moved] - begin) == distance and _wanted(own, length, area) == begin:
            part = round(min(max(part_of(own) + (-STEP if back else STEP), 0), 1), 5)  # no rounding to pixels

    def places(changed: Iterable[int]) -> dict[int, tuple[Align, float]]:
        rects = {i: replace(placed[i].rect, **{"y" if is_vertical(edge) else "x": after[i]}) for i in changed}
        parts = {i: part_at(rect, edge, area) for i, rect in rects.items()}
        return {i: along(part if i == moved and part is not None else parts[i]) for i in changed}

    def begins(changes: Mapping[int, tuple[Align, float]]) -> dict[int, int]:
        new = [
            replace(g, align=changes[i][0], along=changes[i][1]) if i in changes else g for i, g in enumerate(groups)
        ]
        result = arrange(new, areas)
        return {i: _span(result[i].rect, edge)[0] for i in there}

    # Usually the others can keep their settings. If that would move them, or change the order, all get their place now.
    changes = places([i for i in there if after[i] != spans[i][0]])
    if any(abs(at - after[i]) > 1 for i, at in begins(changes).items()):
        changes = places(there)
    return changes if begins(changes)[moved] != begin else None


def _wanted(group: Group, length: int, area: Rect) -> int:
    first, whole = _span(area, group.edge)
    return first + _begin(whole - length, group.align, group.along)


def _ends(groups: Sequence[Group], placed: Sequence[Placed], edge: Edge, area: Rect) -> tuple[int, int]:
    """Between which places the groups at an edge can be: a flat one ends before an upright one in the corner."""
    if is_vertical(edge):
        return area.y, area.bottom
    thickness = max(g.size(g.count)[1] for g in groups if g.edge is edge and g.count)
    upright = (p for g, p in zip(groups, placed, strict=True) if is_vertical(g.edge))
    return _between(upright, area, edge, math.ceil(thickness))


def step(displays: Sequence[Display], display: Display, edge: Edge, part: float, way: Edge) -> Target:
    """Where a docked group goes from a place along its edge with an arrow key that points to ``way``.

    Along its edge it slides, and at the end goes round the corner. Across, it goes to the opposite edge, and from
    there to the next display, in the order of the map: from left to right.
    """
    if is_vertical(edge) == is_vertical(way):
        if way is not edge:
            return Target(display, way, *along(part))
        ordered = sorted(displays, key=lambda d: (d.area.x, d.area.y))
        at = [d.identity for d in ordered].index(display.identity) + {Edge.LEFT: -1, Edge.RIGHT: 1}.get(way, 0)
        if 0 <= at < len(ordered) and ordered[at].identity != display.identity:
            return Target(ordered[at], _OPPOSITE[way], *along(part))
        return Target(display, edge, *along(part))
    back = way in (Edge.LEFT, Edge.TOP)
    if part == (0 if back else 1):
        return Target(display, way, *along(0.0 if edge in (Edge.LEFT, Edge.TOP) else 1.0))
    return Target(display, edge, *along(round(min(max(part + (-STEP if back else STEP), 0), 1), 5)))


def push(display: Display, rect: Rect, way: Edge) -> Rect | Target:
    """Where a floating group goes with such a key. At the edge it is docked."""
    work = display.work
    across, down = round(STEP * work.width), round(STEP * work.height)
    dx, dy = {Edge.LEFT: (-across, 0), Edge.RIGHT: (across, 0), Edge.TOP: (0, -down), Edge.BOTTOM: (0, down)}[way]
    moved = replace(rect, x=rect.x + dx, y=rect.y + dy)
    beyond = {
        Edge.LEFT: work.x - moved.x,
        Edge.RIGHT: moved.right - work.right,
        Edge.TOP: work.y - moved.y,
        Edge.BOTTOM: moved.bottom - work.bottom,
    }
    if beyond[way] < 0:
        return keep_inside(moved, work)
    begin, room = (
        (rect.y - work.y, work.height - rect.height) if is_vertical(way) else (rect.x - work.x, work.width - rect.width)
    )
    return Target(display, way, *along(round(min(max(begin / max(room, 1), 0), 1), 5)))


def fit(length: Callable[[int], float], count: int, room: float) -> tuple[int, float]:
    """How many of ``count`` gadgets fit in ``room``, and at what scale. ``length`` gives the length of the first n.

    Shrinks to 75% at most, then leaves gadgets out from the end. One gadget always stays.
    """
    (count,), scale = fit_together([(length, count)], room)
    return count, scale


def fit_together(groups: Sequence[tuple[Callable[[int], float], int]], room: float) -> tuple[list[int], float]:
    """The same for several groups that share an edge: how many gadgets of each fit, and the scale for all of them.

    Gadgets are left out from the end of the last group first. Every group keeps one as long as there is room for that.
    """
    counts = [count for _, count in groups]
    while True:
        shown = [length(n) for (length, _), n in zip(groups, counts, strict=True) if n]
        free = max(room - MARGIN - GROUP_GAP * max(len(shown) - 1, 0), 1)
        scale = min(1.0, free / max(sum(shown), 1))
        if scale >= MIN_SCALE:
            return counts, scale
        last = next((i for i in reversed(range(len(counts))) if counts[i] > 1), None)
        if last is None and len(shown) > 1:
            last = next(i for i in reversed(range(len(counts))) if counts[i])
        if last is None:
            return counts, MIN_SCALE
        counts[last] -= 1


def dock(work: Rect, edge: Edge, width: int, height: int, align: Align = Align.MIDDLE, along: float = 0.5) -> Rect:
    """Touching an edge: at its middle, in one of its corners, or at any place between."""

    x = work.x + _begin(work.width - width, align, along)
    y = work.y + _begin(work.height - height, align, along)
    if edge is Edge.LEFT:
        x = work.x
    elif edge is Edge.RIGHT:
        x = work.right - width
    elif edge is Edge.TOP:
        y = work.y
    elif edge is Edge.BOTTOM:
        y = work.bottom - height
    return keep_inside(Rect(x, y, width, height), work)


def _begin(room: int, align: Align, along: float) -> int:
    """How far from the start of its edge a strip is that leaves ``room`` free there."""
    return {Align.START: 0, Align.MIDDLE: room // 2, Align.END: room, Align.FREE: round(room * along)}[align]


# --- several groups at the edges of one display -----------------------------------------------


@dataclass(frozen=True, slots=True)
class Group:
    """A docked group: where it is wanted, and how large it is."""

    edge: Edge
    align: Align
    along: float
    count: int  # of its gadgets
    size: Callable[[int], tuple[float, float]]  # width and height with the first n of them, at full scale


@dataclass(frozen=True, slots=True)
class Placed:
    rect: Rect
    count: int  # how many gadgets there is room for; a group with none is not there for the others
    scale: float


def edge_area(work: Rect, space: Rect, edge: Edge) -> Rect:
    """The part of ``work`` that groups at an edge can use, when Windows has reserved ``space`` for them there."""
    x, y, right, bottom = work.x, work.y, work.right, work.bottom
    if is_vertical(edge):
        y, bottom = space.y, space.bottom
        x, right = (space.x, max(right, space.right)) if edge is Edge.LEFT else (min(x, space.x), space.right)
    else:
        x, right = space.x, space.right
        y, bottom = (space.y, max(bottom, space.bottom)) if edge is Edge.TOP else (min(y, space.y), space.bottom)
    return Rect(x, y, right - x, bottom - y)


def arrange(groups: Sequence[Group], areas: Mapping[Edge, Rect]) -> list[Placed]:
    """Where the groups of one display go, so that none covers another. ``areas`` has what each edge can use.

    Each stays where it is wanted if it can, and otherwise as near as possible. The result depends on nothing else, so
    groups go back by themselves when there is room again. In a corner the upright group stays, and the flat one ends
    before it.
    """
    result = [Placed(dock(areas[g.edge], g.edge, 1, 1, g.align, g.along), 0, MIN_SCALE) for g in groups]
    for edge in (Edge.LEFT, Edge.RIGHT, Edge.TOP, Edge.BOTTOM):
        # In the order they have along the edge. This part of the free length does not change its order when one grows.
        there = sorted(
            (i for i, g in enumerate(groups) if g.edge is edge and g.count), key=lambda i: part_of(groups[i])
        )
        if not there:
            continue
        area, axis = areas[edge], int(is_vertical(edge))  # which of width and height lies along the edge
        thickness = max(groups[i].size(groups[i].count)[1 - axis] for i in there)
        start, end = (area.y, area.bottom) if axis else _between(result, area, edge, math.ceil(thickness))
        # By their place in the settings, as the last of them are left out first.
        ranked = sorted(there)
        lengths = [(lambda n, g=groups[i], axis=axis: g.size(n)[axis], groups[i].count) for i in ranked]
        counts, scale = fit_together(lengths, end - start)
        sizes = {
            i: tuple(math.ceil(round(v * scale, 3)) for v in groups[i].size(n))
            for i, n in zip(ranked, counts, strict=True)
            if n
        }
        there = [i for i in there if i in sizes]
        first, whole = (area.y, area.height) if axis else (area.x, area.width)
        wishes = [
            (first + _begin(whole - sizes[i][axis], groups[i].align, groups[i].along), sizes[i][axis]) for i in there
        ]
        for i, at in zip(there, spread(wishes, start, end), strict=True):
            width, height = sizes[i]
            rect = dock(area, edge, width, height)
            rect = replace(rect, y=at) if axis else replace(rect, x=at)
            result[i] = Placed(keep_inside(rect, area), counts[ranked.index(i)], scale)
    return result


def _between(placed: Iterable[Placed], area: Rect, edge: Edge, thickness: int) -> tuple[int, int]:
    """What the upright groups leave of a flat edge."""
    reach = thickness + GROUP_GAP
    band = replace(area, height=reach) if edge is Edge.TOP else replace(area, y=area.bottom - reach, height=reach)
    start, end = area.x, area.right
    for p in placed:
        if p.count and p.rect.overlaps(band):
            if p.rect.x - area.x < area.right - p.rect.right:
                start = max(start, p.rect.right + GROUP_GAP)
            else:
                end = min(end, p.rect.x - GROUP_GAP)
    return start, end


def spread(wishes: Sequence[tuple[int, int]], start: int, end: int) -> list[int]:
    """Where things begin that lie one after another with a gap between, each as near as possible to where it is wanted.

    ``wishes`` has the wanted beginning and the length of each, in the order they lie in. The sum of the squares of what
    they move is the smallest there is: those that touch share the way they have to give.
    """
    offsets, at = [], 0
    for _, length in wishes:
        offsets.append(at)
        at += length + GROUP_GAP
    # Without what lies before them they must only not go back: neighbours that would are taken together.
    together: list[tuple[float, int]] = []
    for (wish, _), offset in zip(wishes, offsets, strict=True):
        total, count = wish - offset, 1
        while together and together[-1][0] / together[-1][1] > total / count:
            before = together.pop()
            total, count = total + before[0], count + before[1]
        together.append((total, count))
    latest = max(end - (at - GROUP_GAP), start)
    begins = [min(max(round(total / count), start), latest) for total, count in together for _ in range(count)]
    return [begin + offset for begin, offset in zip(begins, offsets, strict=True)]


def land(groups: Sequence[Group], areas: Mapping[Edge, Rect], moved: int, target: Target, begin: float) -> Target:
    """Where along its edge a group stays that is dropped with its beginning at ``begin``, beside the others.

    As ``settle`` says, and exactly beside a neighbour when it is dropped near its end. Dropped onto another group it
    goes to the nearest free place, so that the others stay where they are. Only if there is none do they give way.
    """
    edge = groups[moved].edge
    vertical, area = is_vertical(edge), areas[edge]

    def placed(candidate: Target) -> list[Placed]:
        own = replace(groups[moved], align=candidate.align, along=candidate.along)
        return arrange([*groups[:moved], own, *groups[moved + 1 :]], areas)

    def begins(p: Placed) -> int:
        return p.rect.y if vertical else p.rect.x

    now = placed(target)[moved]
    length = now.rect.height if vertical else now.rect.width
    first, whole = (area.y, area.height) if vertical else (area.x, area.width)
    room = max(whole - length, 0)
    plain = settle(replace(target, display=replace(target.display, work=area)), length, begin)
    plain = replace(plain, display=target.display)
    others = arrange([*groups[:moved], *groups[moved + 1 :]], areas)
    if room < 2 * _ATTRACTS or not any(p.count for p in others):
        return plain
    wanted = min(max(begin, first), first + room)
    # In the direction across the edge, what the group would touch.
    reach = (
        replace(now.rect, y=area.y, height=area.height) if vertical else replace(now.rect, x=area.x, width=area.width)
    )
    reach = Rect(reach.x - GROUP_GAP, reach.y - GROUP_GAP, reach.width + 2 * GROUP_GAP, reach.height + 2 * GROUP_GAP)
    beside = []
    for p in others:
        if p.count and p.rect.overlaps(reach):
            low, high = (p.rect.y, p.rect.bottom) if vertical else (p.rect.x, p.rect.right)
            beside += [at for at in (low - GROUP_GAP - length, high + GROUP_GAP) if first <= at <= first + room]

    def judge(candidate: Target, attracts: bool) -> tuple[int, float, float]:
        result = placed(candidate)
        rest = [*result[:moved], *result[moved + 1 :]]
        given_way = sum(
            abs(a.rect.x - b.rect.x) + abs(a.rect.y - b.rect.y) for a, b in zip(rest, others, strict=True) if b.count
        )
        away = abs(begins(result[moved]) - wanted)
        return given_way, 0 if attracts and away <= _ATTRACTS else 1 + away, away

    candidates = [(plain, plain.align is not Align.FREE)]
    for at in beside:
        named = {first: Align.START, first + room: Align.END}.get(at)
        if named is not None:
            candidates.append((replace(target, align=named, along=0.5), True))
        else:
            candidates.append((replace(target, align=Align.FREE, along=round((at - first) / room, 5)), True))
    return min(candidates, key=lambda c: judge(*c))[0]


def float_at(display: Display, x: int, y: int, width: int, height: int) -> Rect:
    """At a position counted from the display's top left corner, moved inside the work area if needed."""
    return keep_inside(Rect(display.area.x + x, display.area.y + y, width, height), display.work)


def keep_inside(rect: Rect, area: Rect, margin: int = 0) -> Rect:
    """If it is larger than the area, its top left corner is what stays in view."""
    x = max(min(rect.x, area.right - margin - rect.width), area.x + margin)
    y = max(min(rect.y, area.bottom - margin - rect.height), area.y + margin)
    return replace(rect, x=x, y=y)


def place_toolbar(strip: Rect, width: int, height: int, work: Rect, vertical: bool) -> Rect:
    """Beside the strip, on the side with room for it."""
    if vertical:
        x = strip.x - width - _TOOLBAR_GAP
        if x < work.x:
            x = strip.right + _TOOLBAR_GAP
        return keep_inside(Rect(x, strip.y + _TOOLBAR_INSET, width, height), work)
    y = strip.y - height - _TOOLBAR_GAP
    if y < work.y:
        y = strip.bottom + _TOOLBAR_GAP
    return keep_inside(Rect(strip.x + _TOOLBAR_INSET, y, width, height), work)


def flyout_room(strip: Rect, work: Rect, vertical: bool) -> tuple[int, int]:
    """The largest width and height of a flyout that covers neither the strip nor its toolbar."""
    whole = work.width - 2 * _FLYOUT_MARGIN, work.height - 2 * _FLYOUT_MARGIN
    taken = _FLYOUT_GAP_PAST_TOOLBAR + _FLYOUT_MARGIN
    if vertical:
        return max(strip.x - work.x, work.right - strip.right) - taken, whole[1]
    return whole[0], max(strip.y - work.y, work.bottom - strip.bottom) - taken


def place_flyout(
    gadget: Rect,
    width: int,
    height: int,
    toolbar: Rect,
    work: Rect,
    vertical: bool,
    *,
    strip: Rect | None = None,
    gap: int | None = None,
) -> Rect:
    """Beside the gadget, further away where it would otherwise cover the toolbar, or ``gap`` away if that is given.

    With ``strip`` a flat strip's flyout opens where there is more room, as ``flyout_room`` counts it, and not wherever
    this height fits: so it stays on its side when it grows.
    """
    if gap is None:
        gap = flyout_gap(gadget, width, height, toolbar, work, vertical, strip=strip)
    return _beside(gadget, width, height, work, vertical, strip, gap)


def flyout_gap(
    gadget: Rect, width: int, height: int, toolbar: Rect, work: Rect, vertical: bool, *, strip: Rect | None = None
) -> int:
    """How far from its gadget a flyout of this size goes, so as not to cover the toolbar."""
    near = _beside(gadget, width, height, work, vertical, strip, _FLYOUT_GAP)
    return _FLYOUT_GAP_PAST_TOOLBAR if near.overlaps(toolbar) else _FLYOUT_GAP


def _beside(gadget: Rect, width: int, height: int, work: Rect, vertical: bool, strip: Rect | None, gap: int) -> Rect:
    if vertical:
        x, y = gadget.x - width - gap, gadget.y
        if x < work.x + _FLYOUT_MARGIN:
            x = gadget.right + gap
    else:
        above = gadget.y - height - gap >= work.y + _FLYOUT_MARGIN
        if strip is not None:
            above = strip.y - work.y >= work.bottom - strip.bottom
        x, y = gadget.x, gadget.y - height - gap if above else gadget.bottom + gap
    return keep_inside(Rect(x, y, width, height), work, _FLYOUT_MARGIN)
