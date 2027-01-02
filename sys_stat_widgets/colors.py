"""The colors that show how high a value is: a pair of them, and all those in between. No Qt.

They are mixed in OKLab, where equal steps look equally large, so that halfway between blue and red is purple rather
than gray. As drawings are made every second, values are rounded to a hundredth and their colors are kept.
"""

import math
from dataclasses import dataclass
from functools import lru_cache
from typing import TYPE_CHECKING, NamedTuple

from sys_stat_widgets.config import Config, GadgetId, NetworkColors

if TYPE_CHECKING:
    from collections.abc import Iterable

PRESETS = {
    "Blue to red": ("#4fb3ff", "#ff5a4f"),
    "Green to red": ("#3ddc84", "#ff5a4f"),
    "Teal to amber": ("#2dd4bf", "#ffb020"),
    "Blue to pink": ("#5d9bff", "#ff5fa2"),
    "Violet to yellow": ("#8b7cff", "#ffd84d"),
    "Mint to blue": ("#8df0c8", "#2f7bff"),
}
_STEPS = 100
# Of a color on light glass, at most: 3:1 against the track of a meter, which is darker than the glass around it.
_LIGHT_LUMINANCE = 0.185
_STOPS = (0, 25, 50, 75, 100)  # of a gradient: between them the usual mixing is close enough


class Pair(NamedTuple):
    """The color of nothing and that of everything."""

    low: str
    high: str

    def at(self, part: float) -> str:
        return _mixed(self, math.floor(min(max(part, 0), 1) * _STEPS + 0.5))

    def stops(self) -> tuple[tuple[float, str], ...]:
        """For a gradient: where, and which color."""
        return tuple((step / _STEPS, _mixed(self, step)) for step in _STOPS)


type Paint = str | Pair  # the color of a graph: one by name, or a gradient that follows its scale


@dataclass(frozen=True, slots=True)
class Colors:
    """What the settings say about colors, while they are on."""

    pair: Pair
    gadgets: frozenset[GadgetId]
    network: NetworkColors = NetworkColors.DIRECTION

    @classmethod
    def chosen(cls, config: Config) -> Colors | None:
        if not config.color_by_load:
            return None
        return cls(Pair(config.color_low, config.color_high), frozenset(config.color_gadgets), config.network_colors)


def of_limits(config: Config) -> Pair | None:
    """The colors of Claude's limits by how much of them is used, if the settings say so."""
    return Pair(config.claude_color_low, config.claude_color_high) if config.claude_color_by_load else None


def luminance(color: str) -> float:
    """As WCAG counts it, from 0 to 1."""
    return sum(part * c for part, c in zip((0.2126, 0.7152, 0.0722), _linear_parts(color), strict=True))


@lru_cache(maxsize=1024)
def on_light(color: str) -> str:
    """The color as it is shown in the light theme: if it is too bright to be seen there, a darker one of the same hue.

    Less of the same light keeps the hue of OKLab, and needs no color that a display can't show.
    """
    bright = luminance(color)
    if bright <= _LIGHT_LUMINANCE:
        return color
    return _written(c * _LIGHT_LUMINANCE / bright for c in _linear_parts(color))


@lru_cache(maxsize=1024)
def _mixed(pair: Pair, step: int) -> str:
    low, high = _lab(pair.low), _lab(pair.high)
    part = step / _STEPS
    return _hex([a + (b - a) * part for a, b in zip(low, high, strict=True)])


def _lab(color: str) -> tuple[float, float, float]:
    red, green, blue = _linear_parts(color)
    long = math.cbrt(0.4122214708 * red + 0.5363325363 * green + 0.0514459929 * blue)
    middle = math.cbrt(0.2119034982 * red + 0.6806995451 * green + 0.1073969566 * blue)
    short = math.cbrt(0.0883024619 * red + 0.2817188376 * green + 0.6299787005 * blue)
    return (
        0.2104542553 * long + 0.793617785 * middle - 0.0040720468 * short,
        1.9779984951 * long - 2.428592205 * middle + 0.4505937099 * short,
        0.0259040371 * long + 0.7827717662 * middle - 0.808675766 * short,
    )


def _hex(lab: Iterable[float]) -> str:
    light, a, b = lab
    long = (light + 0.3963377774 * a + 0.2158037573 * b) ** 3
    middle = (light - 0.1055613458 * a - 0.0638541728 * b) ** 3
    short = (light - 0.0894841775 * a - 1.291485548 * b) ** 3
    return _written(
        (
            4.0767416621 * long - 3.3077115913 * middle + 0.2309699292 * short,
            -1.2684380046 * long + 2.6097574011 * middle - 0.3413193965 * short,
            -0.0041960863 * long - 0.7034186147 * middle + 1.707614701 * short,
        )
    )


def _linear_parts(color: str) -> tuple[float, ...]:
    return tuple(_linear(int(color[i : i + 2], 16) / 255) for i in (1, 3, 5))


def _written(linear: Iterable[float]) -> str:
    return "#" + "".join(f"{math.floor(_gamma(min(max(c, 0), 1)) * 255 + 0.5):02x}" for c in linear)


def _linear(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _gamma(c: float) -> float:
    return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055
