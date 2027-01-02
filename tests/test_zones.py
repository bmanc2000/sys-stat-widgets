"""Other time zones in the clock: the data, the settings file, the drawings and the settings page."""

import subprocess
import sys
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from itertools import pairwise

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from sys_stat_widgets import paths, zones
from sys_stat_widgets.config import ClockZone, Config, ConfigFile, Design, GadgetId, parse_config, to_toml
from sys_stat_widgets.sensors.sampler import Sampler
from sys_stat_widgets.service import SamplerService
from sys_stat_widgets.ui.designs import get_design
from sys_stat_widgets.ui.designs.base import Circle, Text
from sys_stat_widgets.ui.designs.wide import Wide
from sys_stat_widgets.ui.settings import SettingsWindow, Tab
from sys_stat_widgets.view import details
from sys_stat_widgets.zones import ZoneTime
from tests import fake_pcs
from tests.test_sliver import make_view

LONDON, MUMBAI, TOKYO = (
    ClockZone("Europe/London", "London"),
    ClockZone("Asia/Kolkata", "Mumbai"),
    ClockZone("Asia/Tokyo", "Tokyo"),
)
WINTER = datetime(2027, 1, 2, 2, 52, tzinfo=UTC)


# --- the zones --------------------------------------------------------------------------------


def test_time_in_other_zones():
    found = zones.times((LONDON, MUMBAI, TOKYO), WINTER)
    assert [(z.name, z.at.hour, z.at.minute) for z in found] == [
        ("London", 2, 52),
        ("Mumbai", 8, 22),
        ("Tokyo", 11, 52),
    ]
    assert zones.times((LONDON,), WINTER.replace(month=7))[0].at.hour == 3  # daylight saving


@pytest.mark.parametrize("name", ["Nowhere/City", "", "Europe", "../tzdata", "con", "europe/london", "zone.tab"])
def test_unknown_zone_is_left_out(name):
    assert not zones.exists(name)
    assert zones.times((ClockZone(name, "X"), LONDON), WINTER) == zones.times((LONDON,), WINTER)


def test_places_to_choose():
    labels = [place.label for place in zones.places()]
    assert {"Kolkata, India", "Mumbai, India", "New York, United States", "UTC"} <= {*labels}
    assert len(labels) == len({*labels})
    assert all(zones.exists(place.zone) for place in zones.places())
    assert set(zones._MORE) <= {place.zone for place in zones.places()}
    assert zones.city("America/Argentina/Buenos_Aires") == "Buenos Aires"


def test_nothing_about_zones_is_read_before_one_is_chosen():
    code = """
import sys
import sys_stat_widgets.cli_tools.app
from sys_stat_widgets.config import parse_config
parse_config(b"clock_zones = []")
sys.exit(any(name in sys.modules for name in ("zoneinfo", "tzdata", "sys_stat_widgets.zones")))
"""
    assert subprocess.run([sys.executable, "-c", code], check=False).returncode == 0


# --- the settings file ------------------------------------------------------------------------


def test_zones_in_the_settings_file():
    config = Config(clock_zones=(LONDON, ClockZone("Asia/Kolkata", 'The "office"')))
    text = to_toml(config)
    assert '    { zone = "Europe/London", name = "London" },\n' in text
    assert parse_config(text.encode()) == (config, [])
    assert parse_config(to_toml(Config()).encode()) == (Config(), [])
    short = b'clock_zones = [{ zone = "America/New_York" }, { zone = "Asia/Tokyo", name = "  a\\n b " }]'
    assert [z.name for z in parse_config(short)[0].clock_zones] == ["New York", "a b"]


@pytest.mark.parametrize(
    "entry",
    ['"Europe/London"', '{ zone = "Nowhere/City" }', "{ zone = 1 }", '{ name = "a" }', '{ zone = "UTC", name = 1 }'],
)
def test_bad_zones_are_left_out(entry):
    text = f'clock_zones = [{entry}, {{ zone = "Asia/Tokyo", name = "Tokyo" }}]'
    config, problems = parse_config(text.encode())
    assert config.clock_zones == (TOKYO,)
    assert len(problems) == 1
    assert "clock_zones" in problems[0]


