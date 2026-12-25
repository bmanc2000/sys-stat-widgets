"""Anthropic's API list prices, for estimating what tokens would cost.

Source: https://platform.claude.com/docs/en/about-claude/pricing, checked 2026-12-25.
Not included: web search fees, batch discounts and regional surcharges.
"""

import re
from dataclasses import dataclass
from functools import lru_cache

from sys_stat_widgets.claude.models import FAMILIES, Split, model_family

# Claude Haiku 5.5 costs more for prompts (input + cache reads + cache writes) longer than this.
LONG_PROMPT_TOKENS = 100_000

_MILLION = 1_000_000


@dataclass(frozen=True, slots=True)
class Price:
    """Dollars per million tokens."""

    input: float
    output: float
    cache_write_5m: float
    cache_write_1h: float
    cache_read: float

    def cost(
        self, *, input: int = 0, output: int = 0, cache_write: int = 0, cache_write_1h: int = 0, cache_read: int = 0
    ) -> Split:
        """The cost in dollars. ``cache_write_1h`` is the part of ``cache_write`` kept for an hour."""
        writes = (cache_write - cache_write_1h) * self.cache_write_5m + cache_write_1h * self.cache_write_1h
        return Split(
            input * self.input / _MILLION,
            output * self.output / _MILLION,
            writes / _MILLION,
            cache_read * self.cache_read / _MILLION,
        )


@dataclass(frozen=True, slots=True)
class Quote:
    """The price to use for a model. ``guessed`` when no published price fits exactly."""

    price: Price
    guessed: bool


@dataclass(frozen=True, slots=True)
class _Model:
    standard: Price
    fast: Price | None = None
    long_prompt: Price | None = None


def _price(input: float, output: float, read: float = 0.1) -> Price:
    # Cache prices are fixed multiples of the input price; the one for reads differs by model.
    return Price(input, output, input * 1.25, input * 2, input * read)


_FABLE_5_2 = _Model(_price(8, 40, 0.025), fast=_price(16, 80, 0.025))
_FABLE_5_1 = _Model(_price(10, 50, 0.025))
_FABLE_5 = _Model(_price(10, 50))
_OPUS_5_5 = _Model(_price(4, 20, 0.05), fast=_price(8, 40, 0.05))
_OPUS_4_5 = _Model(_price(5, 25))
_OPUS_4 = _Model(_price(15, 75))
_SONNET_5_5 = _Model(_price(2, 10, 0.05))
_SONNET_4 = _Model(_price(3, 15))

# Newest first within each family: the first one stands in for unknown models of the family.
_MODELS = {
    "claude-fable-5-2": _FABLE_5_2,
    "claude-fable-5-1": _FABLE_5_1,
    "claude-fable-5": _FABLE_5,
    "claude-mythos-5-2": _FABLE_5_2,
    "claude-mythos-5-1": _FABLE_5_1,
    "claude-mythos-5": _FABLE_5,
    "claude-opus-5-6": _OPUS_5_5,
    "claude-opus-5-5": _OPUS_5_5,
    "claude-opus-5": _Model(_price(5, 25), fast=_price(10, 50)),
    "claude-opus-4-8": _OPUS_4_5,
    "claude-opus-4-7": _OPUS_4_5,
    "claude-opus-4-6": _OPUS_4_5,
    "claude-opus-4-5": _OPUS_4_5,
    "claude-opus-4-1": _OPUS_4,
    "claude-opus-4": _OPUS_4,
    "claude-sonnet-5-6": _SONNET_5_5,
    "claude-sonnet-5-5": _SONNET_5_5,
    "claude-sonnet-5": _Model(_price(2, 10)),
    "claude-sonnet-4-6": _SONNET_4,
    "claude-sonnet-4-5": _SONNET_4,
    "claude-sonnet-4": _SONNET_4,
    "claude-haiku-5-5": _Model(_price(0.10, 0.50), long_prompt=_price(0.50, 2.50)),
    "claude-haiku-4-5": _Model(_price(1, 5)),
}
# "Other" is not a real family, so nothing stands in for its models.
_NEWEST = {
    family: next(model for name, model in _MODELS.items() if model_family(name) == family) for family in FAMILIES[:-1]
}
# Dates and "[1m]", and what cloud platforms add: "us.anthropic.claude-haiku-4-5-20251001-v1:0", "claude-…@20251001".
_PREFIX = re.compile(r"^.*(?=claude-)")
_SUFFIX = re.compile(r"([-@]\d{8})?(-v\d+(:\d+)?)?(\[1m\])?$")


@lru_cache(maxsize=256)
def quote(model: str, *, long_prompt: bool = False, fast: bool = False) -> Quote | None:
    """The price of a model id, or None for a model of no known family.

    ``long_prompt`` says that the prompt was over ``LONG_PROMPT_TOKENS``. Fast mode on a model without a
    published fast price gets the standard price, as a guess.
    """
    name = _SUFFIX.sub("", _PREFIX.sub("", model.lower()), count=1)
    known = _MODELS.get(name) or _MODELS.get(name.removesuffix("-0"))  # "claude-opus-4-0" is claude-opus-4
    entry = known or _NEWEST.get(model_family(model))
    if entry is None:
        return None
    if fast and entry.fast is not None:
        price = entry.fast
    elif long_prompt and entry.long_prompt is not None:
        price = entry.long_prompt
    else:
        price = entry.standard
    return Quote(price, guessed=known is None or (fast and entry.fast is None))
