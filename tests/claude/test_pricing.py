"""Tests for API list prices."""

import pytest

from sys_stat_widgets.claude.models import Split
from sys_stat_widgets.claude.pricing import Price, quote

OPUS = Price(4, 20, 5, 8, 0.20)
OPUS_4 = Price(15, 75, 18.75, 30, 1.50)
OPUS_4_5 = Price(5, 25, 6.25, 10, 0.50)
SONNET = Price(2, 10, 2.50, 4, 0.10)
SONNET_4 = Price(3, 15, 3.75, 6, 0.30)
HAIKU = Price(0.10, 0.50, 0.125, 0.20, 0.01)
HAIKU_LONG = Price(0.50, 2.50, 0.625, 1, 0.05)
FABLE = Price(8, 40, 10, 16, 0.20)


def same(a, b):
    fields = ("input", "output", "cache_write_5m", "cache_write_1h", "cache_read")
    return [getattr(a, f) for f in fields] == pytest.approx([getattr(b, f) for f in fields])


@pytest.mark.parametrize(
    ("model", "price"),
    [
        ("claude-fable-5-2", FABLE),
        ("claude-mythos-5-2", FABLE),
        ("claude-fable-5-1", Price(10, 50, 12.50, 20, 0.25)),
        ("claude-mythos-5-1", Price(10, 50, 12.50, 20, 0.25)),
        ("claude-fable-5", Price(10, 50, 12.50, 20, 1)),
        ("claude-mythos-5", Price(10, 50, 12.50, 20, 1)),
        ("claude-opus-5-6", OPUS),
        ("claude-opus-5-5", OPUS),
        ("claude-opus-5", OPUS_4_5),
        ("claude-opus-4-8", OPUS_4_5),
        ("claude-opus-4-7", OPUS_4_5),
        ("claude-opus-4-6", OPUS_4_5),
        ("claude-opus-4-5", OPUS_4_5),
        ("claude-opus-4-1", OPUS_4),
        ("claude-opus-4", OPUS_4),
        ("claude-sonnet-5-6", SONNET),
        ("claude-sonnet-5-5", SONNET),
        ("claude-sonnet-5", Price(2, 10, 2.50, 4, 0.20)),
        ("claude-sonnet-4-6", SONNET_4),
        ("claude-sonnet-4-5", SONNET_4),
        ("claude-sonnet-4", SONNET_4),
        ("claude-haiku-5-5", HAIKU),
        ("claude-haiku-4-5", Price(1, 5, 1.25, 2, 0.10)),
    ],
)
def test_list_prices(model, price):
    q = quote(model)
    assert same(q.price, price)
    assert not q.guessed


@pytest.mark.parametrize(
    ("model", "same_as"),
    [
        ("claude-opus-5-20260301", "claude-opus-5"),
        ("claude-opus-4-20250514", "claude-opus-4"),
        ("claude-haiku-4-5-20251001", "claude-haiku-4-5"),
        ("claude-opus-4-6[1m]", "claude-opus-4-6"),
        ("claude-sonnet-4-5-20250929[1m]", "claude-sonnet-4-5"),
        ("Claude-Opus-5", "claude-opus-5"),
    ],
)
def test_date_and_context_suffixes(model, same_as):
    assert quote(model) == quote(same_as)
    assert not quote(model).guessed


@pytest.mark.parametrize(
    ("model", "price"),
    [
        ("claude-opus-5-7", OPUS),
        ("claude-opus-5-60", OPUS),
        ("claude-opus-5-preview", OPUS),
        ("claude-sonnet-6", SONNET),
        ("claude-3-5-haiku-20241022", HAIKU),
        ("claude-fable-6-20270101[1m]", FABLE),
    ],
)
def test_unknown_version_uses_the_newest_of_its_family(model, price):
    q = quote(model)
    assert same(q.price, price)
    assert q.guessed


@pytest.mark.parametrize("model", ["gpt-x", "claude-mythos-9", ""])
def test_no_price_without_a_known_family(model):
    assert quote(model) is None


def test_long_prompts_cost_more_only_on_haiku_5_5():
    assert same(quote("claude-haiku-5-5", long_prompt=True).price, HAIKU_LONG)
    assert quote("claude-haiku-4-5", long_prompt=True) == quote("claude-haiku-4-5")
    assert quote("claude-opus-5-6", long_prompt=True) == quote("claude-opus-5-6")


@pytest.mark.parametrize(
    ("model", "price"),
    [
        ("claude-fable-5-2", Price(16, 80, 20, 32, 0.40)),
        ("claude-mythos-5-2", Price(16, 80, 20, 32, 0.40)),
        ("claude-opus-5-6", Price(8, 40, 10, 16, 0.40)),
        ("claude-opus-5-5", Price(8, 40, 10, 16, 0.40)),
        ("claude-opus-5", Price(10, 50, 12.50, 20, 1)),
    ],
)
def test_fast_mode(model, price):
    q = quote(model, fast=True)
    assert same(q.price, price)
    assert not q.guessed


def test_fast_mode_without_a_published_price_is_a_guess():
    q = quote("claude-sonnet-5-6", fast=True)
    assert q.guessed
    assert q.price == quote("claude-sonnet-5-6").price


def test_cost_by_type():
    million = 1_000_000
    cost = OPUS.cost(
        input=million, output=million, cache_write=3 * million, cache_write_1h=million, cache_read=10 * million
    )
    assert cost == Split(input=4, output=20, cache_write=2 * 5 + 8, cache_read=2)
    assert OPUS.cost() == Split()


@pytest.mark.parametrize(
    ("model", "same_as"),
    [
        ("us.anthropic.claude-haiku-4-5-20251001-v1:0", "claude-haiku-4-5"),
        ("anthropic.claude-opus-5-6", "claude-opus-5-6"),
        ("claude-haiku-4-5@20251001", "claude-haiku-4-5"),
        ("claude-opus-4-0", "claude-opus-4"),
    ],
)
def test_ids_of_cloud_platforms_and_aliases(model, same_as):
    assert quote(model) == quote(same_as)
    assert not quote(model).guessed


@pytest.mark.parametrize(
    ("model", "same_as"),
    [
        ("anthropic/claude-opus-4.5", "claude-opus-4-5"),
        ("claude-opus-4.1", "claude-opus-4-1"),
        ("anthropic/claude-haiku-4.5", "claude-haiku-4-5"),
    ],
)
def test_versions_with_a_dot(model, same_as):
    assert quote(model) == quote(same_as)
    assert not quote(model).guessed