@pytest.mark.parametrize(
    ("entry", "used", "problem"),
    [
        (f'name = "{"Long " * 8}"', ClockZone("Asia/Tokyo", "Long Long Long Long Long Long"), "too long"),
        ('name = "Tokyo", colour = "red"', TOKYO, "colour is not a setting"),
        ('name = "Tokyo", city = "Paris"', TOKYO, "not a city of Asia/Tokyo"),
        ('name = "Tokyo", city = 1', TOKYO, "not a city of Asia/Tokyo"),
        ('name = "Tokyo", city = []', TOKYO, "not a city of Asia/Tokyo"),
        ('name = "Tokyo", city = {}', TOKYO, "not a city of Asia/Tokyo"),
    ],
)
def test_what_is_not_used_of_a_zone_is_kept_in_a_copy(entry, used, problem):
    text = f'clock_zones = [{{ zone = "Asia/Tokyo", {entry} }}]'
    config, problems = parse_config(text.encode())
    assert config.clock_zones == (used,)
    assert len(problems) == 1
    assert problem in problems[0]
    paths.config_path().parent.mkdir(parents=True, exist_ok=True)
    paths.config_path().write_text(text, encoding="utf-8")
    settings = ConfigFile()
    settings.save(settings.load())
    assert [p.read_text(encoding="utf-8") for p in paths.data_dir().glob("config.kept-*.toml")] == [text]


def test_chosen_city_is_kept_beside_another_name():
    office = ClockZone("Asia/Kolkata", "Office", "Mumbai")
    text = to_toml(Config(clock_zones=(office, TOKYO)))
    assert '{ zone = "Asia/Kolkata", name = "Office", city = "Mumbai" }' in text
    assert '{ zone = "Asia/Tokyo", name = "Tokyo" }' in text
    assert parse_config(text.encode()) == (Config(clock_zones=(office, TOKYO)), [])
    assert zones.place_of(office).city == "Mumbai"
    tokyo, osaka = '{ zone = "Asia/Tokyo", city = "Tokyo" }', '{ zone = "Asia/Tokyo", city = "Osaka" }'
    assert parse_config(f"clock_zones = [{tokyo}, {osaka}]".encode())[0].clock_zones == (
        TOKYO,
        ClockZone("Asia/Tokyo", "Osaka", "Osaka"),
    )
    by_hand = [ClockZone("Asia/Kolkata", name) for name in ("Mumbai", "Office")]
    assert [zones.place_of(z).city for z in by_hand] == ["Mumbai", "Kolkata"]


def test_no_more_than_three_zones():
    config, problems = parse_config(f"clock_zones = [{', '.join(['{ zone = "UTC" }'] * 5)}]".encode())
    assert len(config.clock_zones) == 3
    assert "only the first 3" in problems[0]
    assert parse_config(b'clock_zones = "UTC"')[0].clock_zones == ()


def test_zones_are_saved():
    settings = ConfigFile()
    settings.load()
    settings.save(Config(clock_zones=(MUMBAI,)))
    assert "Mumbai" in paths.config_path().read_text(encoding="utf-8")
    assert ConfigFile().load().clock_zones == (MUMBAI,)


# --- the clock --------------------------------------------------------------------------------

HERE = datetime(2027, 1, 1, 18, 52)  # noqa: DTZ001
THERE = (
    ZoneTime("London", HERE + timedelta(hours=8)),
    ZoneTime("New York", HERE + timedelta(hours=3)),
    ZoneTime("A place with a long name", HERE + timedelta(hours=17)),
)


def view(now=HERE, there=(), up_time=None):
    made = make_view(now=now)
    reading = replace(made.reading, up_time=up_time)
    return replace(made, zones=there, history=replace(made.history, readings=(reading,)))


