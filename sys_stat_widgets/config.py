"""User settings in ``config.toml``: load, check and save.

Bad values never stop the app: each one falls back to its default and is logged. The file is only written by
``ConfigFile.save``, so a file with a typo stays as the user left it until something changes in the app. Nothing the
user wrote is lost then either: whatever was not understood is first copied to a file beside it.
"""

import contextlib
import dataclasses
import json
import logging
import math
import os
import re
import reprlib
import time
import tomllib
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING

from sys_stat_widgets import paths

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

log = logging.getLogger(__name__)


class Design(StrEnum):
    SLIVER = "sliver"
    DIALS = "dials"
    PANELS = "panels"
    WIDE = "wide"


class Edge(StrEnum):
    LEFT = "left"
    RIGHT = "right"
    TOP = "top"
    BOTTOM = "bottom"
    FLOAT = "float"


class Align(StrEnum):
    """Where along its edge: from the top for an upright strip, from the left for one that lies flat."""

    START = "start"
    MIDDLE = "middle"
    END = "end"
    FREE = "free"  # where ``along`` says


class Layer(StrEnum):
    TOP = "top"
    NORMAL = "normal"  # like any other window
    RESERVE = "reserve"  # only at an edge


class Theme(StrEnum):
    DARK = "dark"
    LIGHT = "light"


class CalendarApp(StrEnum):
    """Where a day opens when it is clicked."""

    AUTOMATIC = "automatic"  # Outlook if that is this PC's mail app, otherwise Google Calendar
    GOOGLE = "google"
    OUTLOOK = "outlook"
    OUTLOOK_WEB = "outlook_web"


class NetworkColors(StrEnum):
    """While the network's graph is in color."""

    DIRECTION = "direction"  # the low color is for downloads, the high one for uploads
    SPEED = "speed"


class ClaudeMeasure(StrEnum):
    """What the chart of Claude's days shows."""

    COST = "cost"
    TOKENS = "tokens"


class ClaudeSplit(StrEnum):
    """What the colors in the bars of that chart stand for."""

    TYPE = "type"  # of token
    MODEL = "model"


class GadgetId(StrEnum):
    CLOCK = "clock"
    CALENDAR = "calendar"
    CPU = "cpu"
    MEMORY = "memory"
    GPU = "gpu"
    DRIVES = "drives"
    NETWORK = "network"
    CLAUDE_LIMITS = "claude_limits"
    CLAUDE_USAGE = "claude_usage"
    CLAUDE_DAYS = "claude_days"


# On in a new strip. Gadgets that came after 0.1.0 are only shown where the settings name them.
USUAL_GADGETS = (
    GadgetId.CLOCK,
    GadgetId.CALENDAR,
    GadgetId.CPU,
    GadgetId.MEMORY,
    GadgetId.GPU,
    GadgetId.DRIVES,
    GadgetId.NETWORK,
)
CLAUDE_GADGETS = (GadgetId.CLAUDE_LIMITS, GadgetId.CLAUDE_USAGE, GadgetId.CLAUDE_DAYS)
COLOR_GADGETS = (GadgetId.CPU, GadgetId.MEMORY, GadgetId.GPU, GadgetId.DRIVES, GadgetId.NETWORK)
_COLOR = re.compile(r"#[0-9a-f]{6}")
OPACITY_RANGE = (0.05, 0.9)  # the mockup's transparency slider, 10 to 95%
_RANGES = {
    "opacity": OPACITY_RANGE,
    "along": (0.0, 1.0),
    "claude_warn": (0.0, 100.0),
    "claude_critical": (0.0, 100.0),
}
GRAPH_MINUTES = (1, 5)
TOP_PROCESSES = (0, 5, 10)
MAX_PINNED = 5
CLAUDE_DAYS = (7, 30, 90)
_CHOICES = {"graph_minutes": GRAPH_MINUTES, "top_processes": TOP_PROCESSES, "claude_days": CLAUDE_DAYS}
MAX_STRIPS = 8
MAX_ZONES, MAX_ZONE_NAME = 3, 30
_ZONE_KEYS = ("zone", "name", "city")
_TRIES = 5  # another program, such as a virus scanner, may hold the file for a moment
_RETRY_S = 0.1


class _EditedMeanwhileError(OSError):
    """The file was edited between reading and replacing it."""


