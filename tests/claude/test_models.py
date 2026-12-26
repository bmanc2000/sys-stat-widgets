from datetime import UTC, datetime

import pytest

from sys_stat_widgets.claude.models import FAMILIES, MessageUsage, Split, Usage, model_family, model_name, ranked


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


@pytest.mark.parametrize(
    "model,name",
    [
        ("claude-opus-5-6", "Opus 5.6"),
        ("Claude-Opus-5-6", "Opus 5.6"),
        ("claude-opus-5-6[1m]", "Opus 5.6"),
        ("claude-opus-5", "Opus 5"),
        ("claude-opus-4-0", "Opus 4"),
        ("claude-opus-4-20250514", "Opus 4"),
        ("claude-opus-4-1-20250805", "Opus 4.1"),
        ("claude-opus-4-1@20250805", "Opus 4.1"),
        ("vertex_ai/claude-opus-4-1@default", "Opus 4.1"),
        ("us.anthropic.claude-haiku-4-5-20251001-v1:0", "Haiku 4.5"),
        ("us.anthropic.claude-haiku-4-5-20251001-v1:0[1m]", "Haiku 4.5"),
        ("claude-mythos-5-2", "Mythos 5.2"),
        ("claude-3-5-sonnet-20241022", "Sonnet 3.5"),
        ("claude-3-5-sonnet-latest", "Sonnet 3.5"),
        ("anthropic.claude-3-5-sonnet-20241022-v2:0:200k", "Sonnet 3.5"),
        ("claude-3-5-sonnet-v2@20241022", "Sonnet 3.5"),
        ("claude-3-haiku-20240307", "Haiku 3"),
        ("anthropic/claude-opus-4.5", "Opus 4.5"),
        ("claude-opus-4.5-20251001", "Opus 4.5"),
        ("claude-sonnet-4.0", "Sonnet 4"),
        ("anthropic/claude-3.5-sonnet", "Sonnet 3.5"),
        ("claude-opus-5-preview", "claude-opus-5-preview"),
        ("claude-2.1", "claude-2.1"),
        ("gpt-x", "gpt-x"),
        ("", ""),
    ],
)
def test_model_name(model, name):
    assert model_name(model) == name


def test_models_are_ranked_by_cost_and_then_by_tokens():
    by_model = {"b": (1, 0.0), "few": (1, 9.0), "a": (1, 0.0), "many": (50, 0.0), "most": (2, 10.0)}
    assert [name for name, *_ in ranked(by_model)] == ["most", "few", "many", "a", "b"]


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
    a = Usage(Split(1, 2, 3, 4), Split(input=0.5), 5, 1, 2, {"Haiku 5.5": (10, 0.5), "gpt-x": (5, 0.0)})
    b = Usage(Split(input=1), Split(output=1.5), 1, 1, 1, {"Opus 5.6": (1, 1.5), "Haiku 5.5": (1, 0.25)})
    total = a + b
    assert total.tokens == Split(2, 2, 3, 4)
    assert total.cost == Split(input=0.5, output=1.5)
    assert (total.untyped_tokens, total.unpriced_tokens, total.guessed_tokens) == (6, 2, 3)
    assert total.by_model == {"Opus 5.6": (1, 1.5), "Haiku 5.5": (11, 0.75), "gpt-x": (5, 0.0)}
    assert total.total_tokens == 17
    assert a.by_model == {"Haiku 5.5": (10, 0.5), "gpt-x": (5, 0.0)}
    assert a + Usage() == a
