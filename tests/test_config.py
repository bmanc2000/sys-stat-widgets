import dataclasses
import logging
import tomllib

import pytest

from winfo import paths
from winfo.config import (
    MAX_STRIPS,
    Config,
    Design,
    Edge,
    GadgetId,
    Layer,
    StripConfig,
    Theme,
    load_config,
    save_config,
    to_toml,
)


def _load(text: str) -> Config:
    paths.config_path().write_text(text, encoding="utf-8")
    return load_config()


def _strip(text: str) -> StripConfig:
    return _load(f"[[strips]]\n{text}\n").strips[0]


def test_missing_file_gives_defaults_and_is_not_created():
    assert load_config() == Config()
    assert not paths.config_path().exists()


def test_defaults_match_the_mockup():
    strip = Config().strips[0]
    assert strip.opacity == 0.62  # 38% transparency
    assert strip.blur is True
    assert strip.second_hand is False
    assert strip.shown == tuple(GadgetId)


def test_saved_settings_round_trip():
    config = Config(
        gpu='NVIDIA "GeForce" \\ 4070\t\x01 (tm)',
        network="Wi-Fi",
        drives=("C", "E"),
        strips=(
            StripConfig(),
            StripConfig(
                design=Design.DIALS,
                display="DEL-4321-ABC",
                edge=Edge.FLOAT,
                x=-1200,
                y=40,
                layer=Layer.BEHIND,
                theme=Theme.LIGHT,
                opacity=0.3,
                blur=False,
                second_hand=True,
                order=tuple(reversed(GadgetId)),
                hidden=(GadgetId.GPU,),
            ),
        ),
    )
    save_config(config)
    assert load_config() == config
    assert [p.name for p in paths.data_dir().iterdir()] == ["config.toml"]


def test_text_toml_cannot_hold_still_saves_a_readable_file():
    save_config(Config(gpu="a" + chr(127) + "b"))
    assert load_config().gpu == "ab"


def test_every_setting_is_written():
    raw = tomllib.loads(to_toml(Config()))
    assert set(raw) == {f.name for f in dataclasses.fields(Config)}
    assert set(raw["strips"][0]) == {f.name for f in dataclasses.fields(StripConfig)}


@pytest.mark.parametrize(
    "line",
    [
        'design = "round"',
        "design = 3",
        'edge = "middle"',
        "layer = true",
        "x = 1.5",
        "x = true",
        "y = 99999999999",
        'blur = "yes"',
        "blur = 1",
        "display = 5",
        "opacity = nan",
        "opacity = true",
        'order = "clock"',
        'order = ["clock", "weather"]',
        "hidden = [1]",
    ],
)
def test_bad_value_falls_back_to_its_default_and_is_logged(caplog, line):
    with caplog.at_level(logging.WARNING):
        strip = _strip(f'{line}\ntheme = "light"')
    assert strip == StripConfig(theme=Theme.LIGHT)
    assert line.split(" ")[0] in caplog.text


@pytest.mark.parametrize(("value", "expected"), [("0", 0.05), ("-3", 0.05), ("1", 0.9), ("0.5", 0.5)])
def test_opacity_is_limited(value, expected):
    assert _strip(f"opacity = {value}").opacity == expected


def test_order_gains_missing_gadgets_and_drops_repeats():
    strip = _strip('order = ["network", "cpu", "network"]')
    assert strip.order[:2] == (GadgetId.NETWORK, GadgetId.CPU)
    assert sorted(strip.order) == sorted(GadgetId)


def test_hidden_gadgets_keep_their_place_in_the_order():
    strip = _strip('hidden = ["clock"]')
    assert GadgetId.CLOCK in strip.order
    assert GadgetId.CLOCK not in strip.shown


def test_floating_strip_cannot_reserve_space():
    assert _strip('edge = "float"\nlayer = "reserve"').effective_layer is Layer.TOP
    assert _strip('edge = "left"\nlayer = "reserve"').effective_layer is Layer.RESERVE
    assert _strip('edge = "float"\nlayer = "behind"').effective_layer is Layer.BEHIND


def test_drives_are_normalized():
    assert _load('drives = ["d:", "C", "D"]').drives == ("D", "C")
    assert _load('drives = ["system"]').drives == ()


@pytest.mark.parametrize("text", ["strips = 3", "strips = []", "strips = [1]", "[strips]\nx = 1"])
def test_unusable_strips_give_one_default_strip(text):
    assert _load(text).strips == (StripConfig(),)


def test_number_of_strips_is_limited():
    assert len(_load("[[strips]]\n" * 50).strips) == MAX_STRIPS


@pytest.mark.parametrize("data", [b"this is = = not toml", b"# caf\xe9\n", b"\x00"])
def test_unreadable_file_gives_defaults_and_is_kept_when_saving(data):
    paths.config_path().write_bytes(data)
    assert load_config() == Config()
    assert paths.config_path().read_bytes() == data
    save_config(Config(gpu="x"))
    assert load_config().gpu == "x"
    assert (paths.data_dir() / "config.unreadable.toml").read_bytes() == data


def test_file_with_bom_and_unknown_keys_is_read():
    paths.config_path().write_bytes(b'\xef\xbb\xbfgpu = "A"\nfuture = 1\n')
    assert load_config() == Config(gpu="A")


def test_failed_save_leaves_the_old_settings(monkeypatch):
    def fail(_fd):
        raise OSError("disk full")

    save_config(Config(gpu="old"))
    monkeypatch.setattr("winfo.config.os.fsync", fail)
    with pytest.raises(OSError, match="disk full"):
        save_config(Config(gpu="new"))
    assert load_config().gpu == "old"