def texts(drawing):
    return [s for s in drawing.shapes if isinstance(s, Text)]


@pytest.mark.parametrize("vertical", [True, False])
@pytest.mark.parametrize("count", range(4))
def test_wide_clock(real_fonts, vertical, count):
    for now in (HERE, datetime(2027, 9, 29, 22, 48), datetime(2027, 12, 22, 0, 58)):  # noqa: DTZ001 - wide words
        drawing = Wide().draw(GadgetId.CLOCK, vertical, view(now, THERE[:count], 13 * 86400 + 86000))
        assert (drawing.width, drawing.height) == (284, 112 if vertical else 136)
        face = next(s for s in drawing.shapes if isinstance(s, Circle))
        assert face.radius == drawing.height / 2 - 1  # as high as there is room for
        lines = {}
        for s in texts(drawing):
            left = s.x - (s.width if s.align == "right" else 0)
            lines.setdefault(s.y, []).append((left, left + s.width))
        for line in lines.values():
            line.sort()
            assert line[0][0] >= drawing.height + 10
            assert line[-1][1] <= 284.01
            assert all(a[1] + 1 <= b[0] for a, b in pairwise(line)), line
        assert max(lines) <= drawing.height - 3


def test_wide_clock_shows_the_day_where_it_is_another_one(real_fonts):
    drawing = Wide().draw(GadgetId.CLOCK, False, view(there=THERE[:2]))
    words = [s.text for s in texts(drawing)]
    assert words == ["6:52", "PM", "Fri, January 1", "London", "2:52 AM", "Sat", "New York", "9:52 PM"]


@pytest.mark.parametrize("design", [d for d in Design if d is not Design.WIDE])
def test_other_strips_stay_as_they_are(design):
    clock = [get_design(design).draw(GadgetId.CLOCK, True, view(there=z)) for z in ((), THERE)]
    assert clock[0] == clock[1]


def test_pop_up_lists_the_zones():
    found = details(GadgetId.CLOCK, view(there=THERE[:2], up_time=7200))
    assert found.title == "6:52 PM"
    assert found.text == "Friday, January 1\nWeek 53, PC on for 2 h 0 min"
    assert found.table == (("Time zone", "Time"), ("London", "Sat 2:52 AM"), ("New York", "9:52 PM"))
    assert details(GadgetId.CLOCK, view()).table == ()


def test_service_tells_the_time_elsewhere_at_once(qtbot):
    service = SamplerService(Sampler(fake_pcs.two_gpus()), utc_now=lambda: WINTER)
    views = []
    service.updated.connect(views.append)
    service.start()
    assert views[-1].zones == ()
    service.set_config(Config(clock_zones=(LONDON, ClockZone("Nowhere/City", "X"))))
    assert views[-1].zones == (ZoneTime("London", datetime(2027, 1, 2, 2, 52)),)  # noqa: DTZ001
    service.close()


# --- the settings page ------------------------------------------------------------------------


@pytest.fixture
def window(qtbot):
    w = SettingsWindow(lambda _group: ("", 0, 0))
    qtbot.addWidget(w)
    w.saved = []
    w.changed.connect(lambda config: w.saved.append(config.clock_zones))
    w.show()
    w.show_tab(Tab.CALENDAR)
    return w


def test_zone_is_found_by_typing_a_city(window, qtbot):
    part = window.zones
    part.add_button.click()
    row = part.rows[0]
    assert not row.name.isEnabled()
    QTest.keyClicks(row.place, "mumb")
    completer = row.place.completer()
    assert [completer.completionModel().index(n, 0).data() for n in range(completer.completionCount())] == [
        "Mumbai, India"
    ]
    assert row.place.list.styleSheet()
    row.place.picked.emit("Mumbai, India")
    assert window.saved == [(ClockZone("Asia/Kolkata", "Mumbai", "Mumbai"),)]
    assert (row.place.text(), row.name.text(), row.name.isEnabled()) == ("Mumbai, India", "Mumbai", True)
    row.place.editingFinished.emit()
    assert len(window.saved) == 1


