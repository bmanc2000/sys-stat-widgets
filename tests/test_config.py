import dataclasses
import logging
import tomllib
from pathlib import Path

import pytest

from sys_stat_widgets import config as config_module
from sys_stat_widgets import paths
from sys_stat_widgets.config import (
    CLAUDE_GADGETS,
    MAX_STRIPS,
    USUAL_GADGETS,
    Align,
    ClaudeMeasure,
    ClaudeSplit,
    Config,
    ConfigFile,
    Design,
    Edge,
    GadgetId,
    Layer,
    NetworkColors,
    StripConfig,
    Theme,
    parse_config,
    to_toml,
)


@pytest.fixture(autouse=True)
def quick_retries(monkeypatch):
    monkeypatch.setattr(config_module, "_RETRY_S", 0)


def load_config() -> Config:
    return ConfigFile().load()


def save_config(config: Config) -> None:
    settings = ConfigFile()
    settings.load()
    settings.save(config)


def copies() -> list[bytes]:
    """What the kept copies of old settings files hold."""
    return [p.read_bytes() for p in sorted(paths.data_dir().glob("config.kept-*.toml"))]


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
    assert strip.shown == USUAL_GADGETS


def test_saved_settings_round_trip():
    config = Config(
        gpu='NVIDIA "GeForce" \\ 4070\t\x01 (tm)',
        network="Wi-Fi",
        drives=("C", "E"),
        strips=(
            StripConfig(order=(GadgetId.CLOCK,)),
            StripConfig(
                name='Speed & "more"',
                visible=False,
                design=Design.DIALS,
                display="DEL-4321-ABC",
                edge=Edge.FLOAT,
                align=Align.FREE,
                along=0.123,
                x=-1200,
                y=40,
                flat=True,
                layer=Layer.NORMAL,
                theme=Theme.LIGHT,
                opacity=0.3,
                blur=False,
                second_hand=True,
                graph_minutes=5,
                order=(GadgetId.NETWORK, GadgetId.GPU, GadgetId.CPU),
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
        'align = "corner"',
        "layer = true",
        "x = 1.5",
        "x = true",
        "flat = 1",
        "y = 99999999999",
        'blur = "yes"',
        "blur = 1",
        "display = 5",
        "opacity = nan",
        "along = nan",
        'along = "half"',
        "graph_minutes = 3",
        "graph_minutes = true",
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


@pytest.mark.parametrize("name", ["start", "middle", "end"])
def test_places_from_before_a_strip_could_slide_still_work(name):
    settings = ConfigFile()
    paths.config_path().write_text(f'[[strips]]\nedge = "left"\nalign = "{name}"\n', encoding="utf-8")
    strip = settings.load().strips[0]
    assert strip == StripConfig(edge=Edge.LEFT, align=Align(name))
    settings.save(Config(strips=(strip,)))
    assert load_config().strips[0] == strip
    assert copies() == []


@pytest.mark.parametrize(("value", "expected"), [("0", 0), ("-3", 0), ("1.5", 1), ("0.25", 0.25)])
def test_place_along_the_edge_is_limited(value, expected):
    assert _strip(f"along = {value}").along == expected


def test_gadgets_a_file_does_not_mention_are_off():
    assert _strip('name = ""\norder = ["network", "cpu", "network"]').shown == (GadgetId.NETWORK, GadgetId.CPU)
    assert _strip('name = ""\norder = []').shown == ()
    assert _strip("blur = true").shown == USUAL_GADGETS


def test_gadgets_a_file_of_0_1_0_does_not_mention_come_last():
    """As they did there, so that none goes off with the update."""
    config, problems = parse_config(b'[[strips]]\norder = ["network", "cpu"]\nhidden = ["gpu"]\n')
    assert problems == []
    rest = tuple(g for g in USUAL_GADGETS if g not in (GadgetId.NETWORK, GadgetId.CPU))
    assert config.strips[0].order == (GadgetId.NETWORK, GadgetId.CPU, *rest)
    assert GadgetId.GPU not in config.strips[0].shown
    assert parse_config(to_toml(config).encode())[0] == config


@pytest.mark.parametrize(
    "text",
    [
        '[[strips]]\nvisible = true\norder = ["cpu"]',
        'top_processes = 5\n[[strips]]\norder = ["cpu"]',
        'claude_days = 7\n[[strips]]\norder = ["cpu"]',
        '[[strips]]\ndesign = "wide"\norder = ["cpu"]',
        '[[strips]]\norder = ["cpu", "claude_days"]',
        '[[strips]]\norder = ["cpu"]\n[[strips]]\norder = ["gpu"]',
    ],
)
def test_a_file_of_1_0_has_only_the_gadgets_it_names(text):
    assert len([g for s in parse_config(text.encode())[0].strips for g in s.order]) <= 2


FROM_0_1_0 = """
gpu = ""
[[strips]]
design = "panels"
edge = "left"
align = "free"
along = 0.25
layer = "top"
opacity = 0.4
order = ["cpu", "clock", "calendar", "memory", "gpu", "drives", "network"]
hidden = ["gpu"]
"""


def test_settings_of_0_1_0_load_unchanged_as_one_group():
    config = _load(FROM_0_1_0)
    (strip,) = config.strips
    order = tuple(map(GadgetId, ("cpu", "clock", "calendar", "memory", "gpu", "drives", "network")))
    look = {"design": Design.PANELS, "edge": Edge.LEFT, "align": Align.FREE, "along": 0.25, "opacity": 0.4}
    assert strip == StripConfig(order=order, hidden=(GadgetId.GPU,), **look)
    assert (strip.name, strip.visible) == ("", True)
    save_config(config)
    assert copies() == []


def test_a_gadget_is_in_one_group_at_most():
    settings = ConfigFile()
    text = '[[strips]]\norder = ["cpu", "gpu"]\nhidden = ["gpu"]\n[[strips]]\norder = ["gpu", "cpu", "clock"]\n'
    paths.config_path().write_text(text, encoding="utf-8", newline="")
    config = settings.load()
    assert [s.order for s in config.strips] == [(GadgetId.CPU,), (GadgetId.GPU, GadgetId.CLOCK)]
    assert config.strips[0].hidden == ()
    settings.save(config)
    assert copies() == [text.encode()]  # it did not say what is used now


def test_edits_by_hand_and_in_the_app_do_not_double_a_gadget():
    settings = ConfigFile()
    cpu, gpu, clock = GadgetId.CPU, GadgetId.GPU, GadgetId.CLOCK
    settings.save(Config(strips=(StripConfig(order=(cpu,)), StripConfig(order=(gpu,)))))
    edit('order = ["cpu"]', 'order = ["cpu", "clock"]')
    saved = settings.save(Config(strips=(StripConfig(order=(cpu,)), StripConfig(order=(gpu, clock)))))
    assert [s.order for s in saved.strips] == [(cpu, clock), (gpu,)]


def test_a_copy_is_kept_on_request():
    settings = ConfigFile()
    settings.keep_copy()  # there is nothing yet
    assert copies() == []
    settings.save(Config(gpu="A"))
    settings.keep_copy()
    assert copies() == [paths.config_path().read_bytes()]


def test_hidden_gadgets_keep_their_place_in_the_order():
    strip = _strip('hidden = ["clock"]')
    assert GadgetId.CLOCK in strip.order
    assert GadgetId.CLOCK not in strip.shown


def test_floating_strip_cannot_reserve_space():
    assert _strip('edge = "float"\nlayer = "reserve"').effective_layer is Layer.TOP
    assert _strip('edge = "left"\nlayer = "reserve"').effective_layer is Layer.RESERVE


@pytest.mark.parametrize("edge", Edge)
@pytest.mark.parametrize("written", ["normal", "behind"])  # the second one was a layer up to 1.0.6
def test_strip_is_like_any_other_window_docked_or_not(edge, written):
    config, problems = parse_config(f'[[strips]]\nname = "a"\nedge = "{edge}"\nlayer = "{written}"'.encode())
    assert config.strips[0].effective_layer is Layer.NORMAL
    assert problems == []  # so no copy of the file is kept


def test_only_a_floating_strip_can_be_turned():
    assert _strip('edge = "float"').upright  # as before there was a choice
    assert not _strip('edge = "float"\nflat = true').upright
    assert _strip('edge = "left"\nflat = true').upright
    assert not _strip('edge = "top"').upright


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
    assert copies() == [data]


def test_file_with_bom_and_unknown_keys_is_read():
    paths.config_path().write_bytes(b'\xef\xbb\xbfgpu = "A"\nfuture = 1\n')
    assert load_config() == Config(gpu="A")


def test_failed_save_leaves_the_old_settings(monkeypatch):
    def fail(_fd):
        raise OSError("disk full")

    save_config(Config(gpu="old"))
    monkeypatch.setattr("sys_stat_widgets.config.os.fsync", fail)
    with pytest.raises(OSError, match="disk full"):
        save_config(Config(gpu="new"))
    assert load_config().gpu == "old"
    assert [p.name for p in paths.data_dir().iterdir()] == ["config.toml"]


# --- never losing what the user wrote ---------------------------------------------------------


def lock(monkeypatch, name, times):
    """Make ``Path.name`` fail ``times`` times, as when another program holds the file."""
    real = getattr(Path, name)
    left = [times]

    def locked(self, *args, **kwargs):
        if left[0] and self.name.startswith("config.toml"):
            left[0] -= 1
            raise PermissionError(13, "in use")
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Path, name, locked)


def test_file_locked_for_a_moment_is_still_read(monkeypatch):
    save_config(Config(gpu="A"))
    lock(monkeypatch, "read_bytes", 2)
    assert load_config().gpu == "A"


def test_file_locked_at_startup_is_not_wiped_by_the_next_save(monkeypatch):
    original = b'gpu = "A"\ndrives = ["D"]\n'
    paths.config_path().write_bytes(original)
    settings = ConfigFile()
    with monkeypatch.context() as m:
        lock(m, "read_bytes", 99)
        assert settings.load() == Config()
        assert settings.unread
        with pytest.raises(PermissionError):
            settings.save(Config(gpu="B"))
    assert paths.config_path().read_bytes() == original
    assert settings.save(Config(gpu="B")) == Config(gpu="B", drives=("D",))
    assert copies() == [original]


def test_locked_file_is_picked_up_later(monkeypatch):
    save_config(Config(gpu="A"))
    settings = ConfigFile()
    with monkeypatch.context() as m:
        lock(m, "read_bytes", 99)
        settings.load()
        assert settings.reload() is None
    assert settings.reload() == Config(gpu="A")
    assert not settings.unread


@pytest.mark.parametrize(
    "text",
    [
        "[strips]\nx = 1\n",
        'colour = "red"\n',
        '[[strips]]\nedge = "middle"\n',
        "[[strips]]\ncolour = 1\n",
        "[[strips]]\n" * (MAX_STRIPS + 1),
    ],
)
def test_settings_that_were_not_understood_are_kept_once(text):
    settings = ConfigFile()
    paths.config_path().write_text(text, encoding="utf-8", newline="")
    config = settings.load()
    settings.save(dataclasses.replace(config, gpu="x"))
    settings.save(dataclasses.replace(config, gpu="y"))
    assert copies() == [text.encode()]


def test_copies_never_replace_each_other():
    for i in range(3):
        paths.config_path().write_text(f"unknown = {i}\n", encoding="utf-8")
        save_config(Config())
    assert len(copies()) == 3


def edit(old: str, new: str) -> None:
    text = paths.config_path().read_text(encoding="utf-8")
    assert old in text
    paths.config_path().write_text(text.replace(old, new), encoding="utf-8")


def test_edits_by_hand_survive_a_save():
    settings = ConfigFile()
    settings.save(Config())
    edit("blur = true", "blur = false")
    edit('gpu = ""', 'gpu = "Mine"')
    saved = settings.save(Config(strips=(StripConfig(edge=Edge.LEFT),)))
    assert saved == Config(gpu="Mine", strips=(StripConfig(edge=Edge.LEFT, blur=False),))
    assert load_config() == saved
    assert copies() == []


def test_same_setting_changed_in_both_places_keeps_a_copy():
    settings = ConfigFile()
    settings.save(Config(gpu="old"))
    edit('"old"', '"hand"')
    assert settings.save(Config(gpu="app")).gpu == "app"
    assert b'"hand"' in copies()[0]


def test_strips_added_by_hand_survive_a_save():
    settings = ConfigFile()
    settings.save(Config())
    with paths.config_path().open("a", encoding="utf-8") as f:
        f.write('\n[[strips]]\nedge = "top"\n')
    assert [s.edge for s in settings.save(Config(gpu="x")).strips] == [Edge.RIGHT, Edge.TOP]
    with paths.config_path().open("a", encoding="utf-8") as f:
        f.write("\n[[strips]]\n")
    settings.save(Config(strips=(StripConfig(edge=Edge.LEFT),)))  # can't be merged one by one
    assert len(copies()) == 1


def test_half_finished_edit_is_not_applied_but_kept():
    settings = ConfigFile()
    settings.save(Config(gpu="A"))
    paths.config_path().write_bytes(b"gpu = ")
    assert settings.reload() is None
    settings.save(Config(gpu="B"))
    assert load_config().gpu == "B"
    assert copies() == [b"gpu = "]


def test_a_conflict_is_remembered_until_the_change_is_saved():
    settings = ConfigFile()
    settings.save(Config(gpu="old"))
    edit('"old"', '"hand"')
    unsaved = settings.reload(Config(gpu="app"))
    edit('network = ""', 'network = "later"')  # edited again before a save worked
    unsaved = settings.reload(unsaved)
    assert unsaved == Config(gpu="app", network="later")
    settings.save(unsaved)
    assert b'"hand"' in copies()[0]
    edit('"later"', '"after"')
    settings.save(settings.reload())
    assert len(copies()) == 1


def test_reload_gives_only_real_changes():
    settings = ConfigFile()
    settings.save(Config())
    assert settings.reload() is None
    edit('gpu = ""', 'gpu = "A"')
    assert settings.reload() == Config(gpu="A")
    assert settings.reload() is None
    paths.config_path().unlink()
    assert settings.reload() is None


@pytest.mark.parametrize("text", ["[[strips]]\nopacity = " + "9" * 400, "gpu = " + "[" * 100_000])
def test_absurd_values_do_not_stop_the_app(text):
    assert _load(text) == Config()


def test_replacing_the_file_is_retried(monkeypatch):
    lock(monkeypatch, "replace", 2)
    save_config(Config(gpu="A"))
    assert load_config().gpu == "A"


def test_failed_replace_leaves_no_temporary_file(monkeypatch):
    save_config(Config(gpu="old"))
    lock(monkeypatch, "replace", 99)
    with pytest.raises(PermissionError):
        save_config(Config(gpu="new"))
    assert [p.name for p in paths.data_dir().iterdir()] == ["config.toml"]


def test_a_restored_copy_is_kept_again():
    settings = ConfigFile()
    text = b"unknown = 1\n"
    paths.config_path().write_bytes(text)
    settings.load()
    settings.save(Config())
    paths.config_path().write_bytes(copies()[0])  # the user puts it back
    settings.save(Config(gpu="x"))
    assert copies() == [text, text]


@pytest.mark.parametrize("name", ["replace", "read_bytes"])
def test_edit_while_the_app_is_saving_is_kept(monkeypatch, name):
    """Whether it comes while the file is written, or between two tries to replace a locked one."""
    settings = ConfigFile()
    settings.save(Config())
    real, calls = getattr(Path, name), []

    def edited(self, *args):
        calls.append(self.name)
        if len(calls) == (1 if name == "replace" else 2):
            with monkeypatch.context() as m:
                m.undo()
                edit('gpu = ""', 'gpu = "hand"')
            monkeypatch.setattr(Path, name, edited)
            if name == "replace":
                raise PermissionError(13, "in use")
        return real(self, *args)

    monkeypatch.setattr(config_module, "_RETRY_S", 0)
    monkeypatch.setattr(Path, name, edited)
    saved = settings.save(Config(network="app"))
    assert (saved.gpu, saved.network) == ("hand", "app")


def test_opacity_out_of_range_is_kept_in_a_copy():
    settings = ConfigFile()
    paths.config_path().write_bytes(b"[[strips]]\nopacity = 1.0\n")
    settings.save(settings.load())
    assert copies() == [b"[[strips]]\nopacity = 1.0\n"]


def test_edit_by_hand_keeps_what_could_not_be_saved():
    settings = ConfigFile()
    settings.save(Config())
    edit('gpu = ""', 'gpu = "hand"')
    merged = settings.reload(Config(network="app"))
    assert merged == Config(gpu="hand", network="app")
    settings.save(merged)
    assert load_config() == merged
    assert copies() == []
    edit('"hand"', '"hand again"')
    assert settings.reload(Config(gpu="app")).gpu == "app"
    settings.save(Config(gpu="app"))
    assert b"hand again" in copies()[0]


@pytest.mark.parametrize("content", [None, b"= broken"])
def test_file_that_is_gone_or_broken_is_no_longer_unread(monkeypatch, content):
    paths.config_path().write_bytes(b'gpu = "A"\n')
    settings = ConfigFile()
    with monkeypatch.context() as m:
        lock(m, "read_bytes", 99)
        settings.load()
        assert settings.unread
    if content is None:
        paths.config_path().unlink()
    else:
        paths.config_path().write_bytes(content)
    assert settings.reload() is None
    assert not settings.unread


@pytest.mark.parametrize(
    "line", ["top_processes = 7", "top_processes = true", 'pinned_processes = "chrome"', "pinned_processes = [1]"]
)
def test_bad_choices_of_processes_fall_back(line, caplog):
    assert _load(line) == Config()
    assert caplog.text


def test_pinned_processes_are_normalized(caplog):
    text = 'top_processes = 10\npinned_processes = ["Chrome.exe", " chrome", "", ".exe", "Code", "a", "b"]'
    config = _load(text)
    assert (config.top_processes, config.pinned_processes) == (10, ("Chrome", "Code", "a", "b"))
    assert "only the first" not in caplog.text
    odd = Config(pinned_processes=('say "hi"', "back\\slash", "名前", "Memory Compression"))
    save_config(odd)
    assert load_config() == odd


def test_more_than_five_pinned_are_cut_and_the_file_is_kept(caplog):
    names = ", ".join(f'"p{i}"' for i in range(7))
    assert _load(f"pinned_processes = [{names}]").pinned_processes == ("p0", "p1", "p2", "p3", "p4")
    assert "only the first 5" in caplog.text


# --- Claude -----------------------------------------------------------------------------------


@pytest.mark.parametrize("text", ["", 'hidden = ["clock"]', 'order = ["cpu"]'])
def test_claude_gadgets_a_file_does_not_mention_are_off(text):
    assert not set(_strip(text).order) & set(CLAUDE_GADGETS)


def test_claude_settings():
    config = _load('claude_measure = "tokens"\nclaude_days = 90\nclaude_warn = 72.5\nclaude_critical = 200')
    assert (config.claude_measure, config.claude_days) == (ClaudeMeasure.TOKENS, 90)
    assert (config.claude_warn, config.claude_critical) == (72.5, 100)
    assert _load('claude_split = "model"').claude_split is ClaudeSplit.MODEL
    assert Config().claude_split is ClaudeSplit.TYPE
    assert _load('claude_measure = "euro"\nclaude_days = 8\nclaude_warn = true\nclaude_backup_source = 0') == Config()
    assert _load('claude_split = "color"') == Config()
    assert not Config().claude_renew_sign_in
    assert _load("claude_renew_sign_in = true").claude_renew_sign_in
    assert _load("claude_renew_sign_in = 1") == Config()


def test_limits_that_cross_get_their_usual_values(caplog):
    config = _load("claude_warn = 90")
    assert (config.claude_warn, config.claude_critical) == (60, 85)
    assert "claude_warn is above" in caplog.text
    ConfigFile().save(config)
    assert _load("claude_warn = 90\nclaude_critical = 90").claude_warn == 90


def test_color_settings():
    chosen = Config(
        color_by_load=True,
        color_low="#0a1b2c",
        color_high="#ffffff",
        color_gadgets=(GadgetId.MEMORY, GadgetId.NETWORK),
        network_colors=NetworkColors.SPEED,
        claude_color_by_load=False,
        claude_color_low="#010203",
        claude_color_high="#040506",
    )
    save_config(chosen)
    assert load_config() == chosen
    save_config(dataclasses.replace(chosen, color_gadgets=()))
    assert load_config().color_gadgets == ()
    paths.config_path().write_text('color_low = "#ABCDEF"', encoding="utf-8")
    assert load_config() == Config(color_low="#abcdef")


@pytest.mark.parametrize(
    "line",
    [
        "color_by_load = 1",
        'color_low = "red"',
        'color_low = "#fff"',
        'color_low = "#12345g"',
        "color_high = 255",
        'color_high = "#ff5a4f\\n"',
        'claude_color_low = "blue"',
        'claude_color_by_load = "yes"',
        'color_gadgets = ["clock"]',
        'color_gadgets = "cpu"',
        'network_colors = "both"',
    ],
)
def test_bad_colors_fall_back(line, caplog):
    paths.config_path().parent.mkdir(parents=True, exist_ok=True)
    paths.config_path().write_text(line, encoding="utf-8")
    assert load_config() == Config()
    assert line.split(" ")[0] in caplog.text
