"""Data types shared by the store, the sources and the view model."""

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from datetime import date, datetime

type LimitSource = Literal["statusline", "api"]

FAMILIES = ("Opus", "Sonnet", "Haiku", "Fable", "Other")


def model_family(model: str) -> str:
    """Map a model id such as ``claude-opus-5-5`` to its family name."""
    m = model.lower()
    for fam in FAMILIES[:-1]:
        if fam.lower() in m:
            return fam
    return "Other"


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
class Usage:
    """Tokens and their estimated cost in dollars over some period."""

    tokens: Split = field(default_factory=Split)
    cost: Split = field(default_factory=Split)
    untyped_tokens: int = 0  # from the stats-cache backfill: no token types, so no cost
    unpriced_tokens: int = 0  # part of ``tokens``: models without a known price
    guessed_tokens: int = 0  # part of ``tokens``: priced like a similar model
    by_family: dict[str, tuple[int, float]] = field(default_factory=dict)  # tokens, dollars; in FAMILIES order

    @property
    def total_tokens(self) -> int:
        return self.tokens.total + self.untyped_tokens

    def __add__(self, other: Usage) -> Usage:
        by_family = {}
        for family in FAMILIES:
            if family in self.by_family or family in other.by_family:
                tokens, dollars = self.by_family.get(family, (0, 0.0))
                more_tokens, more_dollars = other.by_family.get(family, (0, 0.0))
                by_family[family] = (tokens + more_tokens, dollars + more_dollars)
        return Usage(
            self.tokens + other.tokens,
            self.cost + other.cost,
            self.untyped_tokens + other.untyped_tokens,
            self.unpriced_tokens + other.unpriced_tokens,
            self.guessed_tokens + other.guessed_tokens,
            by_family,
        )


@dataclass(frozen=True, slots=True)
class DayUsage:
    """The usage of one local day."""

    day: date
    usage: Usage