@dataclass(frozen=True, slots=True)
class ClockZone:
    """Another time zone that the clock shows."""

    zone: str  # by its name in the IANA database, such as Europe/London
    name: str  # what it is called in the clock
    city: str = ""  # the one that was chosen, such as Mumbai for Asia/Kolkata; empty: the zone is named after it


@dataclass(frozen=True, slots=True)
class StripConfig:
    """One strip, which people know as a group. Field names are the setting names; each default decides which values
    are accepted.
    """

    name: str = ""  # empty: it is called after its number
    visible: bool = True  # turned off in the tray menu
    design: Design = Design.SLIVER
    display: str = ""  # hardware identity; empty means the main display
    edge: Edge = Edge.RIGHT
    align: Align = Align.MIDDLE  # along that edge
    along: float = 0.5  # with Align.FREE: the part of the edge's free length that lies before the strip
    x: int = 0  # floating position from the display's top left corner
    y: int = 0
    flat: bool = False  # while it floats; at an edge that decides
    layer: Layer = Layer.TOP
    theme: Theme = Theme.DARK
    opacity: float = 0.62  # of the glass tint; text is always solid
    blur: bool = True
    second_hand: bool = False
    graph_minutes: int = 1  # how far back the graphs in the pop-ups go
    order: tuple[GadgetId, ...] = USUAL_GADGETS  # those that belong to this strip
    hidden: tuple[GadgetId, ...] = ()  # those of them that are turned off, and keep their place

    @property
    def shown(self) -> tuple[GadgetId, ...]:
        return tuple(g for g in self.order if g not in self.hidden)

    @property
    def upright(self) -> bool:
        return not self.flat if self.edge is Edge.FLOAT else self.edge in (Edge.LEFT, Edge.RIGHT)

    @property
    def layers(self) -> tuple[Layer, ...]:
        """Those it can have: reserving space needs an edge."""
        return tuple(layer for layer in Layer if layer is not Layer.RESERVE or self.edge is not Edge.FLOAT)

    @property
    def effective_layer(self) -> Layer:
        """The chosen one is remembered while it does not apply; the strip is on top meanwhile."""
        return self.layer if self.layer in self.layers else Layer.TOP

    @property
    def stays_on_top(self) -> bool:
        return self.effective_layer in (Layer.TOP, Layer.RESERVE)


@dataclass(frozen=True, slots=True)
class Config:
    gpu: str = ""  # adapter name; empty means the busiest
    network: str = ""  # adapter name; empty means all connected physical adapters
    drives: tuple[str, ...] = ()  # letters; empty means the first six
    calendar: CalendarApp = CalendarApp.AUTOMATIC
    outlook_events: bool = True  # only where dates open in Outlook, and classic Outlook is installed
    top_processes: int = 5
    pinned_processes: tuple[str, ...] = ()  # names of programs, without .exe
    color_by_load: bool = False
    color_low: str = "#4fb3ff"
    color_high: str = "#ff5a4f"
    color_gadgets: tuple[GadgetId, ...] = COLOR_GADGETS
    network_colors: NetworkColors = NetworkColors.DIRECTION
    clock_zones: tuple[ClockZone, ...] = ()
    claude_measure: ClaudeMeasure = ClaudeMeasure.COST
    claude_split: ClaudeSplit = ClaudeSplit.TYPE
    claude_days: int = 30
    claude_color_by_load: bool = True
    claude_color_low: str = "#4fb3ff"
    claude_color_high: str = "#ff5a4f"
    claude_warn: float = 60.0  # percent
    claude_critical: float = 85.0
    claude_backup_source: bool = True
    claude_renew_sign_in: bool = False  # only while the backup source is on
    strips: tuple[StripConfig, ...] = (StripConfig(),)


