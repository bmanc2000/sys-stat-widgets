"""Data types shared by the store, the sources and the view model."""

import re
from dataclasses import dataclass, field
from functools import lru_cache
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from datetime import date, datetime

type LimitSource = Literal["statusline", "api"]

FAMILIES = ("Opus", "Sonnet", "Haiku", "Fable", "Other")
# Dates and "[1m]", and what cloud platforms add: "us.anthropic.claude-haiku-4-5-20251001-v1:0", "claude-…@20251001".
_PREFIX = re.compile(r"^.*(?=claude-)")
_SUFFIX = re.compile(r"(-v\d+(?=@))?([-@](\d{8}|latest|default))?(-v\d+(:\w+)*)?(\[1m\])?$")
_NAME = re.compile(r"claude-([a-z]+)-(\d{1,2})(?:-(\d{1,2}))?")
_OLD_NAME = re.compile(r"claude-(\d{1,2})(?:-(\d{1,2}))?-([a-z]+)")  # the version before the family, up to 3.7
_DOTTED = re.compile(r"^(claude-(?:[a-z]+-)?\d{1,2})\.(?=\d{1,2}(?!\d))")  # "claude-opus-4.5" is claude-opus-4-5

type ByModel = dict[str, tuple[int, float]]  # tokens and dollars by the model's name


def model_family(model: str) -> str:
    """Map a model id such as ``claude-opus-5-5`` to its family name."""
    m = model.lower()
    for fam in FAMILIES[:-1]:
        if fam.lower() in m:
            return fam
    return "Other"


def bare_id(model: str) -> str:
    """The model id without date, context size and what a cloud platform adds, in lower case, with a dash between
    the numbers of its version.
    """
    return _DOTTED.sub(r"\1-", _SUFFIX.sub("", _PREFIX.sub("", model.lower()), count=1))


@lru_cache(maxsize=256)
def model_name(model: str) -> str:
    """``Opus 5.6`` for ``claude-opus-5-6``, however the id is written. An id of another form stays as it is."""
    bare = bare_id(model)
    if found := _NAME.fullmatch(bare):
        family, major, minor = found.groups()
    elif found := _OLD_NAME.fullmatch(bare):
        major, minor, family = found.groups()
    else:
        return model
    version = f"{major}.{minor}" if minor and int(minor) else major  # "claude-opus-4-0" is Opus 4
    return f"{family.title()} {version}"


def ranked(by_model: ByModel) -> list[tuple[str, int, float]]:
    """Name, tokens and dollars of each model: the most expensive first, and by tokens where that is equal."""
    rows = ((name, tokens, dollars) for name, (tokens, dollars) in by_model.items())
    return sorted(rows, key=lambda r: (-r[2], -r[1], r[0]))


@dataclass(frozen=True, slots=True)
class LimitSnapshot:
    """One reading of one plan-limit window. Datetimes are tz-aware UTC."""

    window: str
    used_pct: float
    resets_at: datetime | None
    captured_at: datetime
    source: LimitSource


@dataclass(frozen=True, slots=True)
class MessageUsage:
    """Token usage of one assistant message from a Claude Code session log."""

    message_id: str
    request_id: str
    ts: datetime
    model: str
    project: str
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    # The part of cache_write_tokens kept for an hour, and fast mode. None when the log doesn't say.
    cache_write_1h_tokens: int | None = None
    fast: bool | None = None

    @property
    def total(self) -> int:
        return self.input_tokens + self.output_tokens + self.cache_read_tokens + self.cache_write_tokens


@dataclass(frozen=True, slots=True)
class Split:
    """An amount by token type: tokens, or dollars."""

    input: float = 0
    output: float = 0
    cache_write: float = 0
    cache_read: float = 0

    @property
    def new(self) -> float:
        """Input and output: everything that is not the cache."""
        return self.input + self.output

    @property
    def total(self) -> float:
        return self.input + self.output + self.cache_write + self.cache_read

    def __add__(self, other: Split) -> Split:
        return Split(
            self.input + other.input,
            self.output + other.output,
            self.cache_write + other.cache_write,
            self.cache_read + other.cache_read,
        )


@dataclass(frozen=True, slots=True)
class Caveats:
    """Tokens whose cost needs a word: see the fields of ``Usage`` with the same names."""

    guessed_tokens: int = 0
    unpriced_tokens: int = 0
    untyped_tokens: int = 0

    def __add__(self, other: Caveats) -> Caveats:
        return Caveats(
            self.guessed_tokens + other.guessed_tokens,
            self.unpriced_tokens + other.unpriced_tokens,
            self.untyped_tokens + other.untyped_tokens,
        )


@dataclass(frozen=True, slots=True)
class Usage:
    """Tokens and their estimated cost in dollars over some period."""

    tokens: Split = field(default_factory=Split)
    cost: Split = field(default_factory=Split)
    untyped_tokens: int = 0  # from the stats-cache backfill: no token types, so no cost
    unpriced_tokens: int = 0  # part of ``tokens``: models without a known price
    guessed_tokens: int = 0  # part of ``tokens``: priced like a similar model
    by_model: ByModel = field(default_factory=dict)  # the untyped tokens are in it too
    caveats: dict[str, Caveats] = field(default_factory=dict)  # by model, only of those that have some

    @property
    def total_tokens(self) -> int:
        return self.tokens.total + self.untyped_tokens

    def __add__(self, other: Usage) -> Usage:
        by_model = dict(self.by_model)
        for name, (tokens, dollars) in other.by_model.items():
            so_far = by_model.get(name, (0, 0.0))
            by_model[name] = (so_far[0] + tokens, so_far[1] + dollars)
        caveats = dict(self.caveats)
        for name, more in other.caveats.items():
            caveats[name] = caveats.get(name, Caveats()) + more
        return Usage(
            self.tokens + other.tokens,
            self.cost + other.cost,
            self.untyped_tokens + other.untyped_tokens,
            self.unpriced_tokens + other.unpriced_tokens,
            self.guessed_tokens + other.guessed_tokens,
            by_model,
            caveats,
        )


@dataclass(frozen=True, slots=True)
class DayUsage:
    """The usage of one local day."""

    day: date
    usage: Usage
