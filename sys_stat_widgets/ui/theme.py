"""Colors and fonts of the approved mockup."""

import math
from functools import lru_cache

from PySide6.QtGui import QColor, QFont, QFontDatabase, QFontMetricsF

from sys_stat_widgets.colors import on_light
from sys_stat_widgets.config import Theme

_FAMILIES = {
    400: ["Segoe UI Variable Text", "Segoe UI"],
    # Windows lists this weight as a family of its own; asking for weight 600 of the other gives the bolder 700.
    600: ["Segoe UI Variable Text Semibold", "Segoe UI Semibold", "Segoe UI"],
    700: ["Segoe UI Variable Text", "Segoe UI"],
}

TOOLBAR_OPACITY = 0.80
FLYOUT_OPACITY = 0.82

# Names and values as in the mockup's style sheet. The last two digits, where present, are the opacity.
_PALETTES = {
    Theme.DARK: {
        "tint": "#0c1c26",
        "ink": "#ffffff",
        "dim": "#ffffffb8",
        "track": "#ffffff2b",
        "edge": "#ffffff2e",
        "load": "#ffffff",
        "in": "#5db2ff",
        "out": "#ffa251",
        "hot": "#ff6a5c",
        "warn": "#ffd27a",
        "mark": "#ffd27a",
        "on_mark": "#1c1503",
        "google": "#74d69a",
        "on_google": "#06200f",
        "outlook": "#5db2ff",
        "on_outlook": "#04182b",
        "late": "#ffb36b",
        # Of Claude's largest models. Chosen by calculation, not by eye: at least 3:1 against the glass, and apart from
        # each other, from gray and from the amber and red of limits, also with color blindness. A test checks that.
        "model1": "#7c7af8",
        "model2": "#1fb58f",
        "model3": "#eb90ff",
        "model4": "#6ff6fd",
    },
    Theme.LIGHT: {
        "tint": "#f4f8f9",
        "ink": "#0d1f29",
        "dim": "#0d1f29c4",
        "track": "#0d1f2926",
        "edge": "#ffffff80",
        "load": "#0d1f29",
        "in": "#0b62b8",
        "out": "#b34700",
        "hot": "#c4281b",
        "warn": "#8a5a00",
        "mark": "#0d1f29",
        "on_mark": "#ffffff",
        "google": "#17713d",
        "on_google": "#ffffff",
        "outlook": "#0b62b8",
        "on_outlook": "#ffffff",
        "late": "#9a4300",
        "model1": "#3e52fc",
        "model2": "#0f3e02",
        "model3": "#af25a9",
        "model4": "#520360",
    },
}


@lru_cache(maxsize=2048)
def color(theme: Theme, name: str, opacity: float = 1) -> QColor:
    """One of the palette by its name, or one the user chose, as ``#rrggbb``, which is darker in the light theme if it
    has to be. Treat the result as read-only: it is shared.
    """
    text = _PALETTES[theme].get(name, name)
    if text is name and theme is Theme.LIGHT:
        text = on_light(name)
    result = QColor(text[:7])
    alpha = int(text[7:], 16) / 255 if len(text) > 7 else 1.0
    result.setAlphaF(alpha * opacity)
    return result


@lru_cache(maxsize=32)
def text_colors(theme: Theme, name: str) -> tuple[QColor, ...]:
    """Colours to draw a text with, one over the other, so that it looks as in the mockup.

    Browsers draw the smoothed edges of light text on dark stronger than Qt does; drawing it twice comes very close.
    Where the text is solid, the result is as opaque as the named colour.
    """
    whole = color(theme, name)
    if theme is Theme.LIGHT:
        return (whole,)
    alpha = whole.alphaF()
    first, second = QColor(whole), QColor(whole)
    if alpha == 1:
        second.setAlphaF(0.9)
    else:
        first.setAlphaF(1 - math.sqrt(1 - alpha))
        second = first
    return first, second


@lru_cache(maxsize=32)
def font(size: int, weight: int = 400, spacing: float = 0, any_script: bool = False) -> QFont:
    """Treat the result as read-only: it is shared."""
    result = QFont()
    # A family that is missing, as on Windows 10, would also make Qt open every font on the PC.
    result.setFamilies([f for f in _FAMILIES[weight] if QFontDatabase.hasFamily(f)] or _FAMILIES[weight])
    result.setPixelSize(size)
    result.setWeight(QFont.Weight(weight))
    result.setFeature(QFont.Tag("tnum"), 1)  # digits of equal width, so numbers don't jump
    # Text lies on see-through glass, where coloured subpixels would show as fringes.
    strategy = QFont.StyleStrategy.PreferAntialias | QFont.StyleStrategy.NoSubpixelAntialias
    # Without NoFontMerging Qt opens every font on the PC to find stand-ins for characters these fonts lack: 0.3 s and
    # 50 MB. Only the title of an event can need that.
    result.setStyleStrategy(strategy if any_script else strategy | QFont.StyleStrategy.NoFontMerging)
    result.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    if spacing:
        result.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    return result


def font_for(text: str, size: int, weight: int = 400, spacing: float = 0) -> QFont:
    usual = font(size, weight, spacing)
    if text.isascii() or _has_all(text, size, weight):
        return usual
    return font(size, weight, spacing, any_script=True)


@lru_cache(maxsize=64)
def _has_all(text: str, size: int, weight: int) -> bool:
    metrics = QFontMetricsF(font(size, weight))
    return all(metrics.inFontUcs4(ord(c)) for c in text)


@lru_cache(maxsize=512)
def text_width(text: str, size: int, weight: int = 400, spacing: float = 0) -> float:
    return QFontMetricsF(font_for(text, size, weight, spacing)).horizontalAdvance(text)