_HELP = {
    "gpu": "Graphics card to show, by name. Empty: the busiest",
    "network": "Network adapter to show, by name. Empty: all connected physical adapters together",
    "drives": 'Drives to show, such as ["C", "D"]. Empty: the first six',
    "calendar": "Where a clicked day opens: automatic (follows the PC's mail app), google, outlook or outlook_web",
    "outlook_events": "Show events of classic Outlook on this PC, when dates open in Outlook",
    "name": "What the group is called",
    "visible": "Whether this group is shown; the tray menu turns it on and off",
    "top_processes": "How many of the busiest programs to list: 0, 5 or 10",
    "pinned_processes": f'Programs that are always listed, such as ["chrome"]. At most {MAX_PINNED}',
    "color_by_load": "Color graphs and meters by how high their values are",
    "color_low": 'The color of low values, such as "#4fb3ff"',
    "color_high": "The color of high values",
    "color_gadgets": "Which gadgets have these colors, of cpu, memory, gpu, drives and network",
    "network_colors": "direction (downloads have the low color, uploads the high one) or speed",
    "clock_zones": 'Up to three other time zones in the clock: { zone = "Europe/London", name = "London" }',
    "claude_measure": "What the chart of Claude's days shows: cost or tokens",
    "claude_split": "What the colors in its bars stand for: type (of token) or model",
    "claude_days": "Days in that chart: 7, 30 or 90",
    "claude_color_by_load": "Color Claude's limits by how much of them is used",
    "claude_color_low": "The color of a limit that is hardly used",
    "claude_color_high": "The color of one that is used up",
    "claude_warn": "Without that, they turn amber at this percentage (0 to 100, at most claude_critical)",
    "claude_critical": "and red at this percentage (0 to 100)",
    "claude_backup_source": "Ask Anthropic for the limits when Claude Code's status line has not told them lately",
    "claude_renew_sign_in": "Run Claude Code in the background with a tiny message when its sign-in has expired",
    "design": "sliver, dials, panels or wide",
    "display": "Which display, by hardware identity. Empty: the main display",
    "edge": "left, right, top, bottom or float",
    "align": "Where along the edge: start (top or left), middle, end (bottom or right) or free",
    "along": 'Used with align = "free": from 0 (top or left) to 1 (bottom or right)',
    "x": "Position when floating, from the display's top left corner",
    "flat": "When floating: lie flat instead of upright",
    "layer": "top, normal (like any other window) or reserve (maximized windows stop beside it; not while floating)",
    "theme": "dark or light",
    "opacity": f"Glass tint, from {OPACITY_RANGE[0]} (clearest) to {OPACITY_RANGE[1]}",
    "blur": "Blur what is behind the glass",
    "second_hand": "Second hand on the clock",
    "graph_minutes": "Minutes shown by the graphs in the pop-ups: 1 or 5",
    "order": "Gadgets of this group, from first to last. A gadget is in one group at most",
    "hidden": "Gadgets of this group that are turned off",
}


