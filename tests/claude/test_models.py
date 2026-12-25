from datetime import UTC, datetime

import pytest

from sys_stat_widgets.claude.models import FAMILIES, MessageUsage, Split, Usage, model_family


@pytest.mark.parametrize(
    "model,fam",
    [
        ("claude-opus-5-5", "Opus"),
        ("claude-sonnet-5-6", "Sonnet"),
        ("claude-haiku-5-5", "Haiku"),
        ("claude-fable-5-2", "Fable"),
        ("gpt-x", "Other"),
    ],
)
def test_model_family(model, fam):
    assert model_family(model) == fam
    assert fam in FAMILIES


def test_message_total():
    m = MessageUsage("m", "r", datetime(2026, 1, 1, tzinfo=UTC), "claude-opus-5-5", "p", 1, 2, 3, 4)
    assert m.total == 10


def test_message_cost_details_default_to_unknown():
    m = MessageUsage("m", "r", datetime(2026, 1, 1, tzinfo=UTC), "claude-opus-5-5", "p", 1, 2, 3, 4)
    assert (m.cache_write_1h_tokens, m.fast) == (None, None)


def test_split():
    s = Split(1, 2, 3, 4) + Split(output=10, cache_read=0.5)
    assert s == Split(input=1, output=12, cache_write=3, cache_read=4.5)
    assert (s.new, s.total) == (13, 20.5)
    assert Split().total == 0


def test_usage_add():
    a = Usage(Split(1, 2, 3, 4), Split(input=0.5), 5, 1, 2, {"Haiku": (10, 0.5), "Other": (5, 0.0)})
    b = Usage(Split(input=1), Split(output=1.5), 1, 1, 1, {"Opus": (1, 1.5), "Haiku": (1, 0.25)})
    total = a + b
    assert total.tokens == Split(2, 2, 3, 4)
    assert total.cost == Split(input=0.5, output=1.5)
    assert (total.untyped_tokens, total.unpriced_tokens, total.guessed_tokens) == (6, 2, 3)
    assert list(total.by_family.items()) == [("Opus", (1, 1.5)), ("Haiku", (11, 0.75)), ("Other", (5, 0.0))]
    assert total.total_tokens == 17
    assert a.by_family == {"Haiku": (10, 0.5), "Other": (5, 0.0)}
    assert a + Usage() == a
