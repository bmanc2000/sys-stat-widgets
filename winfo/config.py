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
import reprlib
import time
import tomllib
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING

from winfo import paths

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
    BEHIND = "behind"
    RESERVE = "reserve"


class Theme(StrEnum):
    DARK = "dark"
    LIGHT = "light"


class CalendarApp(StrEnum):
    """Where a day opens when it is clicked."""

    AUTOMATIC = "automatic"  # Outlook if that is this PC's mail app, otherwise Google Calendar
    GOOGLE = "google"
    OUTLOOK = "outlook"
    OUTLOOK_WEB = "outlook_web"


class ClaudeMeasure(StrEnum):
    """What the chart of Claude's days shows."""

    COST = "cost"
    TOKENS = "tokens"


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


CLAUDE_GADGETS = (GadgetId.CLAUDE_LIMITS, GadgetId.CLAUDE_USAGE, GadgetId.CLAUDE_DAYS)  # off until they are chosen
OPACITY_RANGE = (0.05, 0.9)  # the mockup's transparency slider, 10 to 95%
_RANGES = {
    "opacity": OPACITY_RANGE,
    "along": (0.0, 1.0),
    "claude_warn": (0.0, 100.0),
    "claude_critical": (0.0, 100.0),
}
GRAPH_MINUTES = (1, 5)
CLAUDE_DAYS = (7, 30, 90)
_CHOICES = {"graph_minutes": GRAPH_MINUTES, "claude_days": CLAUDE_DAYS}
MAX_STRIPS = 8
_TRIES = 5  # another program, such as a virus scanner, may hold the file for a moment
_RETRY_S = 0.1


class _EditedMeanwhileError(OSError):
    """The file was edited between reading and replacing it."""


@dataclass(frozen=True, slots=True)
class StripConfig:
    """One strip. Field names are the setting names; each default decides which values are accepted."""

    design: Design = Design.SLIVER
    display: str = ""  # hardware identity; empty means the main display
    edge: Edge = Edge.RIGHT
    align: Align = Align.MIDDLE  # along that edge
    along: float = 0.5  # with Align.FREE: the part of the edge's free length that lies before the strip
    x: int = 0  # floating position from the display's top left corner
    y: int = 0
    layer: Layer = Layer.TOP
    theme: Theme = Theme.DARK
    opacity: float = 0.62  # of the glass tint; text is always solid
    blur: bool = True
    second_hand: bool = False
    graph_minutes: int = 1  # how far back the graphs in the pop-ups go
    order: tuple[GadgetId, ...] = tuple(GadgetId)
    hidden: tuple[GadgetId, ...] = CLAUDE_GADGETS

    @property
    def shown(self) -> tuple[GadgetId, ...]:
        return tuple(g for g in self.order if g not in self.hidden)

    @property
    def effective_layer(self) -> Layer:
        """Reserving space needs an edge to reserve it at, so a floating strip is on top instead."""
        return Layer.TOP if self.edge is Edge.FLOAT and self.layer is Layer.RESERVE else self.layer


@dataclass(frozen=True, slots=True)
class Config:
    gpu: str = ""  # adapter name; empty means the busiest
    network: str = ""  # adapter name; empty means all connected physical adapters
    drives: tuple[str, ...] = ()  # letters; empty means the first six
    calendar: CalendarApp = CalendarApp.AUTOMATIC
    outlook_events: bool = True  # only where dates open in Outlook, and classic Outlook is installed
    claude_measure: ClaudeMeasure = ClaudeMeasure.COST
    claude_days: int = 30
    claude_warn: float = 60.0  # percent
    claude_critical: float = 85.0
    claude_backup_source: bool = True
    strips: tuple[StripConfig, ...] = (StripConfig(),)