class ConfigFile:
    """The settings file, and what it said when it was last loaded or saved."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or paths.config_path()
        self.unread = False  # the file is there, but could not be opened
        self._seen: bytes | None = None
        self._base = Config()  # what ``_seen`` means
        self._understood = True  # whether ``_base`` holds everything the file says
        self._conflict = False  # an edit by hand and a change still to be saved set the same setting differently
        self._kept: bytes | None = None  # content already copied, so that a save that fails again makes no new copy

    def load(self) -> Config:
        """Read the settings. A missing or unreadable file gives the defaults."""
        try:
            data = retry(self._read)
        except OSError as e:
            log.warning("Could not open %s (%s); using defaults", self.path, e)
            self._remember(None, Config(), understood=False)
            self.unread = True
            return self._base
        if data is None:
            self._remember(None, Config())
            return self._base
        try:
            config, problems = parse_config(data)
        except ValueError as e:
            log.warning("Could not read %s (%s); using defaults", self.path, e)
            config, problems = Config(), [str(e)]
        self._remember(data, config, understood=not problems)
        return config

    def reload(self, unsaved: Config | None = None, tries: int = _TRIES) -> Config | None:
        """The settings after an edit by hand. ``None``: no change, or not usable now, such as halfway an edit.

        ``unsaved`` holds changes made in the app that could not be saved; they are kept. While the file can't be opened
        ``unread`` is set, and it is worth trying again.
        """
        try:
            data = retry(self._read, tries)
        except OSError as e:
            if not self.unread:
                log.warning("Could not open %s (%s); trying again later", self.path, e)
            self.unread = True
            return None
        self.unread = False
        if data is None or data == self._seen:
            return None
        try:
            edited, problems = parse_config(data)
        except ValueError as e:
            log.warning("Not applying %s: %s", self.path, e)
            return None
        config, conflict = _merge(self._base, unsaved, edited) if unsaved else (edited, False)
        config = one_group_each(config)
        # A conflict lasts until the save, also when the file is read again before that works.
        conflict = unsaved is not None and (conflict or self._conflict)
        self._remember(data, edited, understood=not problems, conflict=conflict)
        return config

    def save(self, config: Config) -> Config:
        """Replace the settings file in one step, so a crash can't leave half a file. Raises ``OSError``.

        Settings the user edited by hand meanwhile are kept, except those that ``config`` changes too. Returns what
        was saved.
        """
        return retry(lambda: self._save_once(config))

    def _save_once(self, config: Config) -> Config:
        data = self._read()  # if it can't be read it is not replaced either: this raises
        keep_copy = not self._understood
        if data is not None and data != self._seen:
            try:
                edited, problems = parse_config(data)
            except ValueError:
                keep_copy = True
            else:
                config, conflict = _merge(self._base, config, edited)
                config = one_group_each(config)
                keep_copy = keep_copy or conflict or bool(problems)
        if keep_copy and data is not None and data != self._kept:
            self._keep_copy(data)
            self._kept = data
        text = to_toml(config).encode()
        self._replace(data, text)
        self._kept = None  # should the same content come back, such as a restored copy, it needs a copy again
        self._remember(text, config)
        return config

    def _remember(self, data: bytes | None, config: Config, *, understood: bool = True, conflict: bool = False) -> None:
        self._seen, self._base, self._conflict, self.unread = data, config, conflict, False
        self._understood = understood and not conflict

    def _read(self) -> bytes | None:
        """The file's content, or ``None`` if there is no file."""
        try:
            return self.path.read_bytes()
        except FileNotFoundError:
            return None

    def keep_copy(self) -> None:
        """Copy the file as it is now, before a change that replaces much of it. Raises ``OSError``."""
        data = retry(self._read)
        if data is not None:
            self._keep_copy(data)

    def _keep_copy(self, data: bytes) -> None:
        stamp = f"{datetime.now():%Y%m%d-%H%M%S}"  # noqa: DTZ005 - local time, for the user to recognize
        for number in range(1000):
            copy = self.path.with_name(f"config.kept-{stamp}{f'-{number}' if number else ''}.toml")
            try:
                with copy.open("xb") as f:
                    f.write(data)
            except FileExistsError:
                continue
            log.warning("The old settings are kept as %s", copy)
            return
        raise FileExistsError(copy)

    def _replace(self, old: bytes | None, text: bytes) -> None:
        temporary = self.path.with_name(self.path.name + ".tmp")
        try:
            with temporary.open("wb") as f:
                f.write(text)
                f.flush()
                os.fsync(f.fileno())
            if self._read() != old:  # writing takes a moment, and so does waiting for a locked file
                raise _EditedMeanwhileError(f"{self.path} was edited at the same moment")
            temporary.replace(self.path)
        except OSError:
            with contextlib.suppress(OSError):
                temporary.unlink(missing_ok=True)
            raise


def retry[T](action: Callable[[], T], tries: int = _TRIES) -> T:
    """Try again for a moment, as another program may hold a file. Raises the last ``OSError``."""
    for _ in range(tries - 1):
        try:
            return action()
        except FileNotFoundError:
            raise
        except OSError:
            time.sleep(_RETRY_S)
    return action()


def parse_config(data: bytes) -> tuple[Config, list[str]]:
    """The settings in ``data``, and what in it could not be used. Raises ``ValueError`` if it is not TOML."""
    try:
        raw = tomllib.loads(data.decode("utf-8-sig"))
    except RecursionError as e:
        raise ValueError("nested too deeply") from e
    problems: list[str] = []
    values = _values(Config, raw, "", problems)
    if "strips" in raw:
        tables = raw["strips"]
        if isinstance(tables, list) and tables and all(isinstance(t, dict) for t in tables):
            if len(tables) > MAX_STRIPS:
                problems.append(f"only the first {MAX_STRIPS} strips are used")
            values["strips"] = tuple(
                StripConfig(**_values(StripConfig, t, f"strips[{i}].", problems))
                for i, t in enumerate(tables[:MAX_STRIPS])
            )
            if _is_from_0_1(raw, values["strips"], tables):
                values["strips"] = (_with_the_usual(values["strips"][0]),)
            problems += _in_two_groups(values["strips"], tables)
        else:
            problems.append("strips is ignored: expected one or more [[strips]] sections")
    config = Config(**values)
    if config.claude_warn > config.claude_critical:
        problems.append("claude_warn is above claude_critical; the usual values are used for both")
        usual = Config()
        config = dataclasses.replace(config, claude_warn=usual.claude_warn, claude_critical=usual.claude_critical)
    for problem in problems:
        log.warning("Settings: %s", problem)
    return one_group_each(config), problems