def test_zone_is_renamed_changed_and_removed(window):
    part = window.zones
    window.set_config(Config(clock_zones=(LONDON, MUMBAI)))
    assert window.saved == []
    row = part.rows[0]
    row.name.selectAll()
    QTest.keyClicks(row.name, "Head office ")
    assert row.name.text() == "Head office "  # nothing is changed while the user types
    assert window.saved[-1] == (ClockZone("Europe/London", "Head office"), MUMBAI)
    row.place.picked.emit("Tokyo, Japan")
    assert window.saved[-1][0] == ClockZone("Asia/Tokyo", "Head office")
    row.name.clear()
    row.name.textEdited.emit("")
    assert window.saved[-1][0] == TOKYO
    row.place.picked.emit("London, Britain (UK)")
    assert window.saved[-1][0] == LONDON  # only a name of the user's own stays
    row.remove.click()
    assert window.saved[-1] == (MUMBAI,)
    assert part.rows[0].name.text() == "Mumbai"


def test_renamed_city_is_still_the_chosen_one(window, qtbot):
    window.set_config(Config(clock_zones=(MUMBAI,)))  # by hand, without its city
    row = window.zones.rows[0]
    row.name.selectAll()
    QTest.keyClicks(row.name, "Office")
    assert window.saved[-1] == (ClockZone("Asia/Kolkata", "Office", "Mumbai"),)
    again = SettingsWindow(lambda _group: ("", 0, 0))
    qtbot.addWidget(again)
    again.set_config(Config(clock_zones=window.saved[-1]))
    assert again.zones.rows[0].place.text() == "Mumbai, India"
    row.name.clear()
    row.name.textEdited.emit("")
    assert window.saved[-1][0].name == "Mumbai"


def test_tab_goes_through_the_rows_in_order(window):
    part = window.zones
    window.set_config(Config(clock_zones=(LONDON,)))
    part.add_button.click()
    window.set_config(Config(clock_zones=(LONDON, MUMBAI)))  # before the one that is being added
    wanted = [w for row in part.rows for w in (row.place, row.name, row.remove)] + [part.add_button]
    assert len(wanted) == 10
    found, at = [], window.second_hand.nextInFocusChain()
    while at is not window.second_hand:
        found.append(at)
        at = at.nextInFocusChain()
    assert [w for w in found if w in wanted] == wanted
    after = [w for w in found[found.index(part.add_button) + 1 :] if w.focusPolicy() & Qt.FocusPolicy.TabFocus]
    assert window.link.isAncestorOf(after[0])


def test_what_is_not_found_changes_nothing(window):
    part = window.zones
    window.set_config(Config(clock_zones=(LONDON,)))
    row = part.rows[0]
    for text, answer in (("Atlantis", "not in the list"), ("united", "Several places")):
        row.place.setText(text)
        QTest.keyClick(row.place, Qt.Key.Key_Return)
        assert answer in part.problem.text()
        assert not part.problem.isHidden()
        assert row.place.text() == "London, Britain (UK)"
    assert window.saved == []
    row.place.setText("tokyo")
    QTest.keyClick(row.place, Qt.Key.Key_Return)
    assert window.saved == [(TOKYO,)]
    assert part.problem.isHidden()


def test_no_more_than_three_rows(window):
    part = window.zones
    window.set_config(Config(clock_zones=(LONDON, MUMBAI)))
    part.add_button.click()
    assert (len(part.rows), part.add_button.isEnabled()) == (3, False)
    window.second_hand.click()
    assert len(part.rows) == 3  # the one that is just being added stays
    window.set_config(Config(clock_zones=(LONDON, MUMBAI, TOKYO)))
    assert [row.zone for row in part.rows] == [LONDON, MUMBAI, TOKYO]
    window.set_config(Config())
    assert part.rows == []
    assert part.add_button.isEnabled()