_HELP = {
    "gpu": "Graphics card to show, by name. Empty: the busiest",
    "network": "Network adapter to show, by name. Empty: all connected physical adapters together",
    "drives": 'Drives to show, such as ["C", "D"]. Empty: the first six',
    "calendar": "Where a clicked day opens: automatic (follows the PC's mail app), google, outlook or outlook_web",
    "outlook_events": "Show events of classic Outlook on this PC, when dates open in Outlook",
    "claude_measure": "What the chart of Claude's days shows: cost or tokens",
    "claude_days": "Days in that chart: 7, 30 or 90",
    "claude_warn": "Claude's limits turn amber at this percentage (0 to 100, at most claude_critical)",
    "claude_critical": "Claude's limits turn red at this percentage (0 to 100)",
    "claude_backup_source": "Ask Anthropic for the limits when Claude Code's status line has not told them lately",
    "design": "sliver, dials, panels or wide",
    "display": "Which display, by hardware identity. Empty: the main display",
    "edge": "left, right, top, bottom or float",
    "align": "Where along the edge: start (top or left), middle, end (bottom or right) or free",
    "along": 'Used with align = "free": from 0 (top or left) to 1 (bottom or right)',
    "x": "Position when floating, from the display's top left corner",
    "layer": "top, behind or reserve (maximized windows stop beside the strip)",
    "theme": "dark or light",
    "opacity": f"Glass tint, from {OPACITY_RANGE[0]} (clearest) to {OPACITY_RANGE[1]}",
    "blur": "Blur what is behind the glass",
    "second_hand": "Second hand on the clock",
    "graph_minutes": "Minutes shown by the graphs in the pop-ups: 1 or 5",
    "order": "Gadgets from first to last",
    "hidden": "Gadgets that are turned off",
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

    def _keep_copy(self, data: bytes) -> None:
        stamp = f"{datetime.now():%Y%m%d-%H%M%S}"  # noqa: DTZ005 - local time, for the user to recognize
        for number in range(1000):
            copy = self.path.with_name(f"config.kept-{stamp}{f'-{number}' if number else ''}.toml")
            try:
                with copy.open("xb") as f:
                    f.write(data)
            except FileExistsError:
                continue
            log.warning("Parts of the old settings are not used any more; kept as %s", copy)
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
        else:
            problems.append("strips is ignored: expected one or more [[strips]] sections")
    config = Config(**values)
    if config.claude_warn > config.claude_critical:
        problems.append("claude_warn is above claude_critical; the usual values are used for both")
        usual = Config()
        config = dataclasses.replace(config, claude_warn=usual.claude_warn, claude_critical=usual.claude_critical)
    for problem in problems:
        log.warning("Settings: %s", problem)
    return config, problems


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
        "# winfo settings. Delete a line to go back to its default.",
        "# winfo writes this file again when you change something in the app; comments you add are not kept.",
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
                values[name] = _convert(name, fields[name], value)
            except ValueError, TypeError, OverflowError:
                problems.append(f"{where}{name} = {reprlib.repr(value)} is not an accepted value")
            else:
                if name in _RANGES and values[name] != value:
                    problems.append(f"{where}{name} = {value} is out of range; {values[name]} is used")
    if "hidden" in values:  # gadgets that are new since the file was written stay off
        mentioned = (*_mentioned(raw.get("order")), *values["hidden"])
        values["hidden"] += tuple(g for g in CLAUDE_GADGETS if g not in mentioned)
    elif "order" in values:
        values["hidden"] = tuple(g for g in CLAUDE_GADGETS if g not in _mentioned(raw["order"]))
    return values


def _mentioned(order: object) -> tuple[object, ...]:
    return tuple(order) if isinstance(order, list) else ()


def _convert(name: str, default: object, value: object) -> object:
    if name in ("order", "hidden"):
        gadgets = tuple(dict.fromkeys(GadgetId(v) for v in _strings(value)))
        # A gadget missing from the order, such as one added in a newer version, goes at the end.
        return gadgets if name == "hidden" else gadgets + tuple(g for g in GadgetId if g not in gadgets)
    if name == "drives":
        letters = tuple(dict.fromkeys(v.rstrip(":\\").upper() for v in _strings(value)))
        if not all(len(v) == 1 and "A" <= v <= "Z" for v in letters):
            raise ValueError(value)
        return letters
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


def _strings(value: object) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise TypeError(value)
    return value