def _is_from_0_1(raw: dict[str, object], strips: tuple[StripConfig, ...], tables: list[dict[str, object]]) -> bool:
    """Whether this is a file of version 0.1.0: nothing in it came later. The app itself always writes every setting."""
    later = {"name", "visible"} & tables[0].keys() or any(
        name.startswith(("claude_", "color_", "network_"))
        or name in ("top_processes", "pinned_processes", "clock_zones")
        for name in raw
    )
    strip = strips[0]
    return len(tables) == 1 and not later and strip.design is not Design.WIDE and not {*strip.order} & {*CLAUDE_GADGETS}


def _with_the_usual(strip: StripConfig) -> StripConfig:
    """In 0.1.0 a gadget that ``order`` did not name came after the others. Since then it is off."""
    return dataclasses.replace(strip, order=(*strip.order, *(g for g in USUAL_GADGETS if g not in strip.order)))


def one_group_each(config: Config) -> Config:
    """With every gadget in one strip at most: the first that shows it, or else the first that lists it."""
    owner: dict[GadgetId, int] = {}
    for listed in (StripConfig.shown.fget, lambda s: s.order):
        for i, strip in enumerate(config.strips):
            for gadget in listed(strip):
                owner.setdefault(gadget, i)
    strips = tuple(
        dataclasses.replace(s, order=order, hidden=tuple(g for g in s.hidden if g in order))
        for i, s in enumerate(config.strips)
        for order in [tuple(g for g in s.order if owner[g] == i)]
    )
    return config if strips == config.strips else dataclasses.replace(config, strips=strips)


def _in_two_groups(strips: tuple[StripConfig, ...], tables: list[dict[str, object]]) -> list[str]:
    """Gadgets that the file itself puts in a second strip, where they are left out."""
    seen: set[GadgetId] = set()
    problems = []
    for i, (strip, table) in enumerate(zip(strips, tables, strict=False)):
        if "order" in table:
            problems += [f"strips[{i}].order: {g} is in another group already" for g in strip.shown if g in seen]
        seen.update(strip.shown)
    return problems


def _merge[S: (Config, StripConfig)](base: S, ours: S, edited: S) -> tuple[S, bool]:
    """``edited``, with the settings where ``ours`` differs from ``base``. True if both changed the same one."""
    values: dict[str, object] = {}
    conflict = False
    for f in dataclasses.fields(base):
        before, our, their = (getattr(s, f.name) for s in (base, ours, edited))
        if f.name == "strips" and len(before) == len(our) == len(their):
            merged = [_merge(*strips) for strips in zip(before, our, their, strict=True)]
            values[f.name] = tuple(strip for strip, _ in merged)
            conflict = conflict or any(c for _, c in merged)
        elif our == before:
            values[f.name] = their
        else:
            values[f.name] = our
            conflict = conflict or their not in (before, our)
    return type(base)(**values), conflict


def to_toml(config: Config) -> str:
    lines = [
        "# sys-stat-widgets settings. Delete a line to go back to its default.",
        "# The app writes this file again when you change something in it; comments you add are not kept.",
        "",
    ]
    lines += _lines(config, skip="strips")
    for strip in config.strips:
        lines += ["", "[[strips]]", *_lines(strip)]
    return "\n".join(lines) + "\n"


def _lines(section: Config | StripConfig, skip: str = "") -> list[str]:
    lines = []
    for f in dataclasses.fields(section):
        if f.name == skip:
            continue
        if f.name in _HELP:
            lines.append(f"# {_HELP[f.name]}")
        lines.append(f"{f.name} = {_toml(getattr(section, f.name))}")
    return lines


