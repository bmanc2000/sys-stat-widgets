"""User settings in ``config.toml``: load, check and save.

Bad values never stop the app: each one falls back to its default and is logged. The file is only written by
``save_config``, so a file with a typo stays as the user left it until they change something in settings.
"""

import dataclasses
import json
import logging
import math
import os
import tomllib
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

from winfo import paths

if TYPE_CHECKING:
    from pathlib import Path

log = logging.getLogger(__name__)


class Design(StrEnum):
    SLIVER = "sliver"
    DIALS = "dials"
    PANELS = "panels"


class Edge(StrEnum):
    LEFT = "left"
    RIGHT = "right"
    TOP = "top"
    BOTTOM = "bottom"
    FLOAT = "float"


class Layer(StrEnum):
    TOP = "top"
    BEHIND = "behind"
    RESERVE = "reserve"


class Theme(StrEnum):
    DARK = "dark"
    LIGHT = "light"


class GadgetId(StrEnum):
    CLOCK = "clock"
    CALENDAR = "calendar"
    CPU = "cpu"
    MEMORY = "memory"
    GPU = "gpu"
    DRIVES = "drives"
    NETWORK = "network"


OPACITY_RANGE = (0.05, 0.9)  # the mockup's transparency slider, 10 to 95%
MAX_STRIPS = 8


@dataclass(frozen=True, slots=True)
class StripConfig:
    """One strip. Field names are the setting names; each default decides which values are accepted."""

    design: Design = Design.SLIVER
    display: str = ""  # hardware identity; empty means the main display
    edge: Edge = Edge.RIGHT
    x: int = 0  # floating position from the display's top left corner
    y: int = 0
    layer: Layer = Layer.TOP
    theme: Theme = Theme.DARK
    opacity: float = 0.62  # of the glass tint; text is always solid
    blur: bool = True
    second_hand: bool = False
    order: tuple[GadgetId, ...] = tuple(GadgetId)
    hidden: tuple[GadgetId, ...] = ()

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
    strips: tuple[StripConfig, ...] = (StripConfig(),)


_HELP = {
    "gpu": "Graphics card to show, by name. Empty: the busiest",
    "network": "Network adapter to show, by name. Empty: all connected physical adapters together",
    "drives": 'Drives to show, such as ["C", "D"]. Empty: the first six',
    "design": "sliver, dials or panels",
    "display": "Which display, by hardware identity. Empty: the main display",
    "edge": "left, right, top, bottom or float",
    "x": "Position when floating, from the display's top left corner",
    "layer": "top, behind or reserve (maximized windows stop beside the strip)",
    "theme": "dark or light",
    "opacity": f"Glass tint, from {OPACITY_RANGE[0]} (clearest) to {OPACITY_RANGE[1]}",
    "blur": "Blur what is behind the glass",
    "second_hand": "Second hand on the clock",
    "order": "Gadgets from first to last",
    "hidden": "Gadgets that are turned off",
}


def load_config(path: Path | None = None) -> Config:
    """Read the settings. A missing or unreadable file gives the defaults."""
    path = path or paths.config_path()
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return Config()
    except (OSError, ValueError) as e:  # ValueError covers bad UTF-8 and bad TOML
        log.warning("Could not read %s (%s); using defaults", path, e)
        return Config()
    values = _values(Config, raw, "")
    if "strips" in raw:
        tables = raw["strips"]
        if isinstance(tables, list) and tables and all(isinstance(t, dict) for t in tables):
            if len(tables) > MAX_STRIPS:
                log.warning("Only the first %s strips are used", MAX_STRIPS)
            values["strips"] = tuple(
                StripConfig(**_values(StripConfig, t, f"strips[{i}].")) for i, t in enumerate(tables[:MAX_STRIPS])
            )
        else:
            log.warning("Ignoring strips: expected one or more [[strips]] sections")
    return Config(**values)


def save_config(config: Config, path: Path | None = None) -> None:
    """Replace the settings file in one step, so a crash can't leave half a file. Raises ``OSError``."""
    path = path or paths.config_path()
    _keep_unreadable(path)
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("w", encoding="utf-8") as f:
        f.write(to_toml(config))
        f.flush()
        os.fsync(f.fileno())
    temporary.replace(path)


def to_toml(config: Config) -> str:
    lines = ["# winfo settings. Delete a line to go back to its default.", ""]
    lines += _lines(config, skip="strips")
    for strip in config.strips:
        lines += ["", "[[strips]]", *_lines(strip)]
    return "\n".join(lines) + "\n"


def _keep_unreadable(path: Path) -> None:
    """Settings that could not be read were not loaded, so saving would lose them: keep a copy."""
    try:
        data = path.read_bytes()
    except OSError:
        return
    try:
        tomllib.loads(data.decode("utf-8-sig"))
    except ValueError:
        copy = path.with_name("config.unreadable.toml")
        copy.write_bytes(data)
        log.warning("The old settings could not be read; kept as %s", copy)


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


def _values(section: type[Config | StripConfig], raw: dict[str, object], where: str) -> dict[str, object]:
    """The accepted settings in ``raw``, converted; anything else is logged and left at its default."""
    values = {}
    for f in dataclasses.fields(section):
        if f.name not in raw or f.name == "strips":
            continue
        try:
            values[f.name] = _convert(f.name, f.default, raw[f.name])
        except ValueError, TypeError:
            log.warning("Ignoring %s%s = %r: not an accepted value", where, f.name, raw[f.name])
    return values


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
        limited = float(min(max(value, OPACITY_RANGE[0]), OPACITY_RANGE[1]))
        if limited != value:
            log.warning("Limiting %s = %r to %s", name, value, limited)
        return limited
    if type(value) is not type(default):  # exact, so true is not taken for 1
        raise TypeError(value)
    if isinstance(value, int) and not isinstance(value, bool) and not -(2**31) <= value < 2**31:
        raise ValueError(value)  # Windows coordinates are 32-bit
    return value


def _strings(value: object) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise TypeError(value)
    return value