def _toml(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        # JSON's escapes are valid TOML. DEL is the one character JSON allows and TOML does not.
        return json.dumps(str(value).replace(chr(127), ""), ensure_ascii=False)
    if isinstance(value, ClockZone):
        city = f", city = {_toml(value.city)}" if value.city else ""
        return f"{{ zone = {_toml(value.zone)}, name = {_toml(value.name)}{city} }}"
    if isinstance(value, tuple) and value and isinstance(value[0], ClockZone):
        return "[\n" + "".join(f"    {_toml(v)},\n" for v in value) + "]"
    if isinstance(value, tuple):
        return "[" + ", ".join(_toml(v) for v in value) + "]"
    return repr(value)


def _values(
    section: type[Config | StripConfig], raw: dict[str, object], where: str, problems: list[str]
) -> dict[str, object]:
    """The accepted settings in ``raw``, converted. Anything else is left at its default and added to ``problems``."""
    fields = {f.name: f.default for f in dataclasses.fields(section)}
    values = {}
    for name, value in raw.items():
        if name not in fields:
            problems.append(f"{where}{name} is not a setting")
        elif name != "strips":
            try:
                if name == "clock_zones":
                    values[name] = _clock_zones(value, problems)
                else:
                    values[name] = _convert(name, fields[name], value)
            except ValueError, TypeError, OverflowError:
                problems.append(f"{where}{name} = {reprlib.repr(value)} is not an accepted value")
            else:
                if name in _RANGES and values[name] != value:
                    problems.append(f"{where}{name} = {value} is out of range; {values[name]} is used")
                elif name == "pinned_processes" and len(_programs(value)) > MAX_PINNED:
                    problems.append(f"only the first {MAX_PINNED} {name} are used")
    return values


def _convert(name: str, default: object, value: object) -> object:
    if name in ("order", "hidden"):
        return tuple(dict.fromkeys(GadgetId(v) for v in _strings(value)))
    if name == "drives":
        letters = tuple(dict.fromkeys(v.rstrip(":\\").upper() for v in _strings(value)))
        if not all(len(v) == 1 and "A" <= v <= "Z" for v in letters):
            raise ValueError(value)
        return letters
    if name == "color_gadgets":
        gadgets = tuple(dict.fromkeys(GadgetId(v) for v in _strings(value)))
        if not {*gadgets} <= {*COLOR_GADGETS}:
            raise ValueError(value)
        return gadgets
    if name.endswith(("color_low", "color_high")):
        if not isinstance(value, str) or not _COLOR.fullmatch(value.lower()):
            raise ValueError(value)
        return value.lower()
    if name == "pinned_processes":
        return _programs(_strings(value))[:MAX_PINNED]
    if name == "layer" and value == "behind":  # up to 1.0.6 a layer beneath all windows
        return Layer.NORMAL
    if isinstance(default, StrEnum):
        return type(default)(value)
    if isinstance(default, float):
        if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
            raise ValueError(value)
        lowest, highest = _RANGES[name]
        return float(min(max(value, lowest), highest))
    if type(value) is not type(default):  # exact, so true is not taken for 1
        raise TypeError(value)
    if name in _CHOICES and value not in _CHOICES[name]:
        raise ValueError(value)
    if isinstance(value, int) and not isinstance(value, bool) and not -(2**31) <= value < 2**31:
        raise ValueError(value)  # Windows coordinates are 32-bit
    return value


def _clock_zones(value: object, problems: list[str]) -> tuple[ClockZone, ...]:
    """Those that can be used. What is wrong with others is added to ``problems``."""
    if not isinstance(value, list):
        raise TypeError(value)
    if not value:
        return ()
    from sys_stat_widgets import zones  # most users have none

    found = []
    for entry in value:
        zone, name = (entry.get("zone"), entry.get("name", "")) if isinstance(entry, dict) else (None, None)
        if not isinstance(zone, str) or not isinstance(name, str) or not zones.exists(zone):
            problems.append(f"{reprlib.repr(entry)} in clock_zones is not a time zone; it is left out")
            continue
        problems += [f"{key} is not a setting of an entry in clock_zones" for key in entry if key not in _ZONE_KEYS]
        city = entry.get("city", "")
        if not isinstance(city, str) or (city and not zones.is_in(city, zone)):
            problems.append(f"{reprlib.repr(city)} in clock_zones is not a city of {zone}")
            city = ""
        kept = clean_zone_name(name)
        if kept != " ".join(name.split()):
            problems.append(f"{reprlib.repr(name)} in clock_zones is too long; {kept!r} is used")
        found.append(zones.chosen(zone, kept, city))
    if len(found) > MAX_ZONES:
        problems.append(f"only the first {MAX_ZONES} clock_zones are used")
    return tuple(found[:MAX_ZONES])


def clean_zone_name(name: str) -> str:
    """On one line, and no longer than it may be."""
    return " ".join(name.split())[:MAX_ZONE_NAME].rstrip()


def _programs(names: list[str]) -> tuple[str, ...]:
    """Each program once, whether it was written as ``chrome``, ``Chrome`` or ``chrome.exe``."""
    found: dict[str, str] = {}
    for name in names:
        name = name.strip()
        name = name[:-4] if name.casefold().endswith(".exe") else name
        if name:
            found.setdefault(name.casefold(), name)
    return tuple(found.values())


def _strings(value: object) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise TypeError(value)
    return value
